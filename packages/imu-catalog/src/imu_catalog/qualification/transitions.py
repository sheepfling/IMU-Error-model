"""Native sample block propagation shared by qualification and simulation checks."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from typing import NamedTuple, TypedDict

import numpy as np

from imu_error_model.config import AxisConfig
from imu_error_model.processes import flicker_component_parameters, gauss_markov_parameters


__all__ = [
    "NativeMoments", "NativeWindow", "ProcessMoments", "density_covariance", "native_moments", "native_window",
    "process_moments", "processes", "transition",
]


class ProcessMoments(NamedTuple):
    """One process's state loading, joint innovation covariance and unit variance vector.

    Vector order is Allan variance, first integral variance, then double integral variance.
    """

    loading: np.ndarray
    covariance: np.ndarray
    variance: tuple[float, float, float]
####


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class NativeMoments:
    """SI quantities for a native window, with XYZ columns and one variance matrix per active term.

    Rows are Allan and first integral, with double integral included in the ensemble calculation.
    Arrays belong to this calculation. Compare their entries with numerical tolerances.
    """

    tau_s: float
    native_samples: int
    variance: Mapping[str, np.ndarray]
    sigma: np.ndarray

    @property
    def allan_deviation(self) -> np.ndarray:
        """Return XYZ rate or acceleration deviations in SI units."""
        return self.sigma[0]
    ####

    @property
    def integral_sigma(self) -> np.ndarray:
        """Return XYZ angle or velocity spread in radians or metres per second."""
        return self.sigma[1]
    ####
####


class NativeWindow(TypedDict):
    """Exported analytical window. Each variance or sigma matrix has Allan and integral XYZ rows."""

    tau_s: float
    native_samples: int
    variance: dict[str, list[list[float]]]
    sigma: list[list[float]]
####


@lru_cache(maxsize=4096)
def transition(dt: float, count: int, time: float | None) -> tuple[np.ndarray, np.ndarray]:
    """Joint endpoint, integral and double integral for one unit-strength process.

    Zero time means independent white rate samples, None a free walk.
    Integrate each post-update sample as a constant rate over its interval.
    """
    if count < 1:
        raise ValueError("Empty interval")
    ####
    phi, q = (0.0, 1 / dt) if time == 0 else gauss_markov_parameters(1.0, time, dt)
    step = np.array([[phi, 0, 0], [dt * phi, 1, 0], [dt**2 * phi / 2, dt, 1]])
    gain = np.array([1.0, dt, dt**2 / 2])
    noise = np.outer(gain, gain) * q
    a, cov = np.eye(3), np.zeros((3, 3))
    while count:
        if count & 1:
            a, cov = step @ a, step @ cov @ step.T + noise
        ####
        count //= 2
        step, noise = step @ step, step @ noise @ step.T + noise
    ####
    return a, cov
####




def density_covariance(axis: AxisConfig) -> np.ndarray:
    return (
        np.asarray(axis.noise_covariance)
        if axis.noise_covariance is not None
        else np.eye(3) * axis.white_noise_density**2
    )
####




def processes(axis: AxisConfig) -> Iterator[tuple[str, float | None, np.ndarray]]:
    """Yield process name, time in seconds and spatial covariance in model order.

    White noise uses zero time, an unbounded walk uses None and each finite-band term
    has its own positive time. Repeated process names contribute independent variances.
    """
    white = density_covariance(axis)
    if white.any():
        yield "white", 0.0, white
    ####
    if np.any(axis.bias_std):
        yield (
            "drift" if axis.bias_correlation_time else "walk",
            axis.bias_correlation_time,
            np.diag(np.broadcast_to(axis.bias_std, 3) ** 2),
        )
    ####
    if np.any(axis.bias_random_walk_density):
        yield "walk", None, np.diag(np.broadcast_to(axis.bias_random_walk_density, 3) ** 2)
    ####
    for t, s in zip(*flicker_component_parameters(axis), strict=True):
        yield "flicker", float(t), np.eye(3) * s**2
    ####
####




def process_moments(dt: float, count: int, time: float | None) -> ProcessMoments:
    """Return state loading, innovation covariance and unit Allan, integral and double-integral variances."""
    tau = dt * count
    a, q = transition(dt, count, time)
    # The OU state starts in stationarity. A walk starts at zero and its
    # starting level cancels between adjacent windows.
    col = a[:, 0]
    p = q + float(bool(time)) * np.outer(col, col)
    delta = col[1] * np.array([1.0, 0.0, 0.0]) - np.array([0.0, 1.0, 0.0])
    avar = (delta @ p @ delta + q[1, 1]) / (2 * tau**2)
    return ProcessMoments(col, q, (avar, p[1, 1], p[2, 2]))
####




def native_moments(axis: AxisConfig, dt: float, count: int) -> NativeMoments:
    """Analytical rows 0 (Allan) and 1 (first integral) of horizon.window, in SI.

    A run-level offset cancels in adjacent averages but persists through
    the integral. Omit all simulation fields when no reports are present.
    """
    if count < 1 or not isfinite(dt) or dt <= 0:
        raise ValueError("A native window needs positive sample count and finite positive sample period")
    ####
    tau = dt * count
    startup = np.broadcast_to(axis.turn_on_bias_std, 3)
    components = {"startup": np.outer([0.0, tau**2], startup**2)}
    for key, time, spatial in processes(axis):
        moments = process_moments(dt, count, time).variance
        components.setdefault(key, np.zeros((2, 3)))[:] += np.outer(moments[:2], np.diag(spatial))
    ####
    return NativeMoments(tau_s=tau, native_samples=count, variance=components, sigma=np.sqrt(sum(components.values())))
####


def native_window(axis: AxisConfig, dt: float, count: int) -> NativeWindow:
    """Export native SI moments for existing consumers, with Allan and integral rows in XYZ order."""
    result = native_moments(axis, dt, count)
    return NativeWindow(
        tau_s=result.tau_s, native_samples=result.native_samples,
        variance={key: value.tolist() for key, value in result.variance.items()}, sigma=result.sigma.tolist(),
    )
####
