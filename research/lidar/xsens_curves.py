"""Digitize the IILABS authors' model separately from the per-axis observations.

Only --images needs the source PNGs. Coordinates use the top-left origin
of the original images. Never assign an unlabeled fit line to an axis.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import csv
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self, TypedDict

import numpy as np
from pydantic import JsonValue, NonNegativeFloat, PositiveFloat, PositiveInt, model_validator

from research.records import Record, decode as decode_json
from research.intake import Digest, Text, Url

from imu_catalog.qualification import AxisTrace

HERE = Path(__file__).parent
FILES = HERE / "data/xsens_guides.json"
READINGS = HERE / "data/xsens_measured_figure_digitized.csv"
# left, top, right, bottom tick centers and top decade, checked against the tick labels.
FRAMES = {"gyroscope": (121, 15, 1050, 654, -1), "accelerometer": (125, 15, 1066, 646, -2)}
TRACES = {"X": (162, 18, 46), "Y": (118, 171, 46), "Z": (0, 114, 189)}
COLORS = {"fit": (81, 81, 81), "white": (124, 46, 143), "walk": (236, 176, 32)}


Grid = tuple[tuple[int, int], tuple[int, int]]
Color = tuple[int, int, int]


class _Guide(Record):
    rgb: Color
    visible_strokes: PositiveInt
    xy_pixels: tuple[tuple[float, ...], ...]
####


class _Stroke(Record):
    rgb: Color
    xy_span_pixels: tuple[tuple[int, int, int], ...]
####


class Panel(Record):
    """Logarithmic axes, separate model guides and the observed colored stroke envelopes."""

    sha256: Digest
    url: Url
    locator: Text
    width: PositiveInt
    height: PositiveInt
    x_log10_s: Grid
    y_log10: Grid
    unit: Literal["deg/s", "m/s²"]
    curves: dict[str, _Guide]
    strokes: dict[str, _Stroke]

    @model_validator(mode="after")
    def check_geometry(self) -> Self:
        channel = "gyroscope" if self.unit == "deg/s" else "accelerometer"
        left, top, right, bottom, power = FRAMES[channel]
        if (self.x_log10_s != ((left, -1), (right, 3)) or self.y_log10 != ((top, power), (bottom, power-3))
                or right >= self.width or bottom >= self.height):
            raise ValueError("Guide calibration differs from the printed frame")
        ####
        if self.curves.keys() != COLORS.keys() or self.strokes.keys() != TRACES.keys():
            raise ValueError("Missing or unknown guide or observed axis")
        ####
        for label, curve in self.curves.items():
            count = _visible(channel, label)
            if curve.rgb != COLORS[label] or curve.visible_strokes != count or not curve.xy_pixels:
                raise ValueError("Unidentified guide strokes")
            ####
            previous = left
            for point in curve.xy_pixels:
                if (len(point) != count + 1 or not previous < point[0] < right
                        or not all(top < v < bottom for v in point[1:])):
                    raise ValueError("Invalid guide coordinates")
                ####
                previous = point[0]
            ####
        ####
        for label, stroke in self.strokes.items():
            if stroke.rgb != TRACES[label] or not stroke.xy_span_pixels:
                raise ValueError("Unidentified axis stroke")
            ####
            previous = left
            for x, lo, hi in stroke.xy_span_pixels:
                if not previous < x < right or not top < lo <= hi < bottom:
                    raise ValueError("Invalid stroke span")
                ####
                previous = x
            ####
        ####
        return self
    ####
####


def _visible(channel: str, guide: str) -> int:
    """Only one gray fit and one common gyro white guide are distinguishable."""
    return 1 if guide == "fit" or (guide == "white" and channel == "gyroscope") else 3
####


class _Guides(Record):
    method: Text
    legend_mask_xyxy_exclusive: tuple[int, int, int, int]
    strokes: Text
    role: Text
    panels: dict[str, Panel]

    @model_validator(mode="after")
    def channels(self) -> Self:
        if (self.panels.keys() != FRAMES.keys() or self.panels["gyroscope"].unit != "deg/s"
                or self.panels["accelerometer"].unit != "m/s²"):
            raise ValueError("Expected both channels in their printed units")
        ####
        return self
    ####
####


def panels() -> dict[str, Panel]:
    """Read checked guides by channel name without loading the original images."""
    return _Guides.model_validate(decode_json(FILES.read_bytes())).panels
####


class _Observation(Record):
    device: Literal["Xsens MTi-630"]
    channel: Literal["gyroscope", "accelerometer"]
    axis: Literal["X", "Y", "Z"]
    tau_s: PositiveFloat
    adev: PositiveFloat
    unit: Literal["deg/s", "m/s²"]
    source_id: Text
    pixel_x: NonNegativeFloat
    pixel_y: NonNegativeFloat
    pixel_y_spread: NonNegativeFloat
    kind: Literal["digitized_author_plot"]
####


def observations() -> dict[str, dict[str, list[_Observation]]]:
    """Group source CSV readings by channel then axis. Retain their original order."""
    grouped: dict[str, dict[str, list[_Observation]]] = {ch: {a: [] for a in "XYZ"} for ch in FRAMES}
    with READINGS.open(encoding="utf-8-sig", newline="") as stream:
        for raw in csv.DictReader(stream):
            row = _Observation.model_validate(raw)
            series = grouped[row.channel][row.axis]
            if row.source_id != "iilabs_" + row.channel or (series and row.tau_s <= series[-1].tau_s):
                raise ValueError("Check source channel and increasing averaging times")
            ####
            series.append(row)
        ####
    ####
    if not all(series for triad in grouped.values() for series in triad.values()):
        raise ValueError("Missing Xsens observation series")
    ####
    return grouped
####


def extract(cache: Path) -> dict[str, JsonValue]:
    """Retain all unambiguous samples of each guide, preserving exact pixel centers."""
    from PIL import Image

    import json

    sources = json.loads((HERE / "data/register.json").read_bytes())["sources"]
    result = {}
    for name, bounds in FRAMES.items():
        ref = sources["iilabs_"+name]
        path = cache / (ref["sha256"]+".png")
        if sha256(path.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("Unexpected IILABS plot")
        ####
        with Image.open(path) as image:
            pixels = np.array(image.convert("RGB"), dtype=np.int16)
        ####
        left, top, right, bottom, power = bounds
        curves = {}
        for guide, color in COLORS.items():
            expected = _visible(name, guide)
            mask = np.asarray(np.max(abs(pixels - color), axis=2) <= 5, dtype=bool)
            mask[35:228, 690:1048] = False
            mask[:top+2] = False
            points = []
            for x in range(left+1, right):
                ys = np.flatnonzero(mask[:bottom-1, x])
                runs = np.split(ys, np.where(np.diff(ys) > 1)[0]+1)
                ys = [float(np.mean(v)) for v in runs if len(v) >= 2]
                if len(ys) == expected:
                    points.append([x, *ys])
                ####
            ####
            curves[guide] = dict(rgb=color, visible_strokes=expected, xy_pixels=points)
        ####
        strokes = {}
        for label, color in TRACES.items():
            mask = np.asarray(np.max(abs(pixels - color), axis=2) <= 5, dtype=bool)
            mask[35:228, 690:1048] = False
            columns = []
            for x in range(left+1, right):
                ys = np.flatnonzero(mask[:, x])
                if len(ys) and top < ys[0] and ys[-1] < bottom:
                    columns.append([x, int(ys[0]), int(ys[-1])])
                ####
            ####
            strokes[label] = dict(rgb=color, xy_span_pixels=columns)
        ####
        result[name] = dict(
            sha256=ref["sha256"], url=ref["url"], locator=ref["locator"], width=pixels.shape[1], height=pixels.shape[0],
            x_log10_s=[[left, -1], [right, 3]], y_log10=[[top, power], [bottom, power-3]],
            unit="deg/s" if name == "gyroscope" else "m/s²", curves=curves, strokes=strokes,
        )
    ####
    return _Guides.model_validate(dict(
        method="Original PNG pixels, upper left. Rows contain x then sorted stroke centers from top to bottom. "
               "Five levels RGB tolerance per channel, at least two contiguous pixels, no legend or clipped groups. "
               "Keep full groups only. Gyro white lines overlap and cannot be separated by axis.",
        legend_mask_xyxy_exclusive=[690, 35, 1048, 228],
        strokes="Check colored strokes separately. Each nonempty column has x, first y and last y with the same "
                "RGB tolerance and mask. The entire vertical span is allowed in the shape check.",
        role="Check only. The original observations remain in xsens_measured_figure_digitized.csv.",
        panels=result,
    )).model_dump(mode="json")
####


def decode(grid: Grid, x: np.ndarray | list[float]) -> np.ndarray:
    """Decode log-scale coordinates in the printed units."""
    (left, lo), (right, hi) = grid
    return 10. ** (lo + (hi-lo)*(np.asarray(x)-left)/(right-left))
####


def guide(panel: Panel, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Return averaging seconds and printed values by visible height, highest first."""
    points = np.array(panel.curves[name].xy_pixels)
    x = decode(panel.x_log10_s, points[:, 0])
    y = decode(panel.y_log10, points[:, 1:])
    if not np.all(np.diff(x) > 0) or np.any(np.diff(y, axis=1) >= 0):
        raise ValueError("Check guide extraction and ordering")
    ####
    return x, y
