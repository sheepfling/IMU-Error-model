"""Identify interior minima of configured Allan curves and optional scenarios."""

from collections.abc import Iterator

from dataclasses import dataclass
from typing import Final, Literal

import numpy as np

from examples.catalog.allan import predictions
from imu_catalog.qualification import RunScenario
from research.contracts import ModelQualification
from research.index import Sensor

__all__ = ["CurveShape", "curves"]

_SENSORS: Final[tuple[Sensor, Sensor]] = ("gyro", "accel")


@dataclass(frozen=True, slots=True, kw_only=True)
class CurveShape:
    """One analytical channel on its plotted interval, independent of physical evidence coverage."""

    device: str
    profile: str
    role: str
    sensor: Sensor
    axis: str
    processes: tuple[str, ...]
    shape: Literal["zero", "interior minimum", "decreasing", "increasing", "no interior minimum"]
    first_minimum_s: float | None
    minimum_count: int
    first_tau_s: float
    last_tau_s: float
    final_adev: float
    unit: str
    evidence: str
####


def curves(record: ModelQualification) -> Iterator[CurveShape]:
    """Yield one row per sensor axis and role. An endpoint alone cannot establish a minimum."""
    models = {"configured": (record.model.config, record.model.sample_period_s)}
    for role in record.comparison.growth_roles():
        option = record.comparison.opt_in[role]
        if isinstance(option, RunScenario):
            models[role] = option.config, option.document.sample_period_s
        ####
    ####
    for role, (config, dt) in models.items():
        # Use a common upper limit for the calculation, independent of the
        # availability of source readings and the website's projection switch.
        dev, _ = predictions(config, dt, window_s=(dt, 86400.))
        minima = dev.minima()
        for sensor in _SENSORS:
            for axis in "XYZ":
                channel = f"{sensor.capitalize()} {axis}"
                y = dev.values.get(channel)
                times = minima.get(channel, [])
                processes = [k for k in dev.components.get(channel, {}) if not k.startswith("Flicker ·")]
                if not y:
                    shape = "zero"
                elif times:
                    shape = "interior minimum"
                elif np.all(np.diff(y) < 0):
                    shape = "decreasing"
                elif np.all(np.diff(y) > 0):
                    shape = "increasing"
                else:
                    shape = "no interior minimum"
                ####
                yield CurveShape(
                    device=record.identity.device, profile=record.identity.profile, role=role, sensor=sensor, axis=axis,
                    processes=tuple(processes), shape=shape, first_minimum_s=times[0] if times else None,
                    minimum_count=len(times), first_tau_s=dev.tau[0], last_tau_s=dev.tau[-1],
                    final_adev=y[-1] if y else 0., unit="°/s" if sensor == "gyro" else "m/s²",
                    evidence=record.evidence.curves[sensor] if role == "configured" else "sensitivity only",
                )
            ####
        ####
    ####
####
