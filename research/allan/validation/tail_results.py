"""Typed results of comparing the same six axes against alternative Allan fits."""

from collections import Counter
from dataclasses import dataclass
import json
from typing import Final

import numpy as np

from imu_catalog.qualification import FigureComparison, LocalComparison
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.reviewed import AxisFit, FitStudy, Span
from research.index import Sensor
from research.run_export import CsvRow

__all__ = ["AxisAssessment", "Boundary", "FitResult", "LateErrors", "ProfileAssessment", "TailReport"]

_PATH: Final = "PDF path boundary"


@dataclass(frozen=True, slots=True, kw_only=True)
class LateErrors:
    """Log10 RMS errors on the same late bins, plus a peak over the entire fit interval."""

    original: float
    fitted: float
    white_only: float
    original_white_fit_bias: float
    peak: float
    worst_s: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Boundary:
    """PDF stroke at an exact boundary, separate from digitized samples on either side."""

    full_ratio: float
    full_check: str
    earlier_ratio: float
    earlier_check: str
####


@dataclass(frozen=True, slots=True, kw_only=True)
class FitResult:
    """Two-hour source checks for both fits and four comparable late errors."""

    white_si: float
    full: LocalComparison
    earlier: LocalComparison
    cutoff_s: float
    boundary: Boundary | None
    late_count: int
    errors: LateErrors

    @property
    def full_status(self) -> str:
        """Distinguish the exact panel endpoint from a two-sided source bracket."""
        if self.boundary and self.full.status == "case_limit":
            return _PATH
        ####
        return "edge sensitive" if self.full.edge_sensitive else self.full.status
    ####

    @property
    def earlier_status(self) -> str:
        """Label the same source coordinate for the independently fitted prefix."""
        return _PATH if self.full_status == _PATH else self.earlier.status
    ####
####


def _series(values: tuple | None) -> str | None:
    """Encode a vector for a single CSV field. Preserve missing vectors as empty cells."""
    return json.dumps(values, allow_nan=False) if values else None
####


@dataclass(frozen=True, slots=True, kw_only=True)
class AxisAssessment:
    """The selected profile and optional study on one printed sensor axis."""

    device: str
    profile: str
    sensor: Sensor
    axis: str
    alternative: str
    source: FigureComparison
    original_white_si: float
    baseline: LocalComparison
    limits: Span
    check: AxisFit
    fit: FitResult | None

    @property
    def initially_low(self) -> bool:
        """Count an underprediction only on source coordinates reliable enough for this screen."""
        return self.baseline.status == "underpredicts" and not self.baseline.edge_sensitive
    ####

    @property
    def full_check(self) -> str:
        """Use a direct PDF boundary check if a bracketing comparison is unavailable."""
        if not self.fit:
            return "withheld"
        ####
        return self.fit.boundary.full_check if self.fit.boundary else self.fit.full_status
    ####

    @property
    def earlier_check(self) -> str:
        """Use the same source location as the full fit."""
        if not self.fit:
            return "unavailable"
        ####
        return self.fit.boundary.earlier_check if self.fit.boundary else self.fit.earlier_status
    ####

    @property
    def white_ratio(self) -> float | None:
        """Return candidate over original white amplitude when a document is available."""
        return self.fit.white_si / self.original_white_si if self.fit else None
    ####

    def export(self) -> CsvRow:
        """Serialize the axis comparison for tail_axes.csv, keeping both checks and their original units."""
        fit = self.fit
        path = fit.boundary if fit else None
        late = fit.errors if fit else None
        return dict(
            device=self.device, profile=self.profile, sensor=self.sensor, axis=self.axis, alternative=self.alternative,
            url=self.source.url, sha256=self.source.source_sha256, condition=self.source.condition,
            white_unit="rad/s/√Hz" if self.sensor == "gyro" else "m/s²/√Hz",
            original_white_si=self.original_white_si, fit_white_si=fit.white_si if fit else None,
            white_ratio=self.white_ratio, original_2h=self.baseline.status,
            original_edge_sensitive=self.baseline.edge_sensitive, neighbors_s=_series(self.baseline.times_s),
            observed_over_original=_series(self.baseline.observed_over_model),
            start_s=self.limits[0], end_s=self.limits[1], fit_2h=fit.full_status if fit else "withheld",
            observed_over_fit=_series(fit.full.observed_over_model) if fit else None,
            source_bounds_over_fit=_series(fit.full.source_bounds_over_model) if fit else None,
            path_at_7200s_over_fit=path.full_ratio if path else None, boundary_check=path.full_check if path else None,
            late_readings=fit.late_count if fit else 0, original_late_rms=late.original if late else None,
            fit_late_rms=late.fitted if late else None, fit_white_only_late_rms=late.white_only if late else None,
            original_white_fit_bias_late_rms=late.original_white_fit_bias if late else None,
            original_white_fit_bias_peak=late.peak if late else None,
            original_white_fit_bias_worst_s=late.worst_s if late else None,
            prefix_rms=self.check.withheld_rms if fit else None, prefix_cutoff_s=fit.cutoff_s if fit else None,
            prefix_2h=fit.earlier_status if fit else None,
            observed_over_prefix=_series(fit.earlier.observed_over_model) if fit else None,
            path_at_7200s_over_prefix=path.earlier_ratio if path else None,
            prefix_boundary_check=path.earlier_check if path else None,
            resolution_sensitive=self.check.resolution_sensitive if fit else None, physical_run_limit_s=None,
            failures=" | ".join(self.check.failures),
        )
    ####
