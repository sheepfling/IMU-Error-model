"""Validate reviewed Allan fits once, before selecting a model or comparing residuals.

Keep the original diagnostics for export. Source diagrams with one unnamed trace
must remain distinct from panels with three separately digitized axes.
"""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from typing import Final, Literal, Self, TypeAlias

from pydantic import (
    AliasChoices, ConfigDict, Field, JsonValue, NonNegativeFloat, PositiveFloat, PositiveInt, TypeAdapter, model_validator,
)

from imu_error_model.config import AxisConfig, ProfileDocument
from imu_catalog.qualification import load_ledger
from imu_catalog.qualification.comparison import LOG_TOLERANCE, LocalComparison
from research.records import ROOT, Record, decode

__all__ = [
    "IndependentStudy", "PulseAxis", "Score", "SparseReview",
    "AxisFit", "FitLibrary", "FitStudy", "Panel", "PathAxis", "Span", "WindowAxis", "library", "review_file",
]

# Keep integer endpoints as transcribed so the archived CSV retains its original precision.
Span: TypeAlias = tuple[PositiveInt | PositiveFloat, PositiveInt | PositiveFloat]
_Process: TypeAlias = Literal["F", "G", "R"]
_Amplitudes: TypeAlias = dict[_Process, NonNegativeFloat]
_File: TypeAlias = Literal["adis_paths_fit.json", "long_window.json", "sparse_figures.json"]


class _Reviewed(Record):
    """Reject malformed archives before they reach model selection or numerical code."""

    model_config = ConfigDict(validate_default=True)
####


class _Coefficients(_Reviewed):
    """A frozen coefficient estimate. F and G are SI rates, R is SI rate per square root second."""

    code: str = Field(pattern="^[FGR]{1,3}$")
    amplitudes_si: _Amplitudes = Field(description="Estimated coefficients keyed by active process.")
    @model_validator(mode="after")
    def check_terms(self) -> Self:
        if sorted(self.code) != sorted(self.amplitudes_si):
            raise ValueError("Each fitted process needs exactly one declared coefficient")
        ####
        return self
    ####
####


class _Training(_Coefficients):
    """Fourth-power training error and sample times, if recorded by this review."""

    train_l4: NonNegativeFloat
    train_s: tuple[PositiveFloat, ...] = ()
####


class _PeakTraining(_Coefficients):
    """Peak criterion and resolution of an observed change in the training portion."""

    train_s: tuple[PositiveFloat, ...]
    train_peak: NonNegativeFloat
    train_change: float
    modeled_change: float
    rise_resolved: bool
    training: Literal["alternate vertices", "quarter decades"]
####


class Score(_Reviewed):
    """Dimensionless source residuals. RMS and peak errors are in log10 decades."""

    max_error: NonNegativeFloat
    worst_s: PositiveFloat
    rms: NonNegativeFloat
    late_rms: NonNegativeFloat
    endpoint_ratio: PositiveFloat
    failures: tuple[str, ...]
    sensitive: bool
####


class _Trace(_Reviewed):
    """Common observations. Preserve the sparse study's original white coefficient alias."""

    white_si: PositiveFloat = Field(
        validation_alias=AliasChoices("white_si", "fixed_white_si"),
        description="White coefficient in rad/s or m/s² per square root Hz for both fits.",
    )
    allowance: NonNegativeFloat = Field(description="Digitization allowance in log10 decades.")
    withheld_rms: NonNegativeFloat = Field(description="Early fit error on held-out readings in decades.")
####


class _PathScore(_Trace):
    """An ADIS or board fit scored against the original model on identical late bins."""

    nominal_late_rms: NonNegativeFloat
    max_error: NonNegativeFloat
    worst_s: PositiveFloat
    late_rms: NonNegativeFloat
    failures: tuple[str, ...]
    sensitive: bool

    @property
    def resolution_sensitive(self) -> bool:
        """Return whether shifting a reading within its allowance changes the result."""
        return self.sensitive
    ####

    @property
    def improves_path(self) -> bool:
        """Require a passing path screen and a strict improvement in late RMS error."""
        return not self.failures and self.max_error <= LOG_TOLERANCE and self.late_rms < self.nominal_late_rms
    ####