####


def fit_guide(t: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Positive variance basis of white, constant level and bias walk on the plotted domain."""
    kernels = np.column_stack([1/t, np.ones_like(t), t/3])
    squared, _, rank, _ = np.linalg.lstsq(kernels/y[:, None]**2, np.ones_like(t), rcond=None)
    if rank != 3 or not np.all(squared > 0):
        raise ValueError("Reassess positive basis for the authors' line")
    ####
    return np.sqrt(squared)
####


def predict(t: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """Reconstruct only the diagnostic overlay within the plotted range."""
    n, floor, walk = levels
    return np.sqrt(n*n/t + floor*floor + walk*walk*t/3.)
####


def pixel_margin(panel: Panel, slope: float) -> float:
    """Worst log10 ordinate change per pixel along both axes for the specified absolute slope."""
    (x0, a), (x1, b) = panel.x_log10_s
    (y0, c), (y1, d) = panel.y_log10
    return abs((d-c)/(y1-y0)) + slope*abs((b-a)/(x1-x0))
####


class _Limit(TypedDict):
    points: int
    limiting_pair_s: tuple[float, float] | None
    bound_decades: list[float]
####


class _Shape(TypedDict):
    allowance_per_pixel_decades: float
    median_original_spread_px: float
    max_original_spread_px: float
    original: _Limit
    column_spans: _Limit
####


def slope_sensitivity(panel: Panel, axis: str, x: np.ndarray, obs: np.ndarray, rows: list[_Observation]) -> _Shape:
    """Check coordinate sensitivity using both the supplied bins and original colored strokes."""
    scale = np.pi/180 if panel.unit == "deg/s" else 1.
    binned = AxisTrace(tuple(x), tuple(obs*scale), ())
    xy = np.asarray(panel.strokes[axis].xy_span_pixels)
    tau = decode(panel.x_log10_s, xy[:, 0])
    lo = scale*decode(panel.y_log10, xy[:, 2])
    hi = scale*decode(panel.y_log10, xy[:, 1])
    centers = scale*decode(panel.y_log10, xy[:, 1:].mean(axis=1))
    direct = AxisTrace(tuple(tau), tuple(centers), (), source_interval_si=tuple(zip(lo, hi, strict=True)))
    dx = pixel_margin(panel, .5)
    result = {}
    for name, trace in (("original", binned), ("column_spans", direct)):
        limits = trace.additive_limits()
        result[name] = _Limit(
            points=len(trace.tau_s), limiting_pair_s=limits.shape_pair_s,
            bound_decades=[replace(trace, reading_allowance_decades=n*dx).additive_limits().shape_error_decades
                           for n in range(3)],
        )
    ####
    spreads = [r.pixel_y_spread for r in rows]
    return _Shape(
        allowance_per_pixel_decades=dx, median_original_spread_px=float(np.median(spreads)),
        max_original_spread_px=max(spreads), original=result["original"], column_spans=result["column_spans"],
    )
####


class _AxisReport(TypedDict):
    points: int
    tau_s: list[float]
    published_fit: list[float]
    observed: list[float]
    shape: _Shape
    rms_decades: float
    peak_decades: float
    worst_s: float
    prediction_over_reading: float
####


class _GuideLevels(TypedDict):
    count: int
    coefficients: list[float]
    mean: float
    log10_p95: list[float]
####


class _PanelReport(TypedDict):
    sha256: str
    unit: str
    gray_points: int
    first_s: float
    last_s: float
    alternating_peak_decades: float
    alternating_rms_decades: float
    white: float
    constant: float
    walk: float
    guides: dict[str, _GuideLevels]
    against_observations: dict[str, _AxisReport]
####


def analyze(panel: Panel, readings: dict[str, list[_Observation]]) -> _PanelReport:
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
        guide_levels[name] = _GuideLevels(
            count=len(tau), coefficients=middle.tolist(), mean=float(np.mean(middle)),
            log10_p95=np.quantile(abs(np.log10(coefficients/middle)), .95, axis=0).tolist(),
        )
    ####
    axes = {}
    for axis, rows in readings.items():
        x = np.asarray([r.tau_s for r in rows])
        obs = np.asarray([r.adev for r in rows])
        if any(r.unit != panel.unit for r in rows) or x.min() < t[0] or x.max() > t[-1]:
            raise ValueError("No extrapolation or unit reassignment")
        ####
        # Confirm the exact imported pixel-to-value mappings before scoring.
        np.testing.assert_allclose(x, decode(panel.x_log10_s, [r.pixel_x for r in rows]), rtol=1.e-12)
        np.testing.assert_allclose(obs, decode(panel.y_log10, [r.pixel_y for r in rows]), rtol=1.e-12)
        # Compare to the pixels of the plotted model, rather than to our smoothed fit.
        ref = 10.**np.interp(np.log10(x), np.log10(t), np.log10(y))
        residuals = np.log10(ref/obs)
        j = int(np.argmax(abs(residuals)))
        axes[axis] = _AxisReport(
            points=len(x), tau_s=x.tolist(), published_fit=ref.tolist(), observed=obs.tolist(),
            shape=slope_sensitivity(panel, axis, x, obs, rows),
            rms_decades=float(np.sqrt(np.mean(residuals**2))), peak_decades=float(abs(residuals[j])),
            worst_s=x[j], prediction_over_reading=ref[j]/obs[j],
        )
    ####
    return _PanelReport(
        sha256=panel.sha256, unit=panel.unit, gray_points=len(t), first_s=t[0], last_s=t[-1],
        alternating_peak_decades=float(max(abs(split))), alternating_rms_decades=float(np.sqrt(np.mean(split**2))),
        white=levels[0], constant=levels[1], walk=levels[2], guides=guide_levels, against_observations=axes,
    )
####


class _Report(TypedDict):
    scope: str
    units: str
    shape: str
    model: str
    panels: dict[str, _PanelReport]
####


def build() -> _Report:
    """Compare the published fit and measured ordinates, preserving their separate identities."""
    readings = observations()
    return _Report(
        scope="IILABS three-hour Xsens experiment. One gray fit per sensor. The yellow and purple lines lack axis IDs.",
        units="Printed rate units. White per root Hz, constant in rate units and walk per root second.",
        shape="Lower bounds on peak log10 error under the independent additive slope limit. "
              "Entries allow zero, one then two extra pixels along both axes. "
              "Column spans and the supplied bin spreads describe drawing geometry, not statistical uncertainty.",
        model="A descriptive reconstruction of the plotted fit with variance N²/t + C² + R²t/3. "
              "C is a fitted ordinate and has no identified stochastic dynamics. No extrapolation or profile change.",
        panels={k: analyze(v, readings[k]) for k, v in panels().items()},
    )
####


if __name__ == "__main__":
    from research.records import destination, diagnostic_bytes, proposal
    REPORT = destination("lidar.xsens_guides_results")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path)
    args = parser.parse_args()
    if args.images:
        proposal(FILES.name).write_bytes(diagnostic_bytes(extract(args.images)))
    ####
    REPORT.write_bytes(diagnostic_bytes(build()))
    print(REPORT)
####
