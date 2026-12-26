"""Retrospective 0.1–7,200 s figure checks for ADIS16475 and ADIS16477 at 25 °C."""

import csv
from typing import Literal, NamedTuple
from collections.abc import Iterator
from research.records import destination
from io import StringIO

import numpy as np

from imu_error_model.qualification import AxisTrace, figure_comparison, short_noise_case
from imu_error_model.qualification.comparison import LOG_TOLERANCE
from research.allan.capture.figure_paths import Axis, FigurePath, grid_seconds, verify_paths
from research.allan.models.fit import UNITS
from research.allan.models.growth import solve
from research.allan.validation.replay import compare

LIMIT = 7200


class WindowReading(NamedTuple):
    """One source sample, in the printed unit, with its original fit or check role."""

    sha256: str
    page: int
    figure: int
    sensor: str
    axis: Axis
    unit: str
    tau_s: float
    deviation: float
    role: Literal["white fit", "slow fit", "path check", "2 h check"]
    reading_allowance_decades: float
####


class Samples(NamedTuple):
    times: np.ndarray
    printed: np.ndarray
    training: np.ndarray
    path_bins: int
    readings: list[WindowReading]
####


def samples(panel: FigurePath, axis: Axis, trace: AxisTrace) -> Samples:
    """Sample the original path in printed units, without running an optimizer."""
    x, y, _ = panel.coordinates(axis)
    if (
        x[0] > -1
        or x[-1] < np.log10(LIMIT)
        or np.any((np.diff(x) > 0.125) & (x[1:] >= -1) & (x[:-1] <= np.log10(LIMIT)))
    ):
        raise ValueError("Missing path coverage")
    ####
    # Preserve the historical fit inputs exactly. Check intermediate points
    # against the vector path directly, never a line between the tabulated readings.
    primary = dict(zip(trace.tau_s, trace.printed_values, strict=True))
    training = np.array([t for t in primary if 1 < t < LIMIT and t not in trace.supplemental_s])
    grid = grid_seconds(np.arange(-1, np.log10(LIMIT), 0.125))
    centers = 10.0 ** x[(x >= -1) & (x <= np.log10(LIMIT))]
    times = np.unique(np.r_[centers, grid, training, float(LIMIT)])
    printed = 10.0 ** np.interp(np.log10(times), x, y)
    for i, t in enumerate(times):
        if t in primary:
            printed[i] = primary[t]
        ####
    ####
    rows: list[WindowReading] = []
    for i in np.flatnonzero(np.isin(times, grid) | (times == LIMIT)):
        t = times[i]
        role = ("white fit" if t <= 1 else "slow fit") if t in primary else "path check"
        if t == LIMIT:
            role = "2 h check"
        ####
        rows.append(
            WindowReading(
                panel.sha256,
                panel.page,
                panel.figure,
                panel.sensor,
                axis,
                panel.unit,
                float(t),
                float(printed[i]),
                role,
                trace.reading_allowance_decades,
            )
        )
    ####
    return Samples(times, printed, training, len(centers), rows)
####


