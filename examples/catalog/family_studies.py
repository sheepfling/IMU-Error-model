"""Unassigned Honeywell studies for the offline catalog and evidence register.

These are deliberately outside the per-profile qualification API. The readings
are in the plots' printed units and retain the source figure for each axis.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
import json
from math import degrees, sqrt
from pathlib import Path
from statistics import median
from typing import Final, Literal, Self, TypedDict

import numpy as np
from pydantic import ConfigDict, JsonValue, PositiveInt, StrictInt, TypeAdapter, model_validator

from research import captures
from research.records import Record, decode
from research.intake import Digest, Text, Url
from research.allan.capture.ffi_records import FFI, Figure, Reading
from examples.catalog.cases import components
from imu_error_model import AxisConfig, ImuConfig
from imu_error_model.config import ProfileDocument

HERE = Path(__file__).resolve().parents[2] / "research/allan"
DATA = HERE / "data/related.json"
HOU = "7533bbdaf11f913ad099166ea99e7879d0acfab7fd72ac88cbb3916b4e676dd0"
YI = "12488d3a8e1b086a3872bc1d06fabad7bbbd84c2843c16cf989bc28c46af287c"
LUONG_SHA = "f3b9053bc8a10e108d87e17d571392e8d9d6042e7071165fe42c301b4e9826ec"
LUONG_TRACE = HERE.parent / "evidence/data/hg4930_figure.json"
LUONG = "https://ir-api.ua.edu/api/core/bitstreams/c4f3c18f-6263-4b0d-a102-6ecc0599aabf/content"
FFI_COLUMNS: Final = list(Reading._fields)


class StudyTrace(Record):
    """A digitized HG1700 trace in source pixels, before conversion to physical units."""

    study: Literal["Hou", "Yi"]
    sha256: Digest
    page: PositiveInt
    figure: Text
    axis: Literal["X", "Y", "Z"]
    sensor: Literal["gyro", "accel"]
    unit: Text
    xrefs: tuple[int, ...]
    crop_pt: tuple[tuple[float, float, float, float], ...]
    frame_px: tuple[int, int, int, int]
    log10_bounds: tuple[float, float, float, float]
    rgb: tuple[int, int, int]
    excluded_legend_px: tuple[int, int, int, int]
    points_px: tuple[tuple[float, float], ...]

    @model_validator(mode="after")
    def grid(self) -> Self:
        left, top, right, bottom = self.frame_px
        x0, x1, y0, y1 = self.log10_bounds
        if left >= right or top >= bottom or x0 >= x1 or y0 == y1 or not self.points_px:
            raise ValueError("Invalid frame or calibration ticks")
        ####
        if any(not (left <= x <= right and top <= y <= bottom) for x, y in self.points_px):
            raise ValueError("Reading outside the plot frame")
        ####
        return self
    ####

    def allowance(self) -> float:
        """Return a one-pixel ordinate and half-slope time allowance in decades."""
        left, top, right, bottom = self.frame_px
        x0, x1, y0, y1 = self.log10_bounds
        return abs(y1 - y0) / (bottom - top) + 0.5 * abs(x1 - x0) / (right - left)
    ####
####


def study_traces() -> tuple[StudyTrace, ...]:
    """Read the unassigned grade traces with their figure and frame metadata."""
    return TypeAdapter(tuple[StudyTrace, ...]).validate_python(captures.read(DATA))
####


def decoded(row: object) -> Iterator[list[float]]:
    """Yield time and deviation in printed units, with pixels measured from the upper left."""
    trace = StudyTrace.model_validate(row)
    left, top, right, bottom = trace.frame_px
    x0, x1, y0, y1 = trace.log10_bounds
    for x, y in trace.points_px:
        yield [
            10 ** (x0 + (x - left) * (x1 - x0) / (right - left)),
            10 ** (y0 + (y - top) * (y1 - y0) / (bottom - top)),
        ]
    ####
####


def hg1700():
    urls = {
        "Hou": "https://www.ucalgary.ca/engo_webdocs/NES/04.20201.HaiyingHou.pdf",
        "Yi": "https://earthsciences.osu.edu/sites/earthsciences.osu.edu/files/report-484.pdf",
    }
    data = study_traces()
    for edition, digest, hours, conditions in [
        (
            "Hou",
            HOU,
            2,
            "Two hours at room temperature, 100 Hz increments. Hou reports strong short-time quantization and a rising accelerometer tail.",
        ),
        (
            "Yi",
            YI,
            8,
            "About eight hours at 100 Hz with a quadratic temperature trend removed. The plots use σ and rate units under a variance heading. We read these as deviations. Long averages have few independent windows.",
        ),
    ]:
        figures = []
        for sensor in ("gyro", "accel"):
            rows = [r for r in data if r.study == edition and r.sensor == sensor]
            series = {r.axis: list(decoded(r)) for r in rows}
            if set(series) != set("XYZ") or len(rows) != 3 or any(r.sha256 != digest for r in rows):
                raise ValueError("Check unassigned Honeywell plots")
            ####
            numbers = list(dict.fromkeys(r.figure for r in rows))
            label = numbers[0] if len(numbers) == 1 else numbers[0] + "–" + numbers[-1]
            figures.append(
                dict(
                    edition=edition + " (2004)" if edition == "Hou" else edition + " (2007)",
                    sha256=digest,
                    url=urls[edition] + f"#page={rows[0].page}",
                    pdf_page=rows[0].page,
                    figure=label,
                    channel="Gyroscope" if sensor == "gyro" else "Accelerometer",
                    x_unit="s",
                    unit=rows[0].unit,
                    series=series,
                    discrete=True,
                    axes={r.axis: {"figure": r.figure, "pdf_page": r.page} for r in rows},
                )
            )
        ####
        yield dict(
            label=figures[0]["edition"],
            family="hg1700",
            tested_suffix=None,
            description=conditions,
            record_hours=hours,
            approximate=edition == "Yi",
            figures=figures,
        )
    ####
####


def ffi_readings(panel: object) -> tuple[Reading, ...]:
    """Select normalized points from a single archived FFI panel, preserving source indices."""
    return Figure.model_validate(panel).selected()
####


class _Score(TypedDict):
    model_axes: str
    observed_axis: str
    window: str
    selected_indices: list[int]
    predicted_si: list[float]
    median_observed_over_model: float
    log10_rms: float
####


def ffi_comparison(readings: Sequence[Reading], axis: AxisConfig) -> list[_Score]:
    """Screen unmodified predictions against each observed axis, without assuming frame alignment.

    Indices reference the selected quarter-decade readings of this FFI channel.
    Ratios above one mean the observed deviation exceeds the prediction. The
    100 s split is the center of the sensitivity model's assumed flicker bank.
    """
    times = np.array([row.tau_s for row in readings])
    curves = np.sqrt(sum(components(axis, times).values()))
    groups: dict[tuple[float, ...], str] = {}
    for label, curve in zip("XYZ", curves, strict=True):
        key = tuple(curve)
        groups[key] = groups.get(key, "") + label
    ####
    comparisons: list[_Score] = []
    for prediction, labels in groups.items():
        for observed in "XYZ":
            for window in ("below_100s", "from_100s"):
                ids = [i for i, row in enumerate(readings)
                       if row.axis == observed and (row.tau_s < 100) == (window == "below_100s")]
                if not ids:
                    raise ValueError("No FFI readings for this axis and interval")
                ####
                ratios = np.array([readings[i].deviation_si / prediction[i] for i in ids])
                comparisons.append(_Score(
                    model_axes=labels, observed_axis=observed, window=window, selected_indices=ids,
                    predicted_si=[float(prediction[i]) for i in ids],
                    median_observed_over_model=float(np.median(ratios)),
                    log10_rms=float(np.sqrt(np.mean(np.log10(ratios) ** 2))),
                ))
            ####
        ####
    ####
    return comparisons
####


class _Comparison(TypedDict):
    profile: list[_Score]
    family_proxy: list[_Score]
####


def ffi_screen(
    selected: Mapping[str, Sequence[Reading]], base: ImuConfig | ProfileDocument, proxy: ProfileDocument,
) -> dict[str, _Comparison]:
    """Map the two channel names to profile and family proxy scores on the same unassigned readings."""
    if set(selected) != {"gyroscope", "accelerometer"}:
        raise ValueError("Expected both FFI channels")
    ####
    return {
        name: _Comparison(
            profile=ffi_comparison(points, base.gyroscope if name == "gyroscope" else base.accelerometer),
            family_proxy=ffi_comparison(points, proxy.gyroscope if name == "gyroscope" else proxy.accelerometer),
        )
        for name, points in selected.items()
    }
####


class _MinutePanel(Record):
    model_config = ConfigDict(extra="ignore")
    figure: Text
    axis: Literal["X", "Y", "Z"]
    url: Url
    unit: Text
    top: float
    bottom: float
    columns: tuple[tuple[int, ...], ...]
####


class _MinutePlots(Record):
    source_average_s: Literal[60]
    frame_minutes: PositiveInt
    x_divisions: PositiveInt
    y_divisions: PositiveInt
    method: Text
    panels: tuple[_MinutePanel, ...]
####


class _StaticStudy(Record):
    model_config = ConfigDict(extra="ignore")
    sha256: Digest
    tested_suffix: None
    minute_plots: _MinutePlots
####


class _Window(TypedDict):
    figure: str
    axis: str
    unit: str
    url: str
    early: list[float]
    late: list[float]
    change: list[float]
####


class _Windows(TypedDict):
    plotted_end_minutes: float
    minutes_per_column: float
    early_hours: list[int]
    late_hours: list[int]
    rows: list[_Window]
####


def static_windows(record: object) -> _Windows:
    """Read ranges from plotted HG1930 minute averages at equal offsets from power-on.

    Each row retains the printed unit and the extrema in both elapsed-hour windows.
    Change spans cover any later minus earlier pair, allowing half a drawing cell
    in each direction. These are plotting ranges, not uncertainty estimates.
    """
    study = _StaticStudy.model_validate(record)
    if study.sha256 != FFI:
        raise ValueError("Check unassigned FFI test")
    ####
    data = study.minute_plots
    step = data.frame_minutes / data.x_divisions
    rows = []
    for panel in data.panels:
        columns = panel.columns
        if len(columns) != 428 or any(not col for col in columns):
            raise ValueError("Incomplete HG1930 trace")
        ####
        scale = (panel.top - panel.bottom) / data.y_divisions
        windows = []
        for start in (60, 1500):
            # Include columns whose horizontal cells intersect the hour.
            values = [
                y for x, column in enumerate(columns)
                if (x + 0.5) * step >= start and (x - 0.5) * step <= start + 60
                for y in column
            ]
            windows.append([
                panel.top - (max(values) + 0.5) * scale,
                panel.top - (min(values) - 0.5) * scale,
            ])
        ####
        early, late = windows
        rows.append(_Window(
            figure=panel.figure, axis=panel.axis, unit=panel.unit, url=panel.url,
            early=early, late=late, change=[late[0] - early[1], late[1] - early[0]],
        ))
    ####
    return _Windows(
        plotted_end_minutes=(len(data.panels[0].columns) - 1) * step,
        minutes_per_column=step, early_hours=[1, 2], late_hours=[25, 26], rows=rows,
    )
####


def family_data(traces: list[dict] | None = None) -> list[dict]:
    data: list[dict] = list(hg1700())
    records = traces if traces is not None else json.loads((HERE.parent / "evidence" / "data/traces.json").read_bytes())
    figures = [r for r in records if r["sha256"] == FFI and r["device"] == "hg1930"]
    if {r["figure"] for r in figures} != {"3.143", "3.156"}:
        raise ValueError("Missing HG1930 study")
    ####
    runs = json.loads((HERE.parent / "evidence/data/hg1930_runs.json").read_bytes())
    printed = runs["printed_estimates"]["gyroscope"]["arw_deg_per_sqrt_h"][2]
    gyro = next(v for v in figures if v["channel"] == "Gyroscope")
    t, a = gyro["series"]["Z"][0]
    if gyro["x_unit"] != "h" or gyro["unit"] != "°/h":
        raise ValueError("Recheck HG1930 axes")
    ####
    data.append(
        dict(
            label="FFI 2014/01970",
            family="hg1930",
            tested_suffix=None,
            record_hours=None,
            static_windows=static_windows(runs),
            description=(
                "One-second pre-summing. The report cites AA90 documentation without identifying the tested grade. "
                f"The first Z gyro point implies {a * sqrt(t):.3f} °/√h if attributed solely to white noise. "
                f"The text reports {printed:.2f} °/√h. The discrepancy is unresolved."
            ),
            figures=figures,
        )
    )
    return data
####


@dataclass(frozen=True, slots=True, kw_only=True)
class StudyCoefficients:
    """White and bias-walk coefficients in SI for one channel of an unidentified HG4930 grade."""

    channel: Literal["gyro", "accel"]
    white: float
    walk: float
####


LUONG_STUDY: Final = "Luong (2025), §6.3.1 and Table 6.3"
LUONG_TABLE: Final = LUONG + "#page=188"
LUONG_INPUTS: Final = (
    StudyCoefficients(channel="gyro", white=1.009e-5, walk=1.0139e-7),
    StudyCoefficients(channel="accel", white=5.4296e-4, walk=1.5946e-5),
)


def related_coefficients() -> Iterator[dict[str, str | float | None]]:
    """Export each source pair with the reported units and derived equal-contribution time."""
    for row in LUONG_INPUTS:
        key, n, k = row.channel, row.white, row.walk
        yield dict(
            family="hg4930",
            tested_suffix=None,
            axis=None,
            channel=key,
            study=LUONG_STUDY,
            source=LUONG_TABLE,
            source_sha256=LUONG_SHA,
            source_access="Archived PDF · Figure 6.16(a) omits the averaging time unit",
            record_hours_approx=30,
            stream_hz=600,
            n_si=n,
            k_si=k,
            n_unit="rad/s/√Hz" if key == "gyro" else "m/s²/√Hz",
            k_unit="rad/s/√s" if key == "gyro" else "m/s²/√s",
            equivalent_walk=60 * (degrees(n) if key == "gyro" else n),
            equivalent_unit="°/√h" if key == "gyro" else "m/s/√h",
            equal_contributions_s=sqrt(3) * n / k,
            use="Uninflated study coefficients. No measured crossover or catalog grade inferred.",
        )
    ####
####


IPNT = HERE.parent / "evidence" / "data/yu_2023.json"
IPNT_SHA = "8821cbb1b0db4b9954830d0ca8644aa1a74b15bc0b49831edceb53a744d65384"


class _Markers(Record):
    marker: Literal["black", "red", "green", "blue"] | None
    xy_px: tuple[tuple[StrictInt, StrictInt], ...]
    excluded_px: tuple[tuple[StrictInt, StrictInt], ...]
####


class _CalibrationPanel(Record):
    part: Text
    figure: PositiveInt
    quantity: Text
    temperature: Text
    unit: Text | None
    temperature_unit: Text | None
    page: PositiveInt
    printed_page: PositiveInt
    xref: PositiveInt
    crop_pt: tuple[float, float, float, float]
    width: PositiveInt
    height: PositiveInt
    jpeg_sha256: Digest
    x_ticks: tuple[tuple[int, int | float], tuple[int, int | float]]
    y_ticks: tuple[tuple[int, int | float], tuple[int, int | float]]
    legend_px: tuple[int, int, int, int]
    series: dict[str, _Markers]

    @model_validator(mode="after")
    def check_markers(self) -> Self:
        known = self.figure >= 5
        if (known != bool(self.unit) or self.part != ("HG5700AA01" if known else "HG1700AG90")
                or self.xref != 57 + self.figure):
            raise ValueError("Do not transfer plots or units across products")
        ####
        if any(a == b or lo == hi for (a, lo), (b, hi) in (self.x_ticks, self.y_ticks)):
            raise ValueError("Calibration requires two distinct ticks per axis")
        ####
        x0, y0, x1, y1 = self.legend_px
        for series in self.series.values():
            if set(series.xy_px).intersection(series.excluded_px):
                raise ValueError("A point cannot be both retained and excluded")
            ####
            for x, y in series.xy_px:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    raise ValueError("A legend entry cannot establish a plotted point")
                ####
                if not (0 <= x < self.width and 0 <= y < self.height):
                    raise ValueError("Calibration marker outside image")
                ####
            ####
        ####
        return self
    ####
####


class Calibration(Record):
    """Original Yu et al. source and separate marker sets, including historical hardware."""

    schema_version: Literal[1]
    title: Text
    edition: Text
    authors: tuple[Text, ...]
    publication: Url
    attachment: Text
    url: Url
    sha256: Digest
    bytes: PositiveInt
    identification_page: PositiveInt
    test_context_page: PositiveInt
    temperature_test_c: tuple[int, int]
    scope: Text
    axes: Text
    coordinates: Text
    selection: Text
    panels: tuple[_CalibrationPanel, ...]

    @model_validator(mode="after")
    def check_source(self) -> Self:
        if self.sha256 != IPNT_SHA or [p.figure for p in self.panels] != list(range(3, 11)):
            raise ValueError("Recheck IPNT source and figures")
        ####
        return self
    ####
####


def calibration_record() -> Calibration:
    """Retain unknown units and rejected markers independently from the converted observations."""
    return Calibration.model_validate(decode(IPNT.read_bytes()))
####


def _linear_tick(ticks: Sequence[Sequence[float]], value: float) -> float:
    """Map a pixel center to the printed linear scale using two labeled ticks."""
    (left, lo), (right, hi) = ticks
    return lo+(hi-lo)*(value-left)/(right-left)
####


def hg4930_figure() -> dict:
    """Compare plotted growth to the N+K expectation without choosing a time unit.

    For t2 > t1, variance divided by time is N²/t² + K²/3, a nonincreasing
    function. Thus the deviation ratio cannot exceed sqrt(t2/t1). This is a
    constraint on the expectation, never an upper bound on a sample estimate.
    """
    raw = json.loads(LUONG_TRACE.read_bytes())
    if (raw["sha256"] != LUONG_SHA or raw["url"] != LUONG + "#page=187"
            or raw["tested_suffix"] is not None or raw["x_unit"] is not None):
        raise ValueError("Review HG4930 figure eligibility before assigning time or grade")
    ####
    x_ticks = raw["x_log_ticks"]
    left, right = 796, 970  # nearest retained columns to printed 10^6.5 and 10^8
    shift = 2
    x = {c: 10 ** _linear_tick(x_ticks, c) for c in raw["columns"]}
    limit = sqrt(x[right]/x[left])
    shifted = 10 ** ((_linear_tick(x_ticks, right+shift)-_linear_tick(x_ticks, left-shift))/2)
    figures = []
    for panel in raw["panels"]:
        series, growth = {}, {}
        for label, trace in panel["axes"].items():
            runs = trace["runs"]
            if sorted([r[0] for r in runs]+trace["missing"]) != raw["columns"]:
                raise ValueError("Missing or duplicate HG4930 column")
            ####
            y = {}
            for column, top, bottom in runs:
                if not panel["rows"][0] <= top <= bottom <= panel["rows"][1]:
                    raise ValueError("Reading outside HG4930 panel")
                ####
                y[column] = 10 ** _linear_tick(panel["y_log_ticks"], (top+bottom)/2)
            ####
            series[label] = [[x[c], value] for c, value in y.items()]
            ratio = y[right]/y[left]
            ticks = panel["y_log_ticks"]
            minimum = ratio * 10 ** (_linear_tick(ticks, 2*shift)-_linear_tick(ticks, 0))
            growth[label] = dict(ratio=ratio, shifted_min=minimum, exceeds_after_shift=minimum > shifted)
        ####
        figures.append(dict(channel=panel["channel"], series=series, growth=growth, unit=panel["unit"],
                            discrete=True, x_label="Printed τ (unit unknown)", x_unit=None,
                            **{k: raw[k] for k in ("url", "sha256", "edition", "pdf_page", "figure")}))
    ####
    return dict(
        readings=raw, figures=figures, columns=[left, right], printed_interval=[x[left], x[right]],
        expected_ratio_limit=limit, shift_px=shift, shifted_limit=shifted,
        scope="Assuming printed τ is proportional to time, compare the rise with the steepest expected "
              "white noise plus bias walk curve. Moving both coordinates of both points tests digitization "
              "sensitivity only. The calibration also supplied K. No independent grade or duration validation.",
    )
####


class _Band(TypedDict):
    indices: list[int]
    minimum: float
    median: float
    maximum: float
####


class _Difference(TypedDict):
    cold: _Band
    warm: _Band
    difference: float
####


class _BiasBands(TypedDict):
    axes: dict[str, _Difference]
    cold_below_c: int
    warm_above_c: int
    margin_c: float
    difference_shift: float
    scope: str
####


def _bias_bands(series: Mapping[str, list[list[float]]], margin: float, shift: float) -> _BiasBands:
    """Map marker labels to cold and warm summaries. Indices refer to the displayed point lists."""
    def band(points: list[list[float]], indices: list[int]) -> _Band:
        values = [points[i][1] for i in indices]
        return _Band(indices=indices, minimum=min(values), median=median(values), maximum=max(values))
    ####

    axes = {}
    for label, points in series.items():
        cold = band(points, [i for i, (t, _) in enumerate(points) if t < -margin])
        warm = band(points, [i for i, (t, _) in enumerate(points) if t > 40+margin])
        axes[label] = _Difference(cold=cold, warm=warm, difference=warm["median"]-cold["median"])
    ####
    return _BiasBands(axes=axes, cold_below_c=0, warm_above_c=40, margin_c=margin, difference_shift=2*shift,
                scope="Warm minus cold medians of selected residual markers. Exclude points within two pixels "
                      "of a threshold. No time ordering, calibration law or drift correlation inferred.")
####


def calibration_readings() -> Iterator[dict[str, JsonValue]]:
    """Yield one row per inspected marker. Leave rejected estimates and unspecified units empty."""
    source = calibration_record()
    for p in source.panels:
        for label, series in p.series.items():
            for accepted, points in ((True, series.xy_px), (False, series.excluded_px)):
                for x, y in points:
                    yield dict(
                        part=p.part, figure=p.figure, series=label,
                        status="excluded" if not accepted else ("retained" if p.unit else "units unspecified"),
                        x_label=p.temperature, y_label=p.quantity, x_px=x, y_px=y,
                        printed_x=_linear_tick(p.x_ticks, x) if accepted else None,
                        x_unit=p.temperature_unit,
                        printed_y=_linear_tick(p.y_ticks, y) if accepted else None,
                        y_unit=p.unit, crop_pt=list(p.crop_pt), jpeg_sha256=p.jpeg_sha256,
                        pdf_page=p.page, url=source.publication, sha256=source.sha256,
                    )
                ####
            ####
        ####
    ####
####


def grade_calibration() -> dict:
    """Return device ID to calibration study with independent, unconnected series per panel."""
    source = calibration_record()
    panels = []
    for p in source.panels:
        if p.part != "HG5700AA01":
            continue
        ####
        series = {key: [[_linear_tick(p.x_ticks, x), _linear_tick(p.y_ticks, y)] for x, y in row.xy_px]
                  for key, row in p.series.items() if row.xy_px}
        delta_x, delta_y = [abs(_linear_tick(ticks, 2)-_linear_tick(ticks, 0)) for ticks in (p.x_ticks, p.y_ticks)]
        panels.append(dict(
            quantity=p.quantity, temperature="Sensor temperature", x_unit="°C", unit=p.unit, discrete=True,
            x_code=p.temperature, series=series, figure=p.figure, pdf_page=p.page,
            edition=source.edition, url=source.publication, sha256=IPNT_SHA,
            x_shift=delta_x, y_shift=delta_y,
            bias_bands=_bias_bands(series, delta_x, delta_y) if p.figure in (5, 8) else None,
        ))
    ####
    # Keep the grade-specific coordinates together with the decoded points.
    raw = source.model_dump(mode="json", exclude={"panels"})
    raw["panels"] = [p.model_dump(mode="json") for p in source.panels if p.part == "HG5700AA01"]
    return {"hg5700aa01": dict(panels=panels, readings=raw, source=source.publication, title=source.title,
                                sha256=IPNT_SHA, use=source.scope)}
####
