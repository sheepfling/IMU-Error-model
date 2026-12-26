"""Diagnose mean curves falling faster than the continuous additive model permits.

A hypothetical independent error at each angle/velocity boundary contributes
a second difference to neighboring *rate averages*. These checks do not
change the rate quantizer in the package or create any hardware profile.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from imu_error_model.qualification import figure_comparison, run_scenario, stress_case

from research.allan.capture.figure_paths import verify_paths
from research.allan.models.fit import UNITS
from research.allan.models.growth import components

HERE = Path(__file__).parents[1]
EXTRA = HERE / "data/pulse_interleaved.json"
RESULT = HERE / "results/endpoint_checks.json"
PULSE = "sbg_pulse_80"
HASH = "2ab93177beee08e52948476a371f084db8da4f2f722bb6de6c5660c42e9785ec"


def extract(cache: Path) -> dict:
    """Read new disjoint 25-column neighborhoods without selecting by model residual."""
    from PIL import Image
    from research.allan.capture.pulse import COLORS, trace

    source = cache / (HASH + ".png")
    if sha256(source.read_bytes()).hexdigest() != HASH:
        raise ValueError("Expected the original Pulse-80 gyroscope figure")
    figure, = (r for r in json.loads((HERE / "data/pulse_points.json").read_bytes()) if r["sha256"] == HASH)
    previous = json.loads((HERE / "data/pulse_axes.json").read_bytes())[HASH]
    joint = json.loads((HERE / "data/pulse_checks.json").read_bytes())
    if joint["sha256"] != HASH:
        raise ValueError("Recheck supplemental readings")
    columns = sorted(set(
        int(r[0]) for r in figure["pixels"] + joint["pixels"] + sum(previous.values(), [])
    ))
    # A column before the first sample, then integer midpoints of the ten
    # gaps up to the first jointly visible mean. No model values enter here.
    early = [x for x in columns if x <= figure["pixels"][0][0]]
    xs = [174, *((a+b)//2 for a, b in zip(early, early[1:]))]
    if len(xs) != 11 or min(abs(x-prev) for x in xs for prev in columns) <= 24:
        raise ValueError("The new and old column neighborhoods must be disjoint")
    with Image.open(source) as image:
        pixels = np.array(image.convert("RGB"), dtype=np.int16)
    axes = {}
    for label, color in zip("XYZ", COLORS, strict=True):
        mask = np.max(abs(pixels-color), axis=2) < 40
        rows = []
        for x in xs:
            score, y = trace(mask, x)
            rows.append([x, y if score == 25 else None, int(score)])
        axes[label] = dict(rgb=list(color), samples=rows)
    return dict(
        sha256=HASH, url=figure["image_url"], devices=figure["devices"],
        unit=figure["unit"], log_ticks=figure["log_ticks"],
        frame="Original image, upper left in pixels. Each row is [x, mean y or null, continuous columns].",
        method="Existing color and continuity test. Require all 25 columns. Omit dotted spread and overlapped lines.",
        assumption="Same published figure as the fit, different pixels. These are not independent hardware runs.",
        axes=axes,
    )


def interleaved() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Map visible mean labels to averaging seconds and SI rate deviations."""
    from research.allan.validation.qualification import read as calibrate

    record = json.loads(EXTRA.read_bytes())
    original, = (r for r in json.loads((HERE / "data/pulse_points.json").read_bytes()) if r["sha256"] == HASH)
    ticks = record["log_ticks"]
    if (record["sha256"], record["unit"], ticks) != (HASH, "°/h", original["log_ticks"]):
        raise ValueError("Changed Pulse source or calibration")
    result = {}
    for axis, trace in record["axes"].items():
        samples = [(x, y) for x, y, n in trace["samples"] if y is not None and n == 25]
        if samples:
            x, y = np.asarray(samples).T
            result[axis] = (calibrate(x, ticks["x_px_seconds"]),
                            np.deg2rad(calibrate(y, ticks["y_px_value"])) / 3600.)
    if result.keys() != {"Y", "Z"}:
        raise ValueError("Review newly visible or missing Pulse-80 axes")
    return result


def estimate(t: np.ndarray, y: np.ndarray, base: np.ndarray) -> float:
    """Fit nonnegative endpoint standard deviation in radians or m/s, never a rate step."""
    from scipy.optimize import least_squares

    if len(t) < 2 or min(t) <= 0 or min(y) <= 0 or min(base) <= 0:
        raise ValueError("Expected at least two positive samples")
    # Fit a variance, scaled by the median squared increment. Zero is admissible.
    scale = np.median((t*y)**2)
    kernel = scale / t**2
    squared = base**2

    def residual(params):
        return .5*np.log((squared + params[0]*kernel)/y**2)

    def derivative(params):
        return (.5*kernel/(squared + params[0]*kernel))[:, None]

    if np.all(base >= y):
        return 0.
    fit = least_squares(residual, [1.], jac=derivative, bounds=(0., np.inf))
    if not fit.success:
        raise RuntimeError(fit.message)
    return float(np.sqrt(scale * fit.x[0]/3))


def score(t, y, base, q: float, allowance: float) -> dict:
    """Retain exact scores at the original times, including mismatches."""
    pred = np.hypot(base, np.sqrt(3.)*q/t)
    errors = np.log10(pred/y)
    j = np.argmax(abs(errors))
    return dict(points=len(t), rms=float(np.sqrt(np.mean(errors**2))), peak=float(abs(errors[j])),
                worst_s=float(t[j]), worst_ratio=float(pred[j]/y[j]),
                peak_with_reading_margin=float(abs(errors[j])+allowance))