####


class PathAxis(_PathScore, _Training):
    """Manufacturer PDF with a separate point at the path's last supported time."""

    prefix: _Training
    prefix_correlation_s: PositiveFloat | None
    withheld_from_s: PositiveFloat
    endpoint_si: PositiveFloat
    endpoint_ratio: PositiveFloat
    checked_bins: PositiveInt
    training_bins: PositiveInt
    interleaved_rms: NonNegativeFloat
    beyond_max_error: NonNegativeFloat
####


class WindowAxis(_PathScore):
    """Two-hour window checks on observed brackets, without a synthetic endpoint."""

    neighbor_s: tuple[PositiveFloat, ...]
    observed_over_fit: tuple[PositiveFloat, ...]
    observed_over_prefix: tuple[PositiveFloat, ...]
    outside_screen: dict[str, LocalComparison]
    prefix_two_hour: str
    two_hour: str
    withheld_s: tuple[PositiveFloat, ...]

    @model_validator(mode="after")
    def check_neighbors(self) -> Self:
        """A bracket outside the trial window retains times but carries no scored ratios."""
        for status, ratios in (
            (self.two_hour, self.observed_over_fit), (self.prefix_two_hour, self.observed_over_prefix)
        ):
            if len(ratios) != (0 if status == "case_limit" else len(self.neighbor_s)):
                raise ValueError("Expected one ratio per eligible neighbor")
            ####
        ####
        return self
    ####
####


class _WindowFit(WindowAxis, _Training):
    """Window fit selected by fourth-power training error."""

    prefix: _Training
####


class _PeakFit(WindowAxis, _PeakTraining):
    """Window fit selected by the peak error on alternate or binned readings."""

    prefix: _PeakTraining
    checked_points: PositiveInt
    interleaved_points: PositiveInt
    interleaved_rms: NonNegativeFloat
    interleaved_max: NonNegativeFloat
####


class _Samples(_Reviewed):
    """Sparse source points with an axis-specific interval and one held-out fit."""

    count: PositiveInt
    interval_s: Span
    endpoint_si: PositiveFloat
    withheld_count: PositiveInt
    candidate: Score
####


class PulseAxis(_Samples, _Trace):
    """Comparison of the selected Pulse response against two archived controls."""

    prefix: _Training
    selected: _Training
    baseline: Score
    previous: Score
    comparison: Score
    output_code: str
    short_check_count: int = Field(ge=0)
    short_check_max_error: NonNegativeFloat | None

    @property
    def resolution_sensitive(self) -> bool:
        """Refer to the selected comparison rather than the training candidate."""
        return self.comparison.sensitive
    ####

    @property
    def failures(self) -> tuple[str, ...]:
        """Return reasons for withholding the selected response in the review."""
        return self.comparison.failures
    ####

    @property
    def improves_path(self) -> bool:
        """A sparse comparison cannot qualify as continuous manufacturer-path evidence."""
        return False
    ####
####


AxisFit: TypeAlias = PathAxis | _WindowFit | _PeakFit | PulseAxis


