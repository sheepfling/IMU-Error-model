"""Experimental 25 °C path fits. Rebuild with python -m research.allan.models.adis_paths."""

import csv
from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Final, Literal
from zlib import crc32

import numpy as np
from pydantic import JsonValue, NonNegativeFloat, PositiveFloat, TypeAdapter

from examples.catalog.replay import ensemble
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import figure_comparison, repeated_studies, short_noise_case
from imu_catalog.qualification.analytical import components, ou_variance, prediction
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.capture.figure_paths import Axis, FigurePath, verify_paths
from research.allan.models.reviewed import FitStudy, IndependentStudy, Panel, PathAxis
from research.records import Record
from research.allan.models.solver import minimize
from research.allan.models.growth import flicker
from research.allan.models.scenario_channels import with_dynamics
from research.allan.models.window_fit import UNITS

__all__ = [
    "Candidate", "FIELDS", "SENSORS", "LIMITS", "PathData", "build", "candidate", "configure", "evaluate", "export", "samples",
]

LIMITS: Final = {"ADIS16470": 3600, **{f"ADIS1647{k}-{v}": 7200 for k in (5, 7) for v in (1, 2, 3)}}
SENSORS: Final[tuple[Literal["gyro", "accel"], ...]] = ("gyro", "accel")
FIELDS: Final = {"gyro": "gyroscope", "accel": "accelerometer"}


class Candidate(Record):
    """One fitted kernel bank. N is white, F flicker, G stationary drift and R bias diffusion."""

    code: str
    train_l4: NonNegativeFloat
    amplitudes_si: dict[str, NonNegativeFloat]
    train_s: tuple[PositiveFloat, ...] = ()

    def export(self) -> dict[str, JsonValue]:
        """Serialize coefficients and include training times only for discrete sample fits."""
        return self.model_dump(mode="json", exclude_unset=True)
    ####
####


@dataclass(frozen=True, slots=True, eq=False)
class PathData:
    """Observed Allan deviation in SI units on the source grid, with log10 reading allowance."""

    tau: np.ndarray
    observed: np.ndarray
    white: float
    allowance: float
    limit: float

    def training(self, end: float) -> np.ndarray:
        # Leave alternating path bins and the exact upper endpoint out of the optimization.
        mask = (self.tau > 1) & (self.tau < end)
        mask[np.flatnonzero(mask)[1::2]] = False
        return mask
    ####
####


def samples(panel: FigurePath, axis: Axis, device: str) -> PathData:
    figure = figure_comparison(device, sensor=panel.sensor)
    if not figure or figure.provisional or panel.sha256 != figure.source_sha256 or figure.condition != "TC 25 °C":
        raise ValueError("Expected the reviewed 25 °C figure")
    ####
    trace = figure.axes[axis]
    if trace.printed_statistic != "deviation" or trace.printed_unit != panel.unit:
        raise ValueError("Expected Allan deviation in the original units")
    ####
    limit = LIMITS[device]
    x, y, _ = panel.coordinates(axis)
    if x[0] > -1 or x[-1] < np.log10(limit) or np.max(np.diff(x)[x[1:] >= -1]) > 0.125:
        raise ValueError("Incomplete path")
    ####
    # Include exact boundaries. Never resample beyond the digitized path.
    times = np.unique(np.r_[10**x[x > -1], 0.1, limit])
    values = 10**np.interp(np.log10(times), x, y) * UNITS[panel.unit]
    if axis == "unspecified" and device == "ADIS16470":
        white = getattr(catalog[device].resolve().config, FIELDS[panel.sensor]).white_noise_density
    else:
        short = short_noise_case(device)
        if not short or short.source_sha256 != panel.sha256:
            raise ValueError("Missing matching short-window fit")
        ####
        i = "XYZ".index(axis)
        white = np.sqrt(getattr(short.document, FIELDS[panel.sensor]).noise_covariance[i][i])
    ####
    return PathData(times, values, float(white), trace.reading_allowance_decades, limit)
####


