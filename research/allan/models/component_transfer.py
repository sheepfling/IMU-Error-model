"""Screen slow terms against component readings, preserving the chip's configured white noise."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, NamedTuple, TypedDict

import numpy as np

from imu_catalog.qualification import figure_comparison, horizon_evidence
from research.allan.models.solver import solve

__all__ = ["ComponentScreen", "screen"]

_MODELS: Final = ("W", "F", "R", "FR")
_SPLITS: Final = ("alternate", "late", "all")


class _Point(NamedTuple):
    """One row in the archived component comparison, in its original column order."""

    tau_s: float
    axis: str
    point_index: int
    observed_si: float
    baseline_si: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Fit:
    """Score on the withheld points, or the training score for the full fit."""

    log10_rms: float
    amplitudes_si: Mapping[str, float]
    late_slopes: Mapping[str, float]
####


class _FitRow(TypedDict):
    log10_rms: float
    amplitudes_si: dict[str, float]
    late_slopes: dict[str, float]
####


class _Report(TypedDict):
    title: str
    url: str
    sha256: str
    condition: str
    columns: list[str]
    selected: list[_Point]
    duration_s: float
    observed_late_slopes: dict[str, float]
    fits: dict[str, dict[str, _FitRow]]
    use_for_sensitivity: bool
####


@dataclass(frozen=True, slots=True, kw_only=True)
class ComponentScreen:
    """One chip channel. Fits are indexed by (holdout split, process code)."""

    device: str
    sensor: Literal["gyro", "accel"]
    title: str
    url: str
    sha256: str
    condition: str
    selected: tuple[_Point, ...]
    duration_s: float
    observed_late_slopes: Mapping[str, float]
    fits: Mapping[tuple[str, str], _Fit]

    @property
    def use_for_sensitivity(self) -> bool:
        """Require better scores on both holdouts and rising late trends on all three axes."""
        improves = all(
            self.fits[split, "FR"].log10_rms < self.fits[split, simpler].log10_rms
            for split in ("alternate", "late") for simpler in ("W", "F", "R")
        )
        return improves and all(
            self.observed_late_slopes[axis] > 0 and self.fits[split, "FR"].late_slopes[axis] > 0
            for axis in "XYZ" for split in ("late", "all")
        )
    ####

    def export(self) -> _Report:
        """Return the archived diagnostics, grouped by split and then process code."""
        fits: dict[str, dict[str, _FitRow]] = {split: {} for split in _SPLITS}
        for (split, code), fit in self.fits.items():
            fits[split][code] = _FitRow(
                log10_rms=fit.log10_rms, amplitudes_si=dict(fit.amplitudes_si), late_slopes=dict(fit.late_slopes),
            )
        ####
        return _Report(
            title=self.title, url=self.url, sha256=self.sha256, condition=self.condition,
            columns=list(_Point._fields), selected=list(self.selected), duration_s=self.duration_s,
            observed_late_slopes=dict(self.observed_late_slopes), fits=fits,
            use_for_sensitivity=self.use_for_sensitivity,
        )
    ####
####


def screen(device: str, sensor: Literal["gyro", "accel"]) -> ComponentScreen:
    """Keep the configured white variance by axis. Test a common slow term against later data."""
    panel = figure_comparison(device, sensor=sensor)
    duration = horizon_evidence(device).source_record_s
    if not duration or not panel or panel.sensor != sensor or panel.provisional or set(panel.axes) != set("XYZ"):
        raise ValueError("A recording length and three named component axes are required")
    ####
    readings = tuple(sorted(
        _Point(t, axis, index, y, white)
        for axis, trace in panel.axes.items()
        for index, (t, y, white) in enumerate(zip(trace.tau_s, trace.observed_si, trace.predicted_si, strict=True))
        if 1 <= t <= duration / 10
    ))
    tau = np.array([r.tau_s for r in readings])
    axes = np.array([r.axis for r in readings])
    white_var = np.square([[r.baseline_si for r in readings]])
    y = np.array([[r.observed_si for r in readings]])
    # Hold out odd quarter decades together across axes, then the final decade.
    splits = {
        "alternate": np.floor(4 * np.log10(tau)) % 2 == 0, "late": tau < duration / 100,
        "all": np.ones(len(tau), bool),
    }
    late = ~splits["late"]

    def slopes(values: np.ndarray) -> Mapping[str, float]:
        """Map source axis to log deviation slope over its last retained decade."""
        result: dict[str, float] = {}
        for axis in "XYZ":
            subset = (axes == axis) & late
            if subset.sum() < 4:
                raise ValueError("Sparse late readings")
            ####
            result[axis] = float(np.polyfit(np.log10(tau[subset]), np.log10(values[0, subset]), 1)[0])
        ####
        return MappingProxyType(result)
    ####

    actual = slopes(y)
    fits: dict[tuple[str, str], _Fit] = {}
    for split, mask in splits.items():
        for model in _MODELS:
            fit = solve(tau, white_var, y, mask, model)
            score = fit.train if split == "all" else fit.test
            if score is None:
                raise ValueError(f"No withheld component readings for {split}")
            ####
            fits[split, model] = _Fit(
                log10_rms=score, amplitudes_si=MappingProxyType(fit.amplitudes), late_slopes=slopes(fit.prediction),
            )
        ####
    ####
    return ComponentScreen(
        device=device, sensor=sensor, title=panel.title, url=panel.url, sha256=panel.source_sha256, condition=panel.condition,
        selected=readings, duration_s=duration, observed_late_slopes=actual, fits=MappingProxyType(fits),
    )
####
