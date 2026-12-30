"""Two-hour omitted-walk stress test for reviewed gaps. Never a hardware fit."""

from dataclasses import dataclass
from typing import Final

import numpy as np

from ..catalogs import Catalog, catalog
from imu_error_model.config import AxisConfig
from .scenarios import XYZ, RunScenario, run_scenario, stress_case
from .transitions import native_moments, transition

__all__ = ["walk_axes", "walk_case"]

# Explicit selections only. Never transfer a case by brand or part-number similarity.
_FROM_RUN: Final = {
    "ADIS16470",
    "ADIS16500",
    "ADIS16505-2",
    "ADIS16507-3",
    "ADIS16575-2",
    "ADIS16576-2",
    "ADIS16576-3",
    "ADIS16577-2",
    "ADIS16577-3",
    "sbg_pulse_20",
    "sbg_pulse_80",
    "sbg_pulse_80_oem",
}
_FROM_STRESS: Final = {
    "hg1700ag58",
    "hg1700ag59",
    "hg1700ag60",
    "hg1700ag61",
    "hg1700ag71",
    "ADIS16475-1",
    "ADIS16475-3",
    "ADIS16477-1",
    "ADIS16477-2",
    "ADIS16477-3",
    "bmi085",
    "bmi088",
    "intel_realsense_l515",
    "iphone_4",
    "sbg_pulse_40_v2",
    "xsens_mti_630",
}


def walk_axes(axis: AxisConfig) -> np.ndarray:
    """XYZ mask of nonzero independent or legacy random-walk driving terms."""
    legacy = axis.bias_std if axis.bias_correlation_time is None else 0.0
    return (np.broadcast_to(np.asarray(axis.bias_random_walk_density), 3) > 0) | (np.asarray(legacy) > 0)
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Walk:
    """A triad plus the independent drive added to each of its uncovered axes."""

    axis: AxisConfig
    addition: XYZ

    @property
    def affected(self) -> str:
        """Return affected axis letters in XYZ order, or an empty string if unchanged."""
        return "".join(key for key, value in zip("XYZ", self.addition, strict=True) if value)
    ####

    def integral(self, before: XYZ, sigma: float) -> XYZ:
        """Add the walk's integral variance, retaining prior spreads on covered axes."""
        x, y, z = np.hypot(before, np.asarray(self.addition) * sigma)
        return float(x), float(y), float(z)
    ####
####


def _add_missing(axis: AxisConfig, dt: float, anchor: int) -> _Walk:
    """Add walk only where absent, matching the parent Allan variance at anchor samples."""
    missing = ~walk_axes(axis)
    if not missing.any():
        return _Walk(axis=axis, addition=(0., 0., 0.))
    ####
    if axis.bias_correlation_time is None and np.any(axis.bias_std):
        raise ValueError("A legacy walk cannot also have an independent drive")
    ####
    unit = dt * (2 * anchor**2 + 1) / (6 * anchor)
    sigma = native_moments(axis, dt, anchor).allan_deviation
    addition = np.where(missing, sigma / np.sqrt(unit), 0.0)
    if not (np.isfinite(addition).all() and np.all(addition[missing] > 0)):
        raise ValueError("Missing positive anchor for omitted walk")
    ####
    x, y, z = addition
    density = tuple(float(value) for value in np.hypot(axis.bias_random_walk_density, addition))
    adjusted = axis.model_copy(update={"bias_random_walk_density": density})
    return _Walk(axis=adjusted, addition=(float(x), float(y), float(z)))
####


def walk_case(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> RunScenario | None:
    """Test an independent missing process at a declared crossover on uncovered axes.

    Use the parent's native-grid Allan variance, including any colored processes.
    An equal contribution at two hours is an engineering perturbation only.
    """
    name = index[device].name
    if profile != "nominal" or name not in _FROM_RUN | _FROM_STRESS:
        return None
    ####
    parent = (run_scenario if name in _FROM_RUN else stress_case)(device, profile, index=index)
    if parent is None:
        return None
    ####
    if parent.allan_window_s or parent.comparison_at(86400) is None:
        raise ValueError("Cannot extend a bounded comparison")
    ####
    doc = parent.document
    dt = doc.sample_period_s
    anchor = round(7200 / dt)
    gyro = _add_missing(doc.gyroscope, dt, anchor)
    accel = _add_missing(doc.accelerometer, dt, anchor)
    affected = [
        f"{sensor} {channel.affected}" for sensor, channel in (("gyro", gyro), ("accel", accel)) if channel.affected
    ]
    if not affected:
        raise ValueError("Redundant walk comparison")
    ####
    examples = []
    for row in parent.examples:
        _, cov = transition(dt, round(row.seconds / dt), None)
        sigma = float(np.sqrt(cov[1, 1]))
        examples.append(row.with_projection(
            gyro_rad=gyro.integral(row.scenario_gyro_rad, sigma),
            accel_m_s=accel.integral(row.scenario_accel_m_s, sigma),
        ))
    ####
    label = "2 h crossover · " + ", ".join(affected)
    title = f"{name}/{profile} · {label}"
    metadata = doc.metadata.model_copy(update={
        "revision": title + " · v1",
        "tags": (*doc.metadata.tags, "walk_stress"),
    })
    document = doc.model_copy(update={
        "model_name": title + " · hypothetical",
        "metadata": metadata,
        "gyroscope": gyro.axis,
        "accelerometer": accel.axis,
    })
    warning = (
        "Hypothetical independent walk on the listed axes. At 2 h averaging time its Allan variance "
        "equals the parent model’s. This crossover is a test setting, with no measured likelihood or bound. "
        "Parent limitations follow. " + parent.warning
    )
    if parent.kind == "family_stress" and index[device].identity.family == "hg1700":
        if affected != ["gyro XYZ"]:
            raise ValueError("Review the HG1700 study axes before describing its additional walk")
        ####
        warning = (
            "The model keeps the initial bias and borrows only the acceleration walk from Hou’s "
            "two-hour, 100 Hz study of an unidentified grade. It underpredicts some readings in Yi’s "
            "separate study. The added gyro walk is hypothetical. Its Allan variance equals the parent "
            "gyro variance at 2 h by construction. Neither study validates that crossover or a run duration."
        )
    ####
    # A modified fit is a new sensitivity case. The parent owns the measured traces.
    return RunScenario(
        device=parent.device,
        profile=parent.profile,
        base_sha256=parent.base_sha256,
        kind="walk_stress",
        changes_white_input=parent.changes_white_input,
        label=label,
        source=f"Parent comparison · {parent.label} · {parent.source}",
        warning=warning,
        document=document,
        examples=tuple(examples),
    )
####
