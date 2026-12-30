"""Inputs, fitted parameters and predictions for source-blocked Allan comparisons.

Each forecast carries a single origin. Only temporal fits have a cutoff and
only transfers have donor groups. Publication flattens these variants once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from math import isfinite
from types import MappingProxyType
from typing import Literal, TypeAlias, TypedDict

import numpy as np

from imu_error_model import AxisConfig
from imu_catalog.qualification import InstrumentClass
from imu_catalog.qualification.analytical import components
from research.allan.models.growth import candidate

__all__ = [
    "Anchor", "Citation", "Control", "Donor", "Errors", "Estimate", "Excluded", "Experiment",
    "Features", "Fit", "Forecast", "ForecastTrace", "Method", "Point", "Prefix", "Retrospective",
    "Selected", "Sensor", "SourceSet", "Trace", "Transfer", "Trial", "export_experiment",
]

Sensor: TypeAlias = Literal["gyro", "accel"]


@dataclass(frozen=True, slots=True)
class Features:
    """Only pre-existing predictors and exclusion keys. No curve ordinates or fitted inputs."""

    device: str
    sensor: Sensor
    axis: str
    group: str
    source_sha256: str
    instrument: InstrumentClass
    white_si: float
    stability_si: float | None

    @property
    def technology(self) -> str | None:
        """Return the documented transducer class of the channel being evaluated."""
        return self.instrument.gyro if self.sensor == "gyro" else self.instrument.accel
    ####

    @property
    def key(self) -> str:
        return f"{self.device}/{self.sensor}/{self.axis}"
    ####
####


@dataclass(frozen=True, slots=True)
class Point:
    """One original observation in SI deviation and its reading sensitivity."""

    t: float
    y: float
    low: float
    high: float
    allowance: float

    def __post_init__(self) -> None:
        if not (
            self.t > 0
            and 0 < self.low <= self.y <= self.high
            and self.allowance >= 0
            and np.isfinite([self.t, self.high, self.allowance]).all()
        ):
            raise ValueError("Expected a positive original deviation within finite reading limits")
        ####
    ####

    @property
    def limits(self) -> tuple[float, float]:
        """Lower and upper SI deviation after source band and digitization allowances."""
        return self.low * 10**-self.allowance, self.high * 10**self.allowance
    ####
####



@dataclass(frozen=True, slots=True, kw_only=True)
class Citation:
    """The printed statistic, original units, test conditions and omissions from one figure."""

    title: str
    url: str
    condition: str
    shared_devices: tuple[str, ...]
    statistic: str
    original_unit: str
    unit_si: str
    stability_source: str | None
    stability_is_allan_minimum: bool | None
    condition_on_white_input: str
    omitted_times_s: tuple[float, ...]
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Trace:
    """A nonempty source trace after removing unsupported averaging times."""

    inputs: Features
    points: tuple[Point, ...]
    record_s: float | None
    citation: Citation

    def __post_init__(self) -> None:
        if not self.points or any(a.t >= b.t for a, b in zip(self.points, self.points[1:])):
            raise ValueError("Expected strictly increasing original times")
        ####
        if self.record_s is not None and (not isfinite(self.record_s) or self.points[-1].t * 2 > self.record_s):
            raise ValueError("Insufficient record length for two Allan windows")
        ####
        if self.points[-1].t > 86400 or any(p.t in self.citation.omitted_times_s for p in self.points):
            raise ValueError("Ineligible time in forecast trace")
        ####
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Excluded:
    """Reason a channel or one axis could not be scored."""

    device: str
    sensor: Sensor
    reason: str
    source_sha256: str | None = None
    axis: str | None = None
####


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceSet:
    """Original traces and the corresponding census of exclusions."""

    traces: tuple[Trace, ...]
    excluded: tuple[Excluded, ...]
####


@dataclass(frozen=True, slots=True)
class Estimate:
    """White density N, flicker target F, walk density R, stationary sigma G and time constant."""

    n: float
    f: float = 0.0
    r: float = 0.0
    g: float = 0.0
    correlation_s: float | None = None

    def __post_init__(self) -> None:
        if any(x < 0 or not isfinite(x) for x in (self.n, self.f, self.r, self.g)):
            raise ValueError("Expected finite nonnegative SI amplitudes")
        ####
        if self.correlation_s is not None:
            if not isfinite(self.correlation_s) or self.correlation_s <= 0:
                raise ValueError("Correlation time must be finite and positive")
            ####
        elif self.g:
            raise ValueError("Stationary bias requires a correlation time")
        ####
    ####

    def predict(self, times: np.ndarray) -> np.ndarray:
        axis = candidate(
            AxisConfig(white_noise_density=self.n), {"F": self.f, "R": self.r, "G": self.g}, 1.0, self.correlation_s
        )
        return np.sqrt(sum(components(axis, times).values()))[0]
    ####
####


@dataclass(frozen=True, slots=True)
class Donor:
    """One source trace compressed into an explicitly fixed F+R shape for transfer experiments."""

    inputs: Features
    coefficients: Estimate
    rms_decades: float
    first_s: float
    last_s: float
####



@dataclass(frozen=True, slots=True, kw_only=True)
class Errors:
    """Deviation errors over matched observations. Signed residuals are log10(predicted / observed)."""

    first_s: float
    last_s: float
    count: int
    signed_decades: float
    rms_decades: float
    median_factor: float
    max_factor: float
    robust_close: bool
    under_1_5x: int
    under_2x: int
    over_1_5x: int
    over_2x: int
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Fit:
    """Coefficients, training RMS in decades and an active search bound."""

    params: Estimate
    rms_decades: float
    edge: bool
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Trial:
    """One candidate evaluated on the held-out end of the training prefix."""

    inner_rms: float
    edge: bool
    inner_params: Estimate
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Control:
    """Fixed coefficients determined before any observations are used."""

    params: Estimate
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Prefix:
    """One fixed process combination estimated on the training interval."""

    cutoff_s: float
    training_last_s: float
    params: Estimate
    prefix_rms: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Anchor:
    """A hypothetical walk added to a prefix fit. The RMS refers to its parent."""

    cutoff_s: float
    training_last_s: float
    params: Estimate
    parent_rms: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Selected:
    """Process combination selected by an inner split and refitted to the prefix."""

    cutoff_s: float
    code: str
    params: Estimate
    prefix_rms: float
    inner_last_s: float
    training_last_s: float
    training_count: int
    trials: Mapping[str, Trial]

    def __post_init__(self) -> None:
        if self.code not in self.trials or not 0 < self.inner_last_s < self.training_last_s:
            raise ValueError("Invalid inner split or untested selection")
        ####
        object.__setattr__(self, "trials", MappingProxyType(dict(self.trials)))
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Transfer:
    """Equal-weight donor groups with original source keys and the last observed time."""

    params: Estimate
    pool: str
    scale: str
    white_factor: float
    donors: Mapping[str, tuple[str, ...]]
    latest_donor_s: float

    def __post_init__(self) -> None:
        if not self.donors or any(not group for group in self.donors.values()):
            raise ValueError("Missing source group in transfer")
        ####
        object.__setattr__(self, "donors", MappingProxyType(dict(self.donors)))
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Retrospective:
    """A catalog comparison added after the forward forecasts are fixed."""

    role: str
    base_sha256: str
    config_sha256: str
####


Method: TypeAlias = Control | Prefix | Anchor | Selected | Transfer


@dataclass(frozen=True, slots=True, kw_only=True)
class Forecast:
    """Predicted SI deviation on the eligible test grid for a single method."""

    basis: Method | Retrospective
    times_s: tuple[float, ...]
    prediction_si: tuple[float, ...]

    @property
    def training_last_s(self) -> float | None:
        """Return the last observation used for a temporal fit, if any."""
        return self.basis.training_last_s if isinstance(self.basis, (Prefix, Anchor, Selected)) else None
    ####

    def check(self, trace: Trace) -> None:
        """Reject source leakage, incomplete predictions and invalid numerical values before scoring."""
        if isinstance(self.basis, Transfer) and trace.inputs.group in self.basis.donors:
            raise ValueError("Shared source in training and test sets")
        ####
        cutoff = 0.
        if isinstance(self.basis, (Prefix, Anchor, Selected)):
            cutoff = self.basis.cutoff_s
            prefix = tuple(p for p in trace.points if p.t <= cutoff)
            if not prefix or prefix[-1].t != self.basis.training_last_s:
                raise ValueError("Training must end at the final original point up to the cutoff")
            ####
            if isinstance(self.basis, Selected) and self.basis.training_count != len(prefix):
                raise ValueError("Training point count does not match the source")
            ####
        ####
        if not self.times_s or self.times_s != tuple(p.t for p in trace.points if p.t > cutoff):
            raise ValueError("A forecast must include every eligible later reading")
        ####
        if len(self.times_s) != len(self.prediction_si) or not all(isfinite(y) and y > 0 for y in self.prediction_si):
            raise ValueError("Expected one positive prediction per averaging time")
        ####
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class ForecastTrace:
    """One input trace and its named forecasts. Incomparable roles have no predicted samples."""

    trace: Trace
    methods: Mapping[str, Forecast]
    incomparable: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        methods = dict(self.methods)
        for forecast in methods.values():
            forecast.check(self.trace)
        ####
        object.__setattr__(self, "methods", MappingProxyType(methods))
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Experiment:
    """All folds of the forecasting experiment and the shared donor library."""

    traces: tuple[ForecastTrace, ...]
    excluded: tuple[Excluded, ...]
    library: tuple[Donor, ...]

    def __post_init__(self) -> None:
        if len({row.trace.inputs.key for row in self.traces}) != len(self.traces):
            raise ValueError("Duplicate test trace")
        ####
        if len({donor.inputs.key for donor in self.library}) != len(self.library):
            raise ValueError("Duplicate donor trace")
        ####
    ####
####


class _Export(TypedDict):
    traces: dict[str, dict[str, object]]
    excluded: list[dict[str, object]]
    library: dict[str, dict[str, object]]
####


def _method_row(result: Forecast) -> dict[str, object]:
    """Serialize the reviewed method variant and its SI values under the original JSON keys."""
    basis = result.basis
    values = dict(times_s=result.times_s, prediction_si=result.prediction_si)
    if isinstance(basis, Retrospective):
        return dict(**values, retrospective=True, **asdict(basis))
    ####
    if isinstance(basis, Selected):
        fields = dict(
            cutoff_s=basis.cutoff_s, code=basis.code, params=asdict(basis.params), prefix_rms=basis.prefix_rms,
            inner_last_s=basis.inner_last_s, training_last_s=basis.training_last_s, training_count=basis.training_count,
            trials={code: asdict(trial) for code, trial in basis.trials.items()},
        )
    elif isinstance(basis, Transfer):
        fields = dict(
            params=asdict(basis.params), pool=basis.pool, scale=basis.scale, white_factor=basis.white_factor,
            donors=dict(basis.donors), latest_donor_s=basis.latest_donor_s,
        )
    else:
        fields = asdict(basis)
    ####
    return {**fields, **values}
####


def export_experiment(data: Experiment) -> _Export:
    """Emit JSON keyed by device/sensor/axis with the original exclusions and donor coefficients."""
    traces = {}
    for fold in data.traces:
        row = asdict(fold.trace)
        row["methods"] = {name: _method_row(result) for name, result in fold.methods.items()}
        if fold.incomparable:
            row["incomparable"] = fold.incomparable
        ####
        traces[fold.trace.inputs.key] = row
    ####
    return _Export(
        traces=traces,
        excluded=[dict(device=r.device, sensor=r.sensor, axis=r.axis, reason=r.reason) if r.axis else
                  dict(device=r.device, sensor=r.sensor, reason=r.reason, source_sha256=r.source_sha256)
                  for r in data.excluded],
        library={d.inputs.key: asdict(d) for d in data.library},
    )
####