def screen_axis(series: Samples, unit: str, white_variance: float) -> dict:
    """Compare candidate codes with the original train grid and all held-out path bins."""
    times, printed, training, _, _ = series
    mask = np.isin(times, training)
    observed = printed * UNITS[unit]
    white = white_variance / times
    allowance = series.readings[0].reading_allowance_decades
    first = np.flatnonzero(mask & (times >= 300))[0]
    change = float(np.log10(observed[-1] / observed[first]))
    tail = observed[mask & (times >= 300)]
    # Use only calibration points to select the slow terms. Require a sustained
    # rise above reading precision and a material improvement before adding K.
    rising = np.log10(tail[-1] / tail.min()) > 2 * allowance and tail[-2] > tail.min()
    models = {}
    for code in ("F", "FR"):
        result = solve(times, white[None, :], observed[None, :], mask, code)
        predicted = result["prediction"][0]
        residual = np.log10(predicted / observed)
        peak = np.argmax(abs(residual))
        models[code] = dict(
            amplitudes_si=result["amplitudes"],
            train_rms=result["train"],
            max_error=float(abs(residual[peak])),
            worst_s=float(times[peak]),
            change=float(np.log10(predicted[-1] / predicted[first])),
            endpoint_ratio=float(predicted[-1] / observed[-1]),
        )
    ####
    choice = "FR" if rising and models["FR"]["train_rms"] < 0.8 * models["F"]["train_rms"] else "F"
    fit = models[choice]
    failures = []
    if fit["max_error"] > LOG_TOLERANCE:
        failures.append("path residual")
    ####
    if abs(change) > 2 * allowance and change * fit["change"] <= 0:
        failures.append("late direction")
    ####
    return dict(
        model=choice,
        models=models,
        train_s=training.tolist(),
        first_s=0.1,
        last_s=LIMIT,
        white_si=float(np.sqrt(white_variance)),
        reading_allowance=allowance,
        failures=failures,
        sensitive=fit["max_error"] + allowance > LOG_TOLERANCE,
        change=change,
        path_bins=series.path_bins,
        at_limit=float(printed[-1]),
        unit=unit,
    )
####


class WindowPanel(NamedTuple):
    panel: FigurePath
    axis: Axis
    samples: Samples
    white_variance: float
####


def windows() -> Iterator[WindowPanel]:
    """Return each shared axis once. All grades must agree on its white input and sample roles."""
    for panel in verify_paths():
        if panel.sha256[:4] not in ("784f", "3e81"):
            continue
        ####
        for i, axis in enumerate(("X", "Y", "Z")):
            common = None
            for device in panel.devices:
                case = short_noise_case(device)
                fig = figure_comparison(device, sensor=panel.sensor)
                if not case or not fig or fig.source_sha256 != panel.sha256 or case.source_sha256 != panel.sha256:
                    raise ValueError(f"Unreviewed input for {device}")
                ####
                cfg = case.document.gyroscope if panel.sensor == "gyro" else case.document.accelerometer
                variance = cfg.noise_covariance[i][i]
                trace = fig.axes[axis]
                if case.readings_s[panel.sensor + " " + axis] != tuple(t for t in trace.tau_s if 0.1 <= t <= 1):
                    raise ValueError("Inconsistent white fit")
                ####
                if common is not None and (
                    variance != common[0]
                    or trace.tau_s != common[1].tau_s
                    or trace.printed_values != common[1].printed_values
                ):
                    raise ValueError("Inconsistent shared figure")
                ####
                common = variance, trace
            ####
            if common is None:
                raise ValueError("No assigned device")
            ####
            yield WindowPanel(panel, axis, samples(panel, axis, common[1]), common[0])
        ####
    ####
####


def window_csv() -> str:
    """Export the ADIS window study from the reviewed paths and historical fit assignments."""
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(WindowReading._fields)
    for window in windows():
        writer.writerows(window.samples.readings)
    ####
    return stream.getvalue()
####


def verify_windows(reviews: dict) -> None:
    """Replay each eligible fit, checking previous decisions when present in the review."""
    for panel, axis, series, variance in windows():
        result = screen_axis(series, panel.unit, variance)
        for device in panel.devices:
            entry = reviews[device]["panels"][panel.sensor]["axes"][axis]
            if "window" in entry:
                compare(result, entry["window"], f"{device}/{panel.sensor}/{axis}/window")
            ####
            entry["window"] = result
        ####
    ####
    for review in reviews.values():
        rows = [a["window"] for p in review["panels"].values() for a in p["axes"].values() if "window" in a]
        if rows:
            if len(rows) != 6 or review["passes"] or review["replay_passes"]:
                raise ValueError("Window study needs six previously withheld axes")
            ####
            review["window_passes"] = all(not r["failures"] for r in rows)
            review["window_sensitive"] = any(r["sensitive"] for r in rows)
        ####
    ####
####


if __name__ == "__main__":
    out = destination("allan.adis_window")
    out.write_text(window_csv(), encoding="utf-8", newline="")
    print(out)
####