def candidate(data: PathData, mask: np.ndarray, kernels: Mapping[str, np.ndarray]) -> Candidate:
    """Minimize fourth powers of log deviation errors to penalize local misses."""
    t = data.tau[mask]
    if not kernels or (kernels.keys() - set("NFGR")) or ("N" in kernels and data.white):
        raise ValueError("Expected known variance kernels and only one white noise source")
    ####
    if not len(t) or any(kernel.shape != t.shape for kernel in kernels.values()):
        raise ValueError("Every kernel must cover the training grid")
    ####
    target = data.observed[mask]**2
    white = data.white**2 / (t * target)
    raw = np.array(list(kernels.values())) / target
    scales = raw.max(axis=1)
    if not np.isfinite(raw).all() or np.any(raw < 0) or np.any(scales == 0):
        raise ValueError("A variance kernel must be finite, nonnegative and nonzero")
    ####
    basis = raw / scales[:, None]

    def residual(v):
        return np.log(white + v @ basis)**2
    ####

    def jac(v):
        total = white + v @ basis
        return (basis * (2 * np.log(total) / total)).T
    ####

    fit = minimize(residual, np.full(len(scales), 0.5), jac, (0, np.inf), gtol=1e-12)
    if not fit.success:
        raise ValueError(fit.message)
    ####
    score = np.mean(fit.fun**2)**0.25 / (2 * np.log(10))
    return Candidate(code="".join(kernels), train_l4=float(score),
                amplitudes_si=dict(zip(kernels, np.sqrt(fit.x / scales).tolist(), strict=True)))
####


def select(data: Mapping[str, PathData], end: float) -> tuple[float | None, dict[str, Candidate]]:
    """Select a single channel correlation time, allowing each axis to omit drift."""
    cases = {}
    for name, path in data.items():
        mask = path.training(end)
        t, y = path.tau[mask], path.observed[mask]
        if len(t) < 10:
            raise ValueError("Insufficient calibration points")
        ####
        f = flicker(t)
        base = candidate(path, mask, {"F": f})
        tail = y[t >= end / 10]
        rise = np.log10(np.median(tail[-3:]) / tail.min()) > 2 * path.allowance
        walk = candidate(path, mask, {"F": f, "R": t / 3}) if rise else None
        cases[name] = mask, t, f, base, walk
    ####

    def at_time(time: float | None) -> dict[str, Candidate]:
        result = {}
        for name, (mask, t, f, base, walk) in cases.items():
            options = [base]
            if walk:
                options.append(walk)
            ####
            if time:
                g = ou_variance(t, time, 1.)
                options.append(candidate(data[name], mask, {"F": f, "G": g}))
            ####
            best = min(options, key=lambda fit: fit.train_l4)
            # Require a material reduction before adding a slow process.
            result[name] = best if best.train_l4 < 0.8 * base.train_l4 else base
        ####
        return result
    ####

    def score(rows: Mapping[str, Candidate]) -> float:
        return sum(row.train_l4**4 for row in rows.values())
    ####

    # Restrict GM to time scales whose turnover could be seen in the training span.
    trials = [(None, at_time(None))] + [(float(t), at_time(t)) for t in np.geomspace(1, end / 2, 33)]
    return min(trials, key=lambda trial: score(trial[1]))
####


def configure(
    base: AxisConfig, data: Mapping[str, PathData], time: float | None,
    levels: Mapping[str, Mapping[str, float]],
) -> AxisConfig:
    """Replace prior slow amplitudes. Preserve unrelated calibration and output settings."""
    if data.keys() != levels.keys() or set(data) not in (set("XYZ"), {"unspecified"}):
        raise ValueError("Match all three axes or a single unidentified trace")
    ####
    x, y, z = ("X", "Y", "Z") if "X" in data else ("unspecified",) * 3
    def amplitudes(code: str) -> tuple[float, float, float]:
        return levels[x].get(code, 0.), levels[y].get(code, 0.), levels[z].get(code, 0.)
    ####
    return with_dynamics(
        base, flicker=amplitudes("F"), stationary=amplitudes("G"),
        correlation_s=time if any(amplitudes("G")) else None, walk=amplitudes("R"),
        white=(data[x].white, data[y].white, data[z].white) if "X" in data else None,
    )
####