class Panel(_Reviewed):
    """The measurement label and time settings shared by a single source panel."""

    sha256: str = Field(pattern="^[0-9a-f]{64}$", description="Digest of the figure's source PDF.")
    axes: dict[str, AxisFit] = Field(description="Fits by printed axis, or one unnamed trace.")
    interval_s: Span | None = None
    cutoff_s: PositiveFloat | None = None
    correlation_s: PositiveFloat | None = None
    prefix_correlation_s: PositiveFloat | None = None
    record_s: PositiveFloat | None = None
    page: PositiveInt | None = None
    figure: PositiveInt | None = None
    url: str | None = None
    condition: str | None = None
    shared_devices: tuple[str, ...] = ()
    revision: str | None = None
    unit: str | None = None
    choice: str | None = None
    selected_correlation_s: PositiveFloat | None = None

    def cutoff(self, axis: str) -> float:
        """Return the last training boundary in seconds for the specified trace."""
        trace = self.axes[axis]
        cutoff = trace.withheld_from_s if isinstance(trace, PathAxis) else self.cutoff_s
        if cutoff is None:
            raise ValueError("Missing earlier-fit cutoff")
        ####
        return cutoff
    ####

    def prefix_time(self, axis: str) -> float | None:
        """Return the early fit's Gauss–Markov correlation time in seconds when active."""
        row = self.axes[axis]
        if not row.prefix.amplitudes_si.get("G"):
            return None
        ####
        time = row.prefix_correlation_s if isinstance(row, PathAxis) else self.prefix_correlation_s
        if time is None:
            raise ValueError("Missing fitted correlation time")
        ####
        return time
    ####

    def prefix_channel(self, axis: str) -> AxisConfig:
        """Reconstruct the early fit using only the selected trace's active terms."""
        row = self.axes[axis]
        terms = row.prefix.amplitudes_si
        return AxisConfig(
            white_noise_density=row.white_si, bias_std=terms.get("G", 0.0),
            bias_correlation_time=self.prefix_time(axis),
            bias_random_walk_density=terms.get("R", 0.0), flicker_bias_std=terms.get("F", 0.0),
            flicker_min_correlation_time=1.0, flicker_max_correlation_time=10000.0, flicker_components=16,
        )
    ####
####


class IndependentStudy(_Reviewed):
    """Separate hardware or run comparisons, retained apart from the fitted observations."""

    title: str
    url: str
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    condition: str
    sensor: Literal["gyro", "accel"]
    axis: Literal["X", "Y", "Z"]
    traces: PositiveInt
    median_rms: NonNegativeFloat
####


class FitStudy(_Reviewed):
    """A complete two-channel review. A withheld result can have diagnostics without a document."""

    panels: dict[str, Panel]
    passed: bool = Field(validation_alias=AliasChoices("path_passes", "passed"))
    document: ProfileDocument | None = Field(description="Inactive comparison profile, absent if withheld.")
    interval_s: Span | None = None
    physical_run_limit_s: None = None
    independent: dict[str, IndependentStudy] = Field(default_factory=dict)
    previous_kind: str | None = None
    white_source: str | None = None
    method: str | None = None
    original_panels: dict[str, Panel] | None = None
    peak_trial: FitStudy | None = None

    def interval(self, sensor: str, axis: str) -> Span:
        """Use an axis-specific Allan interval before a panel or study default."""
        panel = self.panels[sensor]
        trace = panel.axes[axis]
        bounds = trace.interval_s if isinstance(trace, PulseAxis) else panel.interval_s or self.interval_s
        if bounds is None or bounds[0] >= bounds[1]:
            raise ValueError("Missing or reversed Allan interval")
        ####
        return bounds
    ####

    def reading_times(self, sensor: str, axis: str, tau_s: tuple[float, ...]) -> tuple[float, ...]:
        """Select actual figure times in seconds and check the sparse fit's recorded sampling grid."""
        lo, hi = self.interval(sensor, axis)
        times = tuple(t for t in tau_s if lo <= t <= hi)
        if not times:
            raise ValueError("No source readings inside the screened interval")
        ####
        trace = self.panels[sensor].axes[axis]
        if isinstance(trace, PulseAxis) and (len(times) != trace.count or (times[0], times[-1]) != (lo, hi)):
            raise ValueError("Pulse sample grid changed")
        ####
        return times
    ####

    def common_intervals(self) -> dict[str, Span]:
        """Map each sensor to the intersection of its printed traces' intervals in seconds."""
        result = {}
        for sensor, panel in self.panels.items():
            starts, ends = zip(*(self.interval(sensor, axis) for axis in panel.axes), strict=True)
            result[sensor] = max(starts), min(ends)
            if max(starts) >= min(ends):
                raise ValueError("No common interval across axes")
            ####
        ####
        return result
    ####

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if (self.document is not None) != self.passed or (self.document and self.document.metadata.active):
            raise ValueError("Only screened, inactive comparison documents are permitted")
        ####
        if set(self.panels) != {"gyro", "accel"}:
            raise ValueError("Both sensor panels are required")
        ####
        if len({type(row) for panel in self.panels.values() for row in panel.axes.values()}) != 1:
            raise ValueError("All traces must follow the same review method")
        ####
        for sensor, panel in self.panels.items():
            if set(panel.axes) not in ({"unspecified"}, set("XYZ")):
                raise ValueError("Preserve the original unspecified trace or a full XYZ triad")
            ####
            for axis, row in panel.axes.items():
                start, stop = self.interval(sensor, axis)
                if not start < panel.cutoff(axis) < stop:
                    raise ValueError("Held-out cutoff must be inside the calibration interval")
                ####
                panel.prefix_time(axis)
                if isinstance(row, WindowAxis):
                    inside = all(start <= time <= stop for time in (7200., *row.neighbor_s))
                    if any((status == "case_limit") == inside for status in (row.two_hour, row.prefix_two_hour)):
                        raise ValueError("Two-hour comparison does not respect the fit interval")
                    ####
                ####
            ####
        ####
        self.common_intervals()
        return self
    ####
