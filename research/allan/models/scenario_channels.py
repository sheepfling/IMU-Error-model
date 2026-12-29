"""Apply identified additive processes without changing the mechanical calibration or output settings."""

from math import hypot
from typing import Literal, Self, TypeAlias

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, model_validator

from imu_error_model import AxisConfig
from imu_error_model.config import AxisValue
from imu_error_model.processes import gauss_markov_parameters
from imu_catalog.qualification.scenarios import XYZ
from research.records import Record
from .solver import bank

__all__ = ["AxisStudy", "ChannelStudy", "freeze", "remove_reversion", "select_study", "with_dynamics"]

_Mode: TypeAlias = Literal["axis_fit", "window_fit", "replay"]
_Levels: TypeAlias = tuple[NonNegativeFloat, NonNegativeFloat, NonNegativeFloat]


class ChannelStudy(Record):
    """The selected fit for one channel. Keep the sampled interval separate from simulation time."""

    model_config = ConfigDict(validate_default=True)
    title: str = Field(min_length=1, description="Publication and figure.")
    url: str = Field(min_length=1, description="Citation for the original observations.")
    first_s: PositiveFloat = Field(description="First averaging time shared by all three axes.")
    last_s: PositiveFloat = Field(description="Last averaging time shared by all three axes.")
    flicker: _Levels = Field(description="Fitted XYZ Allan targets in SI channel units.")
    walk: _Levels = Field(description="Fitted XYZ diffusion drives in SI channel units per root second.")
    white: _Levels | None = Field(description="XYZ white coefficients, absent when the original input is fixed.")

    @model_validator(mode="after")
    def check_overlap(self) -> Self:
        """Reject disjoint axis windows."""
        if self.first_s >= self.last_s:
            raise ValueError("No common interval for the three fitted axes")
        ####
        return self
    ####

    def apply(self, base: AxisConfig) -> AxisConfig:
        """Keep the configured white coefficient unless the fit identified another one."""
        return with_dynamics(base, flicker=self.flicker, walk=self.walk, white=self.white)
    ####
####


class AxisStudy(Record):
    """Decision on the reviewed axis fits, with no implied qualification of elapsed accuracy."""

    model_config = ConfigDict(validate_default=True)
    kind: _Mode
    gyro: ChannelStudy
    accel: ChannelStudy
    sensitive: bool
    band_sensitive: bool

    @model_validator(mode="after")
    def check_white_source(self) -> Self:
        """Only bounded window fits replace the white coefficients."""
        if any((p.white is not None) != (self.kind == "window_fit") for p in (self.gyro, self.accel)):
            raise ValueError("White source does not match the fitting method")
        ####
        return self
    ####
####


class _ReportFields(BaseModel):
    """Read a projection of the older diagnostic reports, leaving unused residual arrays in the archive."""

    model_config = ConfigDict(extra="ignore", frozen=True, allow_inf_nan=False, validate_default=True, strict=True)
####


class _JointFit(_ReportFields):
    amplitudes_si: dict[str, NonNegativeFloat]
####


class _Replay(_ReportFields):
    both: _JointFit
####


class _Candidate(_ReportFields):
    amplitudes_si: dict[str, NonNegativeFloat] | None = None
    checks: _Replay | None = None
####


class _Choice(_ReportFields):
    model: str
    models: dict[str, _Candidate]
    first_s: PositiveFloat
    last_s: PositiveFloat
    white_si: PositiveFloat | None = None

    def levels(self, kind: _Mode) -> dict[str, float]:
        """Return selected SI amplitudes by fitted process. Only FR has a diffusion drive."""
        selected = self.models.get(self.model)
        if self.model not in ("F", "FR") or selected is None:
            raise ValueError("Missing or unsupported axis model")
        ####
        if kind == "replay":
            values = selected.checks.both.amplitudes_si if selected.checks else None
        else:
            values = selected.amplitudes_si
        ####
        if values is None or values.keys() != set(self.model):
            raise ValueError("Axis terms differ from selected model")
        ####
        return values
    ####
####


class _Axis(_Choice):
    window: _Choice | None = None
    replay: _Choice | None = None

    def select(self, kind: _Mode) -> _Choice:
        """Select the same tested procedure on each of X, Y and Z."""
        choice = self.window if kind == "window_fit" else self.replay if kind == "replay" else self
        if choice is None:
            raise ValueError("No result for the selected fitting procedure")
        ####
        return choice
    ####
####


class _Panel(_ReportFields):
    title: str
    source: str
    axes: dict[str, _Axis]

    def channel(self, kind: _Mode) -> ChannelStudy:
        """Normalize source order to XYZ and retain the intersection of the three sampled intervals."""
        if self.axes.keys() != set("XYZ"):
            raise ValueError("Axis-specific fits require X, Y and Z")
        ####
        rows = [self.axes[key].select(kind) for key in "XYZ"]
        fitted = [row.levels(kind) for row in rows]
        return ChannelStudy.model_validate({
            "title": self.title, "url": self.source,
            "first_s": max(row.first_s for row in rows), "last_s": min(row.last_s for row in rows),
            "flicker": [a["F"] for a in fitted], "walk": [a.get("R", 0.0) for a in fitted],
            "white": [row.white_si for row in rows] if kind == "window_fit" else None,
        })
    ####