def evaluate(base: AxisConfig, data: dict[str, PathData], limit: float) -> tuple[AxisConfig, dict[str, PathAxis]]:
    """Return the configured triad and full, blocked and interleaved diagnostics by source axis."""
    time, fits = select(data, limit)
    cfg = configure(base, data, time, {a: fit.amplitudes_si for a, fit in fits.items()})
    cut = limit / 4
    early_time, early = select(data, cut)
    prefix = configure(base, data, early_time, {a: fit.amplitudes_si for a, fit in early.items()})
    stats = {}
    for name, path in data.items():
        i = 0 if name == "unspecified" else "XYZ".index(name)
        t = path.tau
        def prediction(axis):
            return np.sqrt(np.asarray(sum(components(axis, t).values()))[i])
        ####
        y = prediction(cfg)
        error = np.log10(y / path.observed)
        past = t <= limit
        late = past & (t >= 300)
        holdout = past & (t >= cut)
        held = np.log10(prediction(prefix)[holdout] / path.observed[holdout])
        alternating = past & (t > 1) & ~path.training(limit)
        peak = np.argmax(np.where(past, abs(error), -1))
        first, last = np.flatnonzero(late)[[0,-1]]
        delta = np.log10(path.observed[last]/path.observed[first])
        failures = []
        if abs(error[peak]) > LOG_TOLERANCE:
            failures.append("path residual")
        ####
        if abs(delta) > 2 * path.allowance and delta * (y[last]-y[first]) <= 0:
            failures.append("late direction")
        ####
        def rms(e):
            return float(np.mean(e**2)**0.5)
        ####
        stats[name] = PathAxis.model_validate(dict(**fits[name].export(), prefix=early[name].export(), prefix_correlation_s=early_time,
                           training_bins=int(path.training(limit).sum()), checked_bins=int(past.sum()),
                           white_si=path.white, endpoint_si=float(path.observed[last]),
                           withheld_rms=rms(held), withheld_from_s=cut, interleaved_rms=rms(error[alternating]),
                           late_rms=rms(error[late]), nominal_late_rms=rms(np.log10(prediction(base)[late]/path.observed[late])),
                           worst_s=float(t[peak]), max_error=float(abs(error[peak])), allowance=path.allowance,
                           sensitive=bool(abs(error[peak]) + path.allowance > LOG_TOLERANCE),
                           endpoint_ratio=float(y[last]/path.observed[last]), failures=failures,
                           beyond_max_error=float(max(abs(error[~past]))) if any(~past) else None))
    ####
    return cfg, stats
####


def transfer(device: str, doc: ProfileDocument, limit: float) -> dict[str, IndependentStudy]:
    """Keep independent recordings separate. Score only overlapping late averaging times."""
    checks = {}
    for study in repeated_studies(device):
        scores = []
        for trace in study.traces.values():
            t = np.asarray(trace.tau_s)
            mask = (t >= 300) & (t <= limit)
            if not mask.any():
                continue
            ####
            predicted = prediction(doc, study.sensor, study.axis, tuple(t[mask]))
            if not predicted:
                continue
            ####
            difference = np.log10(predicted / np.asarray(trace.observed_si)[mask])
            scores.append(float(np.sqrt(np.mean(difference**2))))
        ####
        if scores:
            if study.sensor not in ("gyro", "accel") or study.axis not in ("X", "Y", "Z"):
                raise ValueError("Unknown independent study channel or axis")
            ####
            checks[study.group] = IndependentStudy(title=study.title, url=study.url, sha256=study.source_sha256,
                                       condition=study.condition, sensor=study.sensor, axis=study.axis,
                                       traces=len(scores), median_rms=float(np.median(scores)))
        ####
    ####
    return checks
####