####


class _Locator(_Reviewed):
    """Location of one studied axis in the original PDF."""

    figure: str
    pdf_page: PositiveInt
####


class _Pair(_Reviewed):
    """Cross-study comparison count and RMS log10 deviation error."""

    n: PositiveInt
    rms: NonNegativeFloat
####


class _Transfer(_Reviewed):
    """Transfer across two unidentified grades. Keys pair the source and target axis labels."""

    target: str
    pairs: dict[str, _Pair]
####


class _FamilyTraining(_Reviewed):
    """The white coefficient N is estimated jointly on these unidentified grades."""

    code: str = Field(pattern="^N[FGR]{1,3}$")
    amplitudes_si: dict[Literal["N", "F", "G", "R"], NonNegativeFloat]
    train_l4: NonNegativeFloat
    train_s: tuple[PositiveFloat, ...]

    @model_validator(mode="after")
    def check_white(self) -> Self:
        if sorted(self.code) != sorted(self.amplitudes_si) or not self.amplitudes_si.get("N"):
            raise ValueError("Family fits must include their own positive white amplitude")
        ####
        return self
    ####
####


class _FamilyAxis(_Samples):
    """An unspecified grade has no fixed white input to borrow from a catalog grade."""

    fixed_white_si: None
    allowance: NonNegativeFloat
    withheld_rms: NonNegativeFloat
    prefix: _FamilyTraining
    selected: _FamilyTraining
####


class _FamilyPanel(_Reviewed):
    """One family-only figure, with separate residuals by exact model, trial name and axis."""

    axes: dict[str, _FamilyAxis]
    correlation_s: PositiveFloat | None
    prefix_correlation_s: PositiveFloat | None
    cutoff_s: PositiveFloat
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    url: str
    figure: str
    unit: str
    source_axes: dict[str, _Locator] | None
    grade_comparison: dict[str, dict[str, dict[str, Score]]] = Field(
        description="Device → comparison name → printed axis → score against this family figure."
    )
    transfer: _Transfer | None = None

    @model_validator(mode="after")
    def check_axes(self) -> Self:
        """Keep family comparisons complete and preserve their printed axis identities."""
        if set(self.axes) != set("XYZ") or (self.source_axes is not None and self.source_axes.keys() != self.axes.keys()):
            raise ValueError("Expected three family traces with matching source locations")
        ####
        for conditions in self.grade_comparison.values():
            if not conditions or any(scores.keys() != self.axes.keys() for scores in conditions.values()):
                raise ValueError("Expected a score per family trace and condition")
            ####
        ####
        return self
    ####
####


