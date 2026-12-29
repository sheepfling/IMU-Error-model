"""Opt-in stationary experiments for independent measurement implementations."""

from collections.abc import Callable
from typing import Protocol

import numpy as np
from pydantic import Field

from imu_error_model import ImuModelProtocol, ImuOutput
from imu_error_model.analysis import analyze_rates
from imu_error_model.config import ProfileSource

from .quantities import Specification

__all__ = ["Measurement", "StationaryStudy", "StationaryResult", "MeasurementFactory", "stationary_study"]


class MeasurementFactory(Protocol):
    """A constructor for one fresh trajectory, with its own internal configuration."""

    def __call__(self) -> ImuModelProtocol: ...
####


class StationaryStudy(Specification):
    """Request a build-time trial. The implementation must emit unscaled SI increments."""

    sample_period_s: float = Field(gt=0)
    seed: int = Field(ge=0, strict=True)
####


class Measurement(Specification):
    """An explicit reference to an installed measurement entry point. No profile document is required."""

    plugin: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    description: str = Field(pattern=r"\S")
    revision: str = Field(pattern=r"\S")
    grade: str = ""
    active: bool = True
    tags: tuple[str, ...] = ()
    sources: tuple[ProfileSource, ...] = ()
    study: StationaryStudy | None = None
####


class StationaryResult(Specification):
    """Reduced overlapping Allan statistics. Rows follow tau and columns are X, Y, Z."""

    sample_period_s: float
    samples: int
    tau_s: tuple[float, ...]
    pairs: tuple[int, ...]
    acceleration_m_s2: tuple[tuple[float, float, float], ...]
    angular_rate_rad_s: tuple[tuple[float, float, float], ...]
####


def stationary_study(factory: MeasurementFactory, *, sample_period_s: float, samples: int,
                     decode: Callable[[ImuOutput], ImuOutput] | None = None) -> StationaryResult:
    """Run one stationary SI realization and retain only averaging times with at least ten blocks.

    A factory may bind a generator, vendor settings or a private calibration. Initial zero
    increments establish the baseline and never enter the rate series. Both input signals
    remain constant, so this measures within-run variation, excluding fixed offsets.
    Supply decode for encoded increments. It must return unscaled SI increments.
    """
    if not isinstance(samples, int) or samples < 10 or not np.isfinite(sample_period_s) or sample_period_s <= 0:
        raise ValueError("Require a positive finite sampling period and at least ten intervals")
    ####
    model = factory()
    model.reset()
    rates = np.empty((samples, 6))
    start = 0.
    for i in range(samples + 1):
        end = i * sample_period_s
        sample = model.measure(timestamp=end, velocity_without_gravity=np.zeros(3),
                               orientation_world_from_body=np.eye(3), temperature_celsius=None)
        if (not isinstance(sample, ImuOutput) or not np.isfinite(end)
                or (sample.start_time, sample.end_time) != (start, end) or sample.temperature_celsius is not None):
            raise ValueError(f"Incorrect stationary measurement interval at sample {i}")
        ####
        for vector in (sample.delta_v, sample.delta_theta):
            if (not isinstance(vector, np.ndarray) or vector.shape != (3,) or vector.dtype.kind not in "iuf"
                    or not np.isfinite(vector).all() or (i == 0 and vector.any())):
                raise ValueError(f"Invalid stationary increments at sample {i}")
            ####
        ####
        if i:
            if decode is not None:
                sample = decode(sample)
            ####
            rates[i - 1, :3] = sample.acceleration
            rates[i - 1, 3:] = sample.angular_rate
        ####
        start = end
    ####
    sizes = np.unique(np.rint(np.geomspace(1, samples // 10, 32)).astype(int))
    stats = analyze_rates(rates, sample_period_s, sizes, overlapping=True)
    deviation = stats.allan_deviation
    return StationaryResult.model_validate({
        "sample_period_s": sample_period_s, "samples": samples, "tau_s": stats.tau_s.tolist(),
        "pairs": stats.pair_count.tolist(), "acceleration_m_s2": deviation[:, :3].tolist(),
        "angular_rate_rad_s": deviation[:, 3:].tolist(),
    })
####