####


class _Band(_ReportFields):
    passes: bool
####


class _Decision(_Band):
    panels: dict[str, _Panel]
    reading_sensitive: bool
    band_checks: dict[str, _Band]
    replay_passes: bool = False
    window_passes: bool = False
    window_sensitive: bool | None = None
    replay_sensitive: bool | None = None
####


def select_study(report: object) -> AxisStudy | None:
    """Load a reviewed axis comparison. A rejected fit yields no scenario.

    A bounded window takes priority over a replay, which takes priority over the
    full-axis fit. Require the sensitivity flag from the selected procedure.
    """
    decision = _Decision.model_validate(report)
    if decision.window_passes:
        kind, sensitive = "window_fit", decision.window_sensitive
    elif decision.replay_passes:
        kind, sensitive = "replay", decision.replay_sensitive
    elif decision.passes:
        kind, sensitive = "axis_fit", decision.reading_sensitive
    else:
        return None
    ####
    if sensitive is None or decision.panels.keys() != {"gyro", "accel"} or not decision.band_checks:
        raise ValueError("Incomplete two-channel sensitivity review")
    ####
    return AxisStudy(
        kind=kind, sensitive=sensitive, band_sensitive=any(not test.passes for test in decision.band_checks.values()),
        gyro=decision.panels["gyro"].channel(kind), accel=decision.panels["accel"].channel(kind),
    )
####


def with_dynamics(
    base: AxisConfig, *, flicker: AxisValue | None = None, walk: AxisValue | None = None,
    stationary: AxisValue | None = None, correlation_s: float | None = None, white: XYZ | None = None,
) -> AxisConfig:
    """Apply SI inputs to a channel. Omitted processes keep their existing settings.

    A fitted white triad replaces the entire white covariance. The stationary
    amplitude and correlation time belong to one process. An absent time
    must never silently turn its amplitude into a second diffusion drive.
    """
    if stationary is None and correlation_s is not None:
        raise ValueError("A fitted correlation requires a stationary amplitude")
    ####
    if stationary is not None and np.any(stationary) and correlation_s is None:
        raise ValueError("A nonzero stationary amplitude requires a correlation time")
    ####
    if white is not None and any(value < 0 for value in white):
        raise ValueError("White density cannot be negative")
    ####
    # Validate *all* coupled fields together. Pydantic model_copy itself skips validation.
    spectrum = base if flicker is None else bank(flicker)
    covariance = base.noise_covariance
    if white is not None:
        x, y, z = white
        covariance = ((x**2, 0.0, 0.0), (0.0, y**2, 0.0), (0.0, 0.0, z**2))
    ####
    terms = AxisConfig(
        white_noise_density=base.white_noise_density if white is None else 0.0,
        noise_covariance=covariance,
        bias_std=base.bias_std if stationary is None else stationary,
        bias_correlation_time=base.bias_correlation_time if stationary is None else correlation_s,
        bias_random_walk_density=base.bias_random_walk_density if walk is None else walk,
        flicker_bias_std=spectrum.flicker_bias_std,
        flicker_min_correlation_time=spectrum.flicker_min_correlation_time,
        flicker_max_correlation_time=spectrum.flicker_max_correlation_time,
        flicker_components=spectrum.flicker_components,
    )
    return base.model_copy(update={key: value for key, value in terms if key in terms.model_fields_set})
####


def freeze(axis: AxisConfig) -> AxisConfig:
    """Move independent initial stationary variance into the run-constant offset exactly once."""
    if (
        not axis.bias_correlation_time or not isinstance(axis.bias_std, float)
        or not isinstance(axis.turn_on_bias_std, float)
    ):
        raise ValueError("Expected a scalar stationary bias")
    ####
    spread = AxisConfig(turn_on_bias_std=hypot(axis.turn_on_bias_std, axis.bias_std)).turn_on_bias_std
    return axis.model_copy(update={"turn_on_bias_std": spread, "bias_std": 0.0, "bias_correlation_time": None})
####


def remove_reversion(axis: AxisConfig, dt: float, expected_time: float = 300.0) -> AxisConfig:
    """Preserve initial and one-step innovation variances while removing mean reversion."""
    if (
        not isinstance(axis.bias_std, float) or axis.bias_std <= 0 or axis.bias_correlation_time != expected_time
        or np.any(axis.bias_random_walk_density) or np.any(axis.flicker_bias_std)
    ):
        raise ValueError("Recheck the original stationary engineering assumption")
    ####
    if dt <= 0 or not np.isfinite(dt):
        raise ValueError("Expected a finite positive sampling period")
    ####
    _, variance = gauss_markov_parameters(axis.bias_std, axis.bias_correlation_time, dt)
    drive = float(np.sqrt(variance / dt))
    if not np.isfinite(drive) or drive <= 0:
        raise ValueError("Expected a finite positive bias drive")
    ####
    return with_dynamics(freeze(axis), walk=drive)
####