class _Family(_Reviewed):
    """Study context for a family, with no evidence establishing a particular grade."""

    family: str
    tested_suffix: None
    condition: str
    record_hours: PositiveFloat | None
    panels: dict[str, _FamilyPanel]
    physical_run_limit_s: None

    @model_validator(mode="after")
    def check_panels(self) -> Self:
        """Prevent silently borrowing a grade from the opposite channel."""
        if set(self.panels) != {"gyro", "accel"}:
            raise ValueError("Expected both sensor panels")
        ####
        if self.panels["gyro"].grade_comparison.keys() != self.panels["accel"].grade_comparison.keys():
            raise ValueError("Both family panels must cover the same grade comparisons")
        ####
        return self
    ####
####


class SparseReview(_Reviewed):
    pulse: dict[str, FitStudy]
    honeywell: dict[str, _Family]
    withheld: dict[str, str]
####


class FitLibrary(_Reviewed):
    """Validated inputs, keyed by device. Distinct studies retain their own acceptance checks."""

    manufacturer: dict[str, FitStudy]
    windows: dict[str, FitStudy]
    sparse: SparseReview

    def export(self, device: str, study: FitStudy) -> dict[str, JsonValue]:
        """Return the unmodified JSON fields for a screened device and review.

        Confirm that this study belongs to the requested source before releasing the
        original diagnostics. An independently loaded but equal study is valid.
        """
        window = self.windows.get(device)
        if study == self.manufacturer.get(device):
            name, keys = "adis_paths_fit.json", (device,)
        elif study == self.sparse.pulse.get(device):
            name, keys = "sparse_figures.json", ("pulse", device)
        elif study == window:
            name, keys = "long_window.json", (device,)
        elif window and study == window.peak_trial:
            name, keys = "long_window.json", (device, "peak_trial")
        else:
            raise ValueError(f"Unknown fitted source for {device}")
        ####
        raw: JsonValue = _original(_verified(name))
        for key in keys:
            if not isinstance(raw, dict):
                raise ValueError(f"Missing review {device} in {name}")
            ####
            raw = raw[key]
        ####
        if not isinstance(raw, dict):
            raise ValueError(f"Expected a study for {device} in {name}")
        ####
        return deepcopy(raw)
    ####

    def context(self, device: str, family: str) -> str | None:
        """Resolve an unknown-grade family note or the specific reason for withholding a fit."""
        studies = [name for name, item in self.sparse.honeywell.items() if item.family == family]
        if studies:
            return "Grade unknown · " + ", ".join(studies)
        ####
        return self.sparse.withheld.get(device, self.sparse.withheld.get(family))
    ####
####


_FILES: Final[tuple[_File, ...]] = ("adis_paths_fit.json", "long_window.json", "sparse_figures.json")
_OBJECT: Final = TypeAdapter(dict[str, JsonValue])


def _verified(name: str) -> bytes:
    """Verify each read against the ledger. Cached decoding must never hide a changed file."""
    relative = f"research/allan/reviewed/{name}"
    raw = (ROOT.parent / relative).read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != load_ledger().inputs[relative]:
        raise ValueError(f"Stale review {relative}")
    ####
    return raw
####


@lru_cache(maxsize=len(_FILES))
def _original(raw: bytes) -> dict[str, JsonValue]:
    """Decode verified source bytes once. Only private, read-only consumers share this tree."""
    return _OBJECT.validate_python(decode(raw))
####


def review_file(name: str) -> dict:
    """Return caller-owned source JSON by device or report section for lossless publication.

    The unmodified key names, numeric spelling and extra source diagnostics are part of the
    download format. Scientific callers use the normalized fields returned by library().
    """
    raw = _verified(name)
    if name in _FILES:
        return deepcopy(_original(raw))
    ####
    return _OBJECT.validate_python(decode(raw))
####


def library() -> FitLibrary:
    """Build a caller-owned review, shared across selection and analysis for this catalog build.

    The cache holds only decoded inputs keyed by verified bytes. All nested mappings on the
    returned models belong to this call, even when a prior consumer changed its own copy.
    """
    manufacturer, windows, sparse = (_original(_verified(name)) for name in _FILES)
    return FitLibrary.model_validate({"manufacturer": manufacturer, "windows": windows, "sparse": sparse})
####
