"""Retrospective 0.1–7,200 s figure checks for ADIS16475 and ADIS16477 at 25 °C."""

import csv
from io import StringIO

import numpy as np

from imu_error_model.qualification import AxisTrace, figure_comparison, short_noise_case
from imu_error_model.qualification.comparison import LOG_TOLERANCE
from research.allan.capture.figure_paths import Axis, FigurePath, HERE, grid_seconds, verify_paths
from research.allan.models.fit import UNITS
from research.allan.models.growth import solve
from research.allan.validation.replay import compare_csv

READINGS = HERE / "data/adis_window.csv"
LIMIT = 7200


def screen_axis(panel: FigurePath, axis: Axis, trace: AxisTrace, white_variance: float) -> tuple[dict, list]:
    """Return candidate diagnostics and printed-unit samples. Keep later checks out of calibration."""
    x, y, _ = panel.coordinates(axis)
    if x[0] > -1 or x[-1] < np.log10(LIMIT) or np.any((np.diff(x) > 0.125) & (x[1:] >= -1) & (x[:-1] <= np.log10(LIMIT))):
        raise ValueError("Missing path coverage")
    # Preserve the historical fit inputs exactly. Check intermediate points
    # against the vector path directly, never a line between the tabulated readings.
    primary = dict(zip(trace.tau_s, trace.printed_values, strict=True))
    training = np.array([t for t in primary if 1 < t < LIMIT and t not in trace.supplemental_s])
    grid = grid_seconds(np.arange(-1, np.log10(LIMIT), .125))
    centers = 10. ** x[(x >= -1) & (x <= np.log10(LIMIT))]
    times = np.unique(np.r_[centers, grid, training, float(LIMIT)])
    mask = np.isin(times, training)
    printed = 10. ** np.interp(np.log10(times), x, y)
    for i, t in enumerate(times):
        if t in primary:
            printed[i] = primary[t]
    observed = printed * UNITS[panel.unit]
    white = white_variance / times
    allowance = trace.reading_allowance_decades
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
            amplitudes_si=result["amplitudes"], train_rms=result["train"],
            max_error=float(abs(residual[peak])), worst_s=float(times[peak]),
            change=float(np.log10(predicted[-1] / predicted[first])),
            endpoint_ratio=float(predicted[-1]/observed[-1]),
        )
    choice = "FR" if rising and models["FR"]["train_rms"] < .8 * models["F"]["train_rms"] else "F"
    fit = models[choice]
    failures = []
    if fit["max_error"] > LOG_TOLERANCE:
        failures.append("path residual")
    if abs(change) > 2 * allowance and change * fit["change"] <= 0:
        failures.append("late direction")
    rows = []
    for i in np.flatnonzero(np.isin(times, grid) | (times == LIMIT)):
        t = times[i]
        role = ("white fit" if t <= 1 else "slow fit") if t in primary else "path check"
        if t == LIMIT:
            role = "2 h check"
        rows.append([panel.sha256, panel.page, panel.figure, panel.sensor, axis, panel.unit, float(t),
                     float(printed[i]), role, allowance])
    return dict(model=choice, models=models, train_s=training.tolist(), first_s=0.1, last_s=LIMIT,
                white_si=float(np.sqrt(white_variance)), reading_allowance=allowance, failures=failures,
                sensitive=fit["max_error"] + allowance > LOG_TOLERANCE, change=change,
                path_bins=len(centers), at_limit=float(printed[-1]), unit=panel.unit), rows


def review_windows(reviews: dict) -> str:
    """Add diagnostics to each eligible review and return one CSV row per source coordinate."""
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["sha256", "page", "figure", "sensor", "axis", "unit", "tau_s", "deviation",
                     "role", "reading_allowance_decades"])
    assessments = {}
    for panel in verify_paths():
        if panel.sha256[:4] not in ("784f", "3e81"):
            continue
        for device in panel.devices:
            case = short_noise_case(device)
            fig = figure_comparison(device, sensor=panel.sensor)
            if not case or not fig or fig.source_sha256 != panel.sha256 or case.source_sha256 != panel.sha256:
                raise ValueError(f"Unreviewed input for {device}")
            cfg = case.document.gyroscope if panel.sensor == "gyro" else case.document.accelerometer
            for i, axis in enumerate(("X", "Y", "Z")):
                name = panel.sensor + " " + axis
                key = panel.sha256, panel.page, panel.figure, axis
                variance = cfg.noise_covariance[i][i]
                if key not in assessments:
                    result, rows = screen_axis(panel, axis, fig.axes[axis], variance)
                    assessments[key] = result, variance
                    writer.writerows(rows)
                result, reference = assessments[key]
                if variance != reference or case.readings_s[name] != tuple(t for t in fig.axes[axis].tau_s if 0.1 <= t <= 1):
                    raise ValueError("Inconsistent shared figure")
                reviews[device]["panels"][panel.sensor]["axes"][axis]["window"] = result
    for review in reviews.values():
        rows = [a["window"] for p in review["panels"].values() for a in p["axes"].values() if "window" in a]
        if rows:
            if len(rows) != 6 or review["passes"] or review["replay_passes"]:
                raise ValueError("Window study needs six previously withheld axes")
            review["window_passes"] = all(not r["failures"] for r in rows)
            review["window_sensitive"] = any(r["sensitive"] for r in rows)
    return stream.getvalue()


def verify_windows(reviews: dict) -> None:
    """Replay the path interpolation without relaxing any fit or check assignments."""
    compare_csv(review_windows(reviews), READINGS.read_text(encoding="utf-8"), READINGS.name, derived={"deviation"})


if __name__ == "__main__":
    import json

    reviews = json.loads((HERE / "results/family_transfer.json").read_bytes())["axis_screen"]
    sample_csv = review_windows(reviews)
    READINGS.write_text(sample_csv, encoding="utf-8", newline="")
    for device, row in reviews.items():
        if "window_passes" in row:
            print(device, row["window_passes"], row["window_sensitive"],
                  [(sensor + axis, a["window"]["model"], round(a["window"]["models"][a["window"]["model"]]["max_error"], 3))
                   for sensor, p in row["panels"].items() for axis, a in p["axes"].items()])