def build() -> dict[str, dict[str, JsonValue]]:
    """Export reviewed panel diagnostics and any eligible inactive document by exact part number."""
    panels = verify_paths()
    results = {}
    for device, limit in LIMITS.items():
        profile = catalog[device].resolve()
        details, fields = {}, {}
        for sensor, field in FIELDS.items():
            panel, = [p for p in panels if device in p.devices and p.sensor == sensor]
            data = {a: samples(panel, a, device) for a in panel.strokes}
            cfg, stats = evaluate(getattr(profile.config, field), data, limit)
            details[sensor] = Panel(sha256=panel.sha256, page=panel.page, figure=panel.figure, axes=dict(stats),
                                   correlation_s=cfg.bias_correlation_time)
            fields[field] = cfg
        ####
        metadata = profile.metadata.model_copy(update={
            "active": False, "grade": "Experimental 25 °C Allan fit", "revision": f"{device} · path fit v1",
            "tags": ("path_fit", "unqualified_run"),
        })
        doc = ProfileDocument(model_name=f"{device} · 25 °C Allan comparison only · 0.1–{limit} s",
                              sample_period_s=profile.sample_period_s, metadata=metadata, **fields)
        passed = all(not axis.failures for panel in details.values() for axis in panel.axes.values())
        result = FitStudy.model_validate(dict(panels=details, interval_s=(0.1, limit), path_passes=passed,
                                               independent=transfer(device, doc, limit), document=doc if passed else None))
        # Preserve the historical path_passes name and explicit profile defaults in the download.
        row = result.model_dump(mode="json", exclude_unset=True, exclude={"document"})
        row["path_passes"] = row.pop("passed")
        row["document"] = doc.model_dump(mode="json") if passed else None
        results[device] = row
    ####
    return results
####


def comparison_csv(device: str, result: FitStudy, doc: ProfileDocument, directory: Path) -> None:
    """Audit the original figure ordinates, including diagnostics outside the displayed bounds."""
    if result.interval_s is None:
        raise ValueError("Missing path interval")
    ####
    low, high = result.interval_s
    with (directory / f"{device}.readings.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["sensor", "axis", "tau_s", "unit", "reading", "nominal", "experimental",
                         "fit_over_reading", "region", "source", "sha256"])
        for sensor in SENSORS:
            source = figure_comparison(device, sensor=sensor)
            if not source or source.source_sha256 != result.panels[sensor].sha256:
                raise ValueError("Figure and reviewed comparison differ")
            ####
            for name, trace in source.axes.items():
                fitted = prediction(doc, sensor, name, trace.tau_s)
                unit = UNITS[trace.printed_unit]
                for t, y, base, model in zip(trace.tau_s, trace.printed_values, trace.predicted_si, fitted, strict=True):
                    writer.writerow([sensor, name, t, trace.printed_unit, y, base / unit, model / unit,
                                     model / unit / y, "figure comparison" if low <= t <= high else "extrapolation",
                                     source.url, source.source_sha256])
                ####
            ####
        ####
    ####
####


def export(review: object, directory: Path) -> None:
    """Materialize runnable, inactive profiles and separate numerical checks for accepted path comparisons."""
    directory.mkdir(parents=True, exist_ok=True)
    for device, result in TypeAdapter(dict[str, FitStudy]).validate_python(review).items():
        if not result.passed:
            continue
        ####
        doc = result.document
        if doc is None or result.interval_s is None:
            raise ValueError("Missing accepted document or path interval")
        ####
        comparison_csv(device, result, doc, directory)
        (directory / f"{device}.json").write_text(doc.model_dump_json(indent=2) + "\n", encoding="utf-8")
        checks = {}
        end = result.interval_s[1]
        for sensor, field in FIELDS.items():
            times = [0.1, 1, 10, 100, 300, 1000, 1800, 3600, end]
            sample = ensemble(getattr(doc, field), doc.sample_period_s, times, 512,
                              crc32(f"{device}/{sensor}/path-v1".encode()), 1.)
            sample["max_relative_error"] = float(np.max(abs(np.array(sample["simulated"])/sample["expected"] - 1)))
            if sample["max_relative_error"] > 0.08:
                raise ValueError(f"Simulation check failed for {device}/{sensor}")
            ####
            checks[sensor] = sample
        ####
        (directory / f"{device}.checks.json").write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
    ####
####


if __name__ == "__main__":
    target = Path("artifacts/research/proposed/adis_paths_fit.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    review = build()
    target.write_text(json.dumps(review, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    export(review, target.parent / "adis_comparisons")
    print(target)
####
