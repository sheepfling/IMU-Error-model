"""Digitize the IILABS authors' model separately from the per-axis observations.

Only --images needs the source PNGs. Coordinates use the top-left origin
of the original images. Never assign an unlabeled fit line to an axis.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from imu_error_model.qualification import AxisTrace

HERE = Path(__file__).parent
FILES = HERE / "data/xsens_guides.json"
READINGS = HERE / "data/xsens_measured_figure_digitized.csv"
# left, top, right, bottom tick centers and top decade, checked against the tick labels.
FRAMES = {"gyroscope": (121, 15, 1050, 654, -1), "accelerometer": (125, 15, 1066, 646, -2)}
TRACES = {"X": (162, 18, 46), "Y": (118, 171, 46), "Z": (0, 114, 189)}
COLORS = {"fit": (81, 81, 81), "white": (124, 46, 143), "walk": (236, 176, 32)}


def observations(channel: str) -> dict[str, list[dict]]:
    """Map X, Y, Z to the unedited rows supplied in the LiDAR evidence."""
    with READINGS.open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["channel"] == channel]
    return {a: [r for r in rows if r["axis"] == a] for a in "XYZ"}


def extract(cache: Path) -> dict:
    """Retain all unambiguous samples of each guide, preserving exact pixel centers."""
    from PIL import Image

    sources = json.loads((HERE / "data/register.json").read_bytes())["sources"]
    result = {}
    for name, bounds in FRAMES.items():
        ref = sources["iilabs_"+name]
        path = cache / (ref["sha256"]+".png")
        if sha256(path.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("Unexpected IILABS plot")
        with Image.open(path) as image:
            pixels = np.array(image.convert("RGB"), dtype=np.int16)
        left, top, right, bottom, power = bounds
        curves = {}
        for guide, color in COLORS.items():
            expected = 1 if guide == "fit" or (guide == "white" and name == "gyroscope") else 3
            mask = np.max(abs(pixels-color), axis=2) <= 5
            mask[35:228, 690:1048] = False
            mask[:top+2] = False
            points = []
            for x in range(left+1, right):
                ys = np.flatnonzero(mask[:bottom-1, x])
                runs = np.split(ys, np.where(np.diff(ys) > 1)[0]+1)
                ys = [float(np.mean(v)) for v in runs if len(v) >= 2]
                if len(ys) == expected:
                    points.append([x, *ys])
            curves[guide] = dict(rgb=color, visible_strokes=expected, xy_pixels=points)
        strokes = {}
        for label, color in TRACES.items():
            mask = np.max(abs(pixels-color), axis=2) <= 5
            mask[35:228, 690:1048] = False
            columns = []
            for x in range(left+1, right):
                ys = np.flatnonzero(mask[:, x])
                if len(ys) and top < ys[0] and ys[-1] < bottom:
                    columns.append([x, int(ys[0]), int(ys[-1])])
            strokes[label] = dict(rgb=color, xy_span_pixels=columns)
        result[name] = dict(
            sha256=ref["sha256"], url=ref["url"], locator=ref["locator"], width=pixels.shape[1], height=pixels.shape[0],
            x_log10_s=[[left, -1], [right, 3]], y_log10=[[top, power], [bottom, power-3]],
            unit="deg/s" if name == "gyroscope" else "m/s²", curves=curves, strokes=strokes,
        )
    return dict(
        method="Original PNG pixels, upper left. Rows contain x then sorted stroke centers from top to bottom. "
               "Five levels RGB tolerance per channel, at least two contiguous pixels, no legend or clipped groups. "
               "Keep full groups only. Gyro white lines overlap and cannot be separated by axis.",
        legend_mask_xyxy_exclusive=[690, 35, 1048, 228],
        strokes="Check colored strokes separately. Each nonempty column has x, first y and last y with the same "
                "RGB tolerance and mask. The entire vertical span is allowed in the shape check.",
        role="Check only. The original observations remain in xsens_measured_figure_digitized.csv.",
        panels=result,
    )


def decode(grid, x):
    """Decode log-scale coordinates in the printed units."""
    (left, lo), (right, hi) = grid
    return 10. ** (lo + (hi-lo)*(np.asarray(x)-left)/(right-left))


def guide(panel: dict, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Return averaging seconds and printed values by visible height, highest first."""
    points = np.array(panel["curves"][name]["xy_pixels"])
    x = decode(panel["x_log10_s"], points[:, 0])
    y = decode(panel["y_log10"], points[:, 1:])
    if not np.all(np.diff(x) > 0) or np.any(np.diff(y, axis=1) >= 0):
        raise ValueError("Check guide extraction and ordering")
    return x, y


