"""Constrained, variance-additive identification on sampled Allan deviations."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, cast

import numpy as np

from examples.catalog.experiments import ou_variance
from imu_error_model import AxisConfig
from imu_error_model.config import AxisValue
from imu_error_model.processes import flicker_component_parameters
from research.allan.models.fit import rms

__all__ = ["Solution", "bank", "flicker", "minimize", "solve"]


class _Optimization(Protocol):
    """Fields read from SciPy's dynamic OptimizeResult."""

    success: bool
    message: str
    x: np.ndarray
    fun: np.ndarray
####


_Residual = Callable[[np.ndarray], np.ndarray]
class _LeastSquares(Protocol):
    """The subset of SciPy used by both fit criteria, with an analytical Jacobian."""

    def __call__(
        self, objective: _Residual, start: np.ndarray, jacobian: _Residual,
        bounds: tuple[float, float], /, **options: float,
    ) -> _Optimization: ...
####


def minimize(
    objective: _Residual, start: np.ndarray, jacobian: _Residual, bounds: tuple[float, float], **options: float,
) -> _Optimization:
    """Load the optional optimizer only when fitting. Saved comparisons require only NumPy."""
    from scipy.optimize import least_squares

    return cast(_LeastSquares, least_squares)(objective, start, jacobian, bounds, **options)
####


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class Solution:
    """One model on the supplied grid, in the same physical units as the input deviations.

    The scores are log10 RMS errors. A fit using all ordinates has no test score.
    Amplitudes are keyed only by fitted processes. F and G have rate units, R
    has rate per square root second and N has rate times square root second.
    The G correlation time is absent for other models. Edge flags a grid limit.
    Prediction has one row per input trace and one column per averaging time.
    """

    train: float
    test: float | None
    amplitudes: dict[str, float]
    time: float | None
    edge: bool
    prediction: np.ndarray
####


def bank(level: AxisValue, upper: float = 10000.0) -> AxisConfig:
    """Return a unit-compatible finite flicker bank between one second and upper seconds."""
    return AxisConfig(
        flicker_bias_std=level,
        flicker_min_correlation_time=1.0,
        flicker_max_correlation_time=upper,
        flicker_components=16,
    )
####


def flicker(tau: np.ndarray, upper: float = 10000.0) -> np.ndarray:
    """Return the Allan variance per unit squared flicker amplitude at each tau in seconds."""
    modes = flicker_component_parameters(bank(1.0, upper))
    return np.asarray(sum(ou_variance(tau, t, s) for t, s in zip(*modes, strict=True)))
####


def solve(
    tau: np.ndarray, white: np.ndarray, y: np.ndarray, training: np.ndarray, code: str, upper: float = 10000.0,
    *, weights: np.ndarray | None = None,
) -> Solution:
    """Positive amplitudes in source units. Profile GM time on a logarithmic grid.

    Columns align tau in seconds with the boolean training mask. Source traces
    are ordered, but pooled studies also use bin-then-axis order within a
    decade. Keep that weighting and the original order of the predictions.
    Each row pairs observed deviations with fixed variance. W retains that
    variance alone. Optional N replaces the fixed white input. Withheld
    points never determine the candidate grid, scaling or coefficients.
    """
    if tau.ndim != 1 or not np.isfinite(tau).all() or np.any(tau <= 0):
        raise ValueError("Expected finite positive averaging times")
    ####
    if training.dtype != bool or training.shape != tau.shape or not training.any():
        raise ValueError("Select at least one training time with a matching boolean mask")
    ####
    if y.ndim != 2 or not len(y) or white.shape != y.shape or y.shape[1] != len(tau):
        raise ValueError("Each trace needs one fixed variance and one deviation per time")
    ####
    if np.any(y <= 0) or not np.isfinite(y).all() or np.any(white < 0) or not np.isfinite(white).all():
        raise ValueError("Expected positive deviations and nonnegative fixed variances")
    ####
    if not code or (code != "W" and (set(code) - set("NFGR") or len(set(code)) != len(code))):
        raise ValueError("Use W alone or a combination of distinct N, F, G and R terms")
    ####
    if code == "W" and not np.all(white > 0):
        raise ValueError("A fixed-only model needs positive variances for log residuals")
    ####
    code = "" if code == "W" else code
    selected = tau[training]
    target = y[:, training]
    if "N" in code and np.any(white):
        raise ValueError("Cannot fit a second white coefficient over a fixed white input")
    ####
    # Optional relative precision on the log ordinates. Keep the frozen study unweighted.
    root: float | np.ndarray = 1.0
    if weights is not None:
        selected_weights = np.broadcast_to(weights, y.shape)[:, training]
        if np.any(selected_weights < 0):
            raise ValueError("Training weights cannot be negative")
        ####
        root = np.sqrt(selected_weights).ravel()
    ####
    if not np.isfinite(root).all() or not np.any(root):
        raise ValueError("Training weights must be finite, nonnegative and have positive sum")
    ####
    scale = np.median(target[:, -3:])
    shapes = {"F": flicker(tau, upper), "R": tau / 3, "N": 1 / tau}
    grid = np.geomspace(max(1.0, selected.min()), 10 * selected.max(), 25) if "G" in code else [None]
    best = None
    for time in grid:
        if time is not None:
            shapes["G"] = ou_variance(tau, time, 1.0)
        ####
        kernels = np.array([shapes[k] for k in code]).reshape(len(code), len(tau))
        # Scale each variance kernel to unit peak in the training window.
        if code:
            normal = scale / np.sqrt(kernels[:, training].max(axis=1))
            if "N" in code:
                # Fit N on the scale of the earliest observations. Using the
                # late-time scale here could unintentionally clip white noise.
                normal[code.index("N")] = np.median(target[:, :3] * np.sqrt(selected[:3]))
            ####
            basis = kernels[:, training] * normal[:, None] ** 2

            def objective(x: np.ndarray) -> np.ndarray:
                parts = np.exp(2 * x[:, None]) * basis
                total = white[:, training] + parts.sum(axis=0)
                return root * np.log(total / target**2).ravel() / 2
            ####

            def jac(x: np.ndarray) -> np.ndarray:
                parts = np.exp(2 * x[:, None]) * basis
                total = white[:, training] + parts.sum(axis=0)
                return ((parts[:, None, :] / total).reshape(len(code), -1) * root).T
            ####

            fit = minimize(objective, np.full(len(code), -0.5), jac, (-16.0, np.log(10.0)))
            if not fit.success:
                raise RuntimeError(fit.message)
            ####
            amps = normal * np.exp(fit.x)
        else:
            amps = np.empty(0)
        ####
        pred = np.sqrt(white + (amps**2 @ kernels))
        loss = rms(pred[:, training] / target)
        if weights is not None:
            errors = np.log10(pred[:, training] / target).ravel()
            loss = float(np.linalg.norm(errors * root) / np.linalg.norm(root))
        ####
        if best is None or loss < best.train:
            best = Solution(
                train=loss,
                test=rms(pred[:, ~training] / y[:, ~training]) if np.any(~training) else None,
                amplitudes=dict(zip(code, map(float, amps), strict=True)),
                time=None if time is None else float(time),
                edge=bool(time is not None and time in (grid[0], grid[-1])),
                prediction=pred,
            )
        ####
    ####
    if best is None:
        raise ValueError("Empty correlation grid")
    ####
    return best
####
