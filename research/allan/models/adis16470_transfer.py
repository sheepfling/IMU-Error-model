"""Reconstruct Lethander & Taylor's reported gyro coefficient means.

Compare those means under the source equation and under the catalog's finite
flicker approximation. Neither reconstruction replicates the authors' per-run
methods or preserves their reported overbound frequencies. No hardware profile
is generated. Use --sources DIR to verify printed cells in leth.pdf.
"""

import argparse
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path
import re

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, window
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import repeated_studies
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.capture import tabulated
from research.allan.models.growth import components
from research.allan.horizons import OUT, write
from research.allan.capture.replication import ADIS

# Table 5 rows in XYZ order, each containing N (°/√s), B (°/s) and
# K (°/s^(3/2)). Mean, sample deviation in consecutive pairs by method.
# Units are those of coefficients, not of an Allan-variance ordinate.
LABELS = tabulated.METHODS
TABLE_5 = tuple(
    tuple((row[m+" mean"]["value"], row[m+" sd"]["value"]) for m in LABELS)
    for row in tabulated.load()["Lethander-5"]["cells"].values()
)
TABLE_BOX_PT = (76, 484, 540, 724)
PAPER_FACTOR = np.sqrt(2 * np.log(2) / np.pi)


def verify(directory):
    """Use printed cells, ignoring the first numeric (datasheet) column."""
    import pymupdf

    pdf = directory / "leth.pdf"
    if sha256(pdf.read_bytes()).hexdigest() != ADIS["sha256"]:
        raise ValueError("Wrong NAVIGATION paper revision")
    with pymupdf.open(pdf) as doc:
        table = doc[17].get_textbox(pymupdf.Rect(TABLE_BOX_PT))
    numbers = re.findall(r"(\d\.\d\d)\s*×\s*10\s*−\s*([3456])", table)
    # Datasheet entries exist for N and B but not K.
    if len(numbers) != 60:
        raise ValueError(f"Found {len(numbers)} values in Table 5")
    for i, row in enumerate(TABLE_5):
        if i % 3 != 2:
            numbers.pop(0)
        selected = [float(m + "e-" + e) for m, e in numbers[:6]]
        np.testing.assert_array_equal(selected, np.ravel(row))
        del numbers[:6]


def means(method):
    return np.radians(np.asarray(TABLE_5).reshape(3, 3, 3, 2)[:, :, method, 0])


def finite_model(method):
    """Use B as defined in the paper, matching only the center of the finite bank."""
    n, b, k = means(method).T
    return AxisConfig(
        noise_covariance=np.diag(n**2).tolist(),
        bias_random_walk_density=k.tolist(),
        flicker_bias_std=(PAPER_FACTOR * b).tolist(),
        flicker_min_correlation_time=1.0,
        flicker_max_correlation_time=10000.0,
        flicker_components=16,
    )


def published_approximation(coefficients, t):
    n, b, k = coefficients
    return np.sqrt(n * n / t + (b * PAPER_FACTOR) ** 2 + k * k * t / 3)


def evaluate() -> Iterator[dict]:
    """One line per method, panel and printed trace."""
    for method, label in enumerate(LABELS):
        axis = finite_model(method)
        for panel in repeated_studies("ADIS16470"):
            i = "XYZ".index(panel.axis)
            params = means(method)[i]
            for line, trace in panel.traces.items():
                tau = np.asarray(trace.tau_s)
                y = np.asarray(trace.observed_si)
                expected = published_approximation(params, tau)
                simulated = np.sqrt(sum(components(axis, tau).values()))[i]
                ratio = y / expected
                err = np.log10(ratio)
                over = np.log10(simulated / y)
                net = trace.reading_allowance_decades
                yield dict(
                    method=label,
                    study=panel.group,
                    axis=panel.axis,
                    trace=line,
                    points=len(tau),
                    source=panel.url,
                    sha256=panel.source_sha256,
                    coefficient_page=18,
                    box_pt=TABLE_BOX_PT,
                    n_si=params[0],
                    b_si=params[1],
                    k_si=params[2],
                    tau_s=tau.tolist(),
                    source_si=y.tolist(),
                    paper_deviation_si=expected.tolist(),
                    finite_deviation_si=simulated.tolist(),
                    mean_parameter_log_rms=np.sqrt(np.mean(err**2)),
                    finite_log_rms=np.sqrt(np.mean(over**2)),
                    paper_above_count=int(np.sum(err <= 0)),
                    finite_above_count=int(np.sum(over >= 0)),
                    paper_under_by_more_than_reading_allowance=int(np.sum(err > net)),
                    paper_max_measured_over_model=max(ratio),
                    finite_max_measured_over_model=max(y / simulated),
                    full_trace_close=bool(max(abs(err)) + net <= LOG_TOLERANCE),
                )


def simulation():
    """Verify the finite approximation, including its axis-specific flicker bank."""
    period = catalog["ADIS16470"].resolve().sample_period_s
    for method, label in enumerate(LABELS):
        axis = finite_model(method)
        for t in (1, 10, 100, 300, 1800, 3600):
            seed = [416470, method, t]
            w = window(axis, period, round(t / period), np.random.default_rng(seed))
            np.testing.assert_allclose(w["rms"][0], w["sigma"][0], rtol=0.08)
            for i, name in enumerate("XYZ"):
                yield dict(
                    method=label,
                    axis=name,
                    seed=seed,
                    dt_s=period,
                    averaging_s=t,
                    record_s=w["record_s"],
                    paths=RUNS,
                    blocks=WINDOWS,
                    paper_adev_si=published_approximation(means(method)[i], t),
                    finite_continuous_si=w["continuous_deviation"][i],
                    finite_discrete_si=w["sigma"][0][i],
                    finite_empirical_si=w["rms"][0][i],
                )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", type=Path)
    args = p.parse_args()
    if args.sources:
        verify(args.sources)
    rows = list(evaluate())
    OUT.mkdir(parents=True, exist_ok=True)
    write(rows, OUT / "adis16470_published.csv")
    write(list(simulation()), OUT / "adis16470_finite.csv")
    for name in LABELS:
        for group in ("runs_X", "runs_Y", "runs_Z", "devices_X"):
            part = [r for r in rows if r["method"] == name and r["study"] == group]
            print(
                name,
                group,
                sum(x["paper_under_by_more_than_reading_allowance"] for x in part),
                "below of",
                sum(x["points"] for x in part),
                "peak ratio",
                round(max(r["paper_max_measured_over_model"] for r in part), 2),
            )


if __name__ == "__main__":
    main()