def fit_guide(t: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Positive variance basis of white, constant level and bias walk on the plotted domain."""
    kernels = np.column_stack([1/t, np.ones_like(t), t/3])
    squared, _, rank, _ = np.linalg.lstsq(kernels/y[:, None]**2, np.ones_like(t), rcond=None)
    if rank != 3 or not np.all(squared > 0):
        raise ValueError("Reassess positive basis for the authors' line")
    return np.sqrt(squared)


def predict(t: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """Reconstruct only the diagnostic overlay within the plotted range."""
    n, floor, walk = levels
    return np.sqrt(n*n/t + floor*floor + walk*walk*t/3.)


def pixel_margin(panel: dict, slope: float) -> float:
    """Worst log10 ordinate change per pixel along both axes for the specified absolute slope."""
    (x0, a), (x1, b) = panel["x_log10_s"]
    (y0, c), (y1, d) = panel["y_log10"]
    return abs((d-c)/(y1-y0)) + slope*abs((b-a)/(x1-x0))


def slope_sensitivity(panel: dict, axis: str, x: np.ndarray, obs: np.ndarray, rows: list[dict]) -> dict:
    """Check coordinate sensitivity using both the supplied bins and original colored strokes."""
    scale = np.pi/180 if panel["unit"] == "deg/s" else 1.
    binned = AxisTrace(tuple(x), tuple(obs*scale), ())
    xy = np.asarray(panel["strokes"][axis]["xy_span_pixels"])
    tau = decode(panel["x_log10_s"], xy[:, 0])
    lo = scale*decode(panel["y_log10"], xy[:, 2])
    hi = scale*decode(panel["y_log10"], xy[:, 1])
    centers = scale*decode(panel["y_log10"], xy[:, 1:].mean(axis=1))
    direct = AxisTrace(tuple(tau), tuple(centers), (), source_interval_si=tuple(zip(lo, hi, strict=True)))
    dx = pixel_margin(panel, .5)
    result = {}
    for name, trace in (("original", binned), ("column_spans", direct)):
        limits = trace.additive_limits()
        result[name] = dict(
            points=len(trace.tau_s), limiting_pair_s=limits.shape_pair_s,
            bound_decades=[replace(trace, reading_allowance_decades=n*dx).additive_limits().shape_error_decades
                           for n in range(3)],
        )
    spreads = [float(r["pixel_y_spread"]) for r in rows]
    return dict(
        allowance_per_pixel_decades=dx, median_original_spread_px=float(np.median(spreads)),
        max_original_spread_px=max(spreads), **result,
    )


def analyze(channel: str, panel: dict) -> dict:
    """Check a split of the gray line, independently read the colored guides and score the XYZ readings."""
    t, y = guide(panel, "fit")
    y = y[:, 0]
    even = np.arange(len(t)) % 2 == 0
    fit = fit_guide(t[even], y[even])
    split = np.log10(predict(t[~even], fit)/y[~even])
    levels = fit_guide(t, y)
    guide_levels = {}
    for name in ("white", "walk"):
        tau, values = guide(panel, name)
        coefficients = values * (np.sqrt(tau) if name == "white" else np.sqrt(3/tau))[:, None]
        middle = np.median(coefficients, axis=0)
        guide_levels[name] = dict(
            count=len(tau), coefficients=middle.tolist(), mean=float(np.mean(middle)),
            log10_p95=np.quantile(abs(np.log10(coefficients/middle)), .95, axis=0).tolist(),
        )
    axes = {}
    for axis, rows in observations(channel).items():
        x = np.asarray([float(r["tau_s"]) for r in rows])
        obs = np.asarray([float(r["adev"]) for r in rows])
        if any(r["unit"] != panel["unit"] for r in rows) or x.min() < t[0] or x.max() > t[-1]:
            raise ValueError("No extrapolation or unit reassignment")
        # Confirm the exact imported pixel-to-value mappings before scoring.
        np.testing.assert_allclose(x, decode(panel["x_log10_s"], [float(r["pixel_x"]) for r in rows]), rtol=1.e-12)
        np.testing.assert_allclose(obs, decode(panel["y_log10"], [float(r["pixel_y"]) for r in rows]), rtol=1.e-12)
        # Compare to the pixels of the plotted model, rather than to our smoothed fit.
        ref = 10.**np.interp(np.log10(x), np.log10(t), np.log10(y))
        residuals = np.log10(ref/obs)
        j = int(np.argmax(abs(residuals)))
        axes[axis] = dict(
            points=len(x), tau_s=x.tolist(), published_fit=ref.tolist(), observed=obs.tolist(),
            shape=slope_sensitivity(panel, axis, x, obs, rows),
            rms_decades=float(np.sqrt(np.mean(residuals**2))), peak_decades=float(abs(residuals[j])),
            worst_s=x[j], prediction_over_reading=ref[j]/obs[j],
        )
    return dict(
        sha256=panel["sha256"], unit=panel["unit"], gray_points=len(t), first_s=t[0], last_s=t[-1],
        alternating_peak_decades=float(max(abs(split))), alternating_rms_decades=float(np.sqrt(np.mean(split**2))),
        white=levels[0], constant=levels[1], walk=levels[2], guides=guide_levels, against_observations=axes,
    )


def build() -> dict:
    data = json.loads(FILES.read_bytes())
    return dict(
        scope="IILABS three-hour Xsens experiment. One gray fit per sensor. The yellow and purple lines lack axis IDs.",
        units="Printed rate units. White per root Hz, constant in rate units and walk per root second.",
        shape="Lower bounds on peak log10 error under the independent additive slope limit. "
              "Entries allow zero, one then two extra pixels along both axes. "
              "Column spans and the supplied bin spreads describe drawing geometry, not statistical uncertainty.",
        model="A descriptive reconstruction of the plotted fit with variance N²/t + C² + R²t/3. "
              "C is a fitted ordinate and has no identified stochastic dynamics. No extrapolation or profile change.",
        panels={k: analyze(k, v) for k, v in data["panels"].items()},
    )


if __name__ == "__main__":
    from research.records import destination, diagnostic_bytes, proposal
    REPORT = destination("lidar.xsens_guides_results")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path)
    args = parser.parse_args()
    if args.images:
        proposal(FILES.name).write_bytes(diagnostic_bytes(extract(args.images)))
    REPORT.write_bytes(diagnostic_bytes(build()))
    print(REPORT)