####


def _counts(values: Counter[str]) -> str:
    """Format a histogram only at the report boundary."""
    return " | ".join(f"{v} {k}" for k, v in sorted(values.items()))
####


@dataclass(frozen=True, slots=True, kw_only=True)
class ProfileAssessment:
    """All six channels must use the same document. A withheld model stays absent on all axes."""

    device: str
    profile: str
    alternative: str
    axes: tuple[AxisAssessment, ...]
    document: str | None
    document_sha256: str | None
    sample_period_s: float | None
    original_sample_period_s: float

    def __post_init__(self) -> None:
        if len(self.axes) != 6 or {(r.sensor, r.axis) for r in self.axes} != {
            (s, a) for s in ("accel", "gyro") for a in "XYZ"
        }:
            raise ValueError("Expected both XYZ triads in a whole-device comparison")
        ####
        if any((r.fit is None) != (self.document is None) for r in self.axes):
            raise ValueError("A document must cover the entire profile")
        ####
    ####

    @property
    def improved_axes(self) -> int | None:
        """Count post-fit RMS reductions on the original late bins."""
        if not self.document:
            return None
        ####
        return sum(r.fit.errors.fitted < r.fit.errors.original for r in self.axes if r.fit)
    ####

    @property
    def changes_white(self) -> bool | None:
        """Distinguish changes to the white coefficient from changes to slow dynamics."""
        if not self.document:
            return None
        ####
        return any(not np.isclose(r.white_ratio, 1., rtol=1e-10, atol=0.) for r in self.axes if r.white_ratio is not None)
    ####

    @property
    def full_summary(self) -> str:
        """Format counts of full-fit decisions across the six axes."""
        return _counts(Counter(r.fit.full_status if r.fit else "withheld" for r in self.axes))
    ####

    @property
    def earlier_summary(self) -> str:
        """Format counts of the earlier-fit decisions across the six axes."""
        return _counts(Counter(r.earlier_check for r in self.axes))
    ####

    def export(self) -> CsvRow:
        """Return one underprediction.csv row with axis counts, time limits and document identity."""
        outside = sum(r.check.withheld_rms > LOG_TOLERANCE for r in self.axes)
        return dict(
            device=self.device, profile=self.profile, original_low_axes=sum(r.initially_low for r in self.axes),
            alternative=self.alternative, figure_check_at_2h=self.full_summary,
            earlier_calibration_at_2h=self.earlier_summary, late_rms_improved_axes=self.improved_axes,
            earlier_fit_rms_above_tolerance_axes=outside if self.document else None,
            min_axis_end_s=min(r.limits[1] for r in self.axes), max_axis_end_s=max(r.limits[1] for r in self.axes),
            document=self.document, document_sha256=self.document_sha256, sample_period_s=self.sample_period_s,
            original_sample_period_s=self.original_sample_period_s, changes_white_input=self.changes_white,
            physical_run_limit_s=None,
        )
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class TailReport:
    """Per-profile comparisons and the single reviewed study selected per device with a fit."""

    results: tuple[ProfileAssessment, ...]
    studies: dict[str, FitStudy]

    @property
    def axes(self) -> tuple[AxisAssessment, ...]:
        """Flatten in device, profile, sensor, axis order."""
        return tuple(row for result in self.results for row in result.axes)
    ####
####
