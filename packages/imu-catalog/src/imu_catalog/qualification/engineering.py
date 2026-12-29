"""Pair reviewed slow-error hypotheses with the unchanged catalog control."""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from ..catalogs import Catalog, catalog
from imu_error_model.config import AxisConfig, AxisValue, ImuConfig
from .growth import growth_case
from .scenarios import RunScenario, StressCase, run_scenario, stress_case
from .walk import walk_axes, walk_case


@dataclass(frozen=True)
class EngineeringRun:
    """One run of a comparison. Keep the source case with its runnable configuration."""

    role: Literal["study", "proxy", "sensitivity", "control"]
    config: ImuConfig
    case: RunScenario | None
    startup_adjusted: bool
    physical_run_limit_s: None = None
####


def engineering_role(
    case: RunScenario, intervals: dict[str, list[tuple[float, float]]]
) -> Literal["study", "proxy", "sensitivity"]:
    """Describe evidence without selecting on the size of the prediction."""
    if case.kind == "reported":
        return "study"
    ####
    if case.kind == "experimental" and all(
        any(lo <= 7200 <= hi for lo, hi in intervals.get(sensor, [])) for sensor in ("gyro", "accel")
    ):
        # Both sensors passed the local 7200 s Allan check.
        # This is a reason to test the fit, not a duration qualification.
        return "study"
    ####
    if case.kind == "family" and all(
        np.any(channel.bias_random_walk_density) for channel in (case.document.gyroscope, case.document.accelerometer)
    ):
        # Only the reviewed Luong diffusion transfer. HG1930 has conflicting results.
        return "proxy"
    ####
    return "sensitivity"
####


def with_startup(
    base: ImuConfig,
    case: RunScenario | None = None,
    *,
    gyro_rad_s: AxisValue | None = None,
    accel_m_s2: AxisValue | None = None,
) -> ImuConfig:
    """Replace only the original independent turn-on spread, leaving slow dynamics intact.

    None retains the configured spread. Zero isolates the idealized case of a
    perfectly known turn-on offset. An actual calibration can also affect slow
    states and measurement noise, which this intervention does not simulate.
    """
    cfg = case.config if case else base
    if gyro_rad_s is None and accel_m_s2 is None:
        return cfg
    ####

    def adjust(original: AxisConfig, channel: AxisConfig, residual: AxisValue | None) -> AxisConfig:
        """Validate a requested startup spread separately from retained slow bias."""
        if residual is None:
            return channel
        ####
        # Reject invalid inputs before hypot can hide a negative residual.
        startup = AxisConfig(turn_on_bias_std=residual).turn_on_bias_std
        if case and case.kind == "slow_walk":
            # The slowest flicker mode now keeps its initial draw.
            if np.any(original.turn_on_bias_std):
                raise ValueError("Expected no independent startup draw")
            ####
            spread = np.hypot(startup, channel.turn_on_bias_std)
        elif case and (case.kind in {"persistence", "family_stress", "drift_stress", "stress"}
                     or (case.kind == "walk_stress" and "family_stress" in case.document.metadata.tags)):
            # These cases store a frozen initial GM draw in the turn-on field.
            # Retain its variance, even when the original startup draw is known.
            initial = np.asarray(original.bias_std)
            combined = np.hypot(original.turn_on_bias_std, initial)
            if original.bias_correlation_time is None or not np.allclose(
                channel.turn_on_bias_std, combined, rtol=1e-12, atol=0
            ):
                raise ValueError("Unrecognized allocation of initial drift")
            ####
            spread = np.hypot(startup, initial)
        elif not np.array_equal(channel.turn_on_bias_std, original.turn_on_bias_std):
            raise ValueError("Review changed turn-on assumptions before adjusting startup")
        else:
            return channel.model_copy(update={"turn_on_bias_std": startup})
        ####
        combined_startup = AxisConfig(turn_on_bias_std=spread.tolist()).turn_on_bias_std
        return channel.model_copy(update={"turn_on_bias_std": combined_startup})
    ####

    return cfg.model_copy(
        update={
            "gyroscope": adjust(base.gyroscope, cfg.gyroscope, gyro_rad_s),
            "accelerometer": adjust(base.accelerometer, cfg.accelerometer, accel_m_s2),
        }
    )
####


@dataclass(frozen=True)
class RunOptions:
    """Keep source case identity and order identical in Python, intake and the static catalog."""

    run_scenario: RunScenario | None
    stress_case: StressCase | None
    growth_case: RunScenario | None
    walk_case: RunScenario | None

    def choices(self) -> tuple[RunScenario, ...]:
        return tuple(case for case in (self.run_scenario,self.stress_case,self.growth_case,self.walk_case) if case is not None)
    ####
####


def run_options(device: str, profile: str, *, index: Catalog = catalog) -> RunOptions:
    """Return only the explicit, reviewed alternatives for the requested offering."""
    return RunOptions(
        run_scenario(device,profile,index=index),stress_case(device,profile,index=index),
        growth_case(device,profile,index=index),walk_case(device,profile,index=index)
    )
####


def growth_comparison(case: RunScenario) -> bool:
    """Test for one complete six-axis walk sensitivity through the day-long example grid."""
    return bool(case.allan_window_s is None
                and case.source.strip() and case.warning.strip()
                and all(case.comparison_at(h * 3600) for h in (2, 4, 8, 12, 24))
                and all(walk_axes(axis).all() for axis in (case.document.gyroscope, case.document.accelerometer)))
####