def study(device, sensor, axis, checks):
    panel = figure_comparison(device, sensor=sensor)
    trace = panel.axes[axis]
    if panel.provisional or trace.additive_limits().conflict != "additive_shape":
        raise ValueError("Recheck inclusion criteria")
    t, y = np.array(trace.tau_s), np.array(trace.observed_si)
    early = t <= 1
    train = early & (np.arange(len(t)) % 2 == 0)
    case = run_scenario(device) or stress_case(device)
    cfg = getattr(case.document, "gyroscope" if sensor == "gyro" else "accelerometer")

    def alternative(x):
        return np.sqrt(sum(components(cfg, x).values()))["XYZ".index(axis)]

    # Bound x sensitivity for a possible slope of -1 as well as -1/2.
    allowance = max(trace.reading_allowance_decades, trace.edge_height_decades + trace.edge_position_decades)
    if device == PULSE:
        (ax, va), (bx, vb) = json.loads(EXTRA.read_bytes())["log_ticks"]["x_px_seconds"]
        allowance = trace.reading_allowance_decades + abs(np.log10(vb/va)/(bx-ax))
    elif device == "xsens_mti_630":
        from research.lidar import xsens_curves

        image = json.loads(xsens_curves.FILES.read_bytes())["panels"]["gyroscope"]
        if image["sha256"] != panel.source_sha256:
            raise ValueError("Check the Xsens calibration")
        allowance = 2*xsens_curves.pixel_margin(image, 1.)
    result = {}
    for model, baseline in (("nominal", np.array(trace.predicted_si)), (case.kind, alternative(t))):
        q = estimate(t[early], y[early], baseline[early])
        split = estimate(t[train], y[train], baseline[train])
        row = dict(
            endpoint_std_si=q, first_integral_std_si=np.sqrt(2.)*q, alternating_std_si=split,
            original_early=score(t[early], y[early], baseline[early], 0., allowance),
            early=score(t[early], y[early], baseline[early], q, allowance),
            alternating=score(t[early & ~train], y[early & ~train], baseline[early & ~train], split, allowance),
            after_one_s=score(t[~early], y[~early], baseline[~early], q, allowance),
            prediction_si=np.hypot(baseline, np.sqrt(3.)*q/t).tolist(),
        )
        if checks is not None:
            t2, y2 = checks
            if model == "nominal":
                n = baseline[0]*np.sqrt(t[0])
                np.testing.assert_allclose(baseline, n/np.sqrt(t), rtol=1.e-10)
                base2 = n / np.sqrt(t2)
            else:
                base2 = alternative(t2)
            row["supplement"] = score(t2, y2, base2, q, allowance)
        result[model] = row
    return dict(
        device=device, shared_panel=list(panel.shared_devices), sensor=sensor, axis=axis,
        source_sha256=panel.source_sha256, url=panel.url, title=panel.title,
        tau_s=t.tolist(), observed_si=y.tolist(), alternating_calibration_s=t[train].tolist(),
        allowance_decades=float(allowance), models=result,
    )


def sanity_check() -> dict:
    """Check second differences using independent boundaries, shared by adjacent increments."""
    seed, trials, count = 9621, 65536, 12
    eta = np.random.default_rng(seed).standard_normal((trials, count+1))
    errors = np.diff(eta, axis=1)
    # The first two rows estimate lag-zero and lag-one increment covariance,
    # in units of endpoint variance. The integral telescopes.
    return dict(
        seed=seed, trials=trials, windows=count,
        increment=float(np.mean(errors**2)), lag_one=float(np.mean(errors[:, 1:]*errors[:, :-1])),
        allan_factor=float(.5*np.mean(np.diff(errors, axis=1)**2)),
        integral_factor=float(np.mean(errors.sum(axis=1)**2)), expected=[2, -1, 3, 2],
    )


def build() -> dict:
    """Test the three distinct nominal panels excluded by the additive slope screen."""
    extra = interleaved()
    path, = [p for p in verify_paths() if "ADIS16475-1" in p.devices and p.sensor == "accel"]
    x, y, _ = path.coordinates("Z")
    use = (x <= 0) & (x >= path.log10_bounds[0])
    dense = (10.**x[use], 10.**y[use]*UNITS[path.unit])
    panels = [
        study("ADIS16475-1", "accel", "Z", dense),
        study("xsens_mti_630", "gyro", "X", None),
        *(study(PULSE, "gyro", axis, data) for axis, data in extra.items()),
    ]
    return dict(
        scope="Hypothetical endpoint error, measured in rad or m/s. No physical attribution or profile change.",
        method="Independent errors at boundaries. Add 3 times endpoint variance divided by tau squared to Allan variance.",
        calibration="Original samples through 1 s, positive or zero endpoint variance. Error in log10 deviation.",
        supplemental_readings="ADIS existing path centers through 1 s. Pulse new columns. Same drawings. No independent run.",
        uncertainty="Reading perturbation only. Fitted base terms may already depend on the same drawing.",
        checks=sanity_check(), panels=panels,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, help="Re-read original PNG from a digest-named file")
    args = parser.parse_args()
    if args.images:
        EXTRA.write_text(json.dumps(extract(args.images), indent=2, ensure_ascii=False) + "\n")
    RESULT.write_text(json.dumps(build(), indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(RESULT)
