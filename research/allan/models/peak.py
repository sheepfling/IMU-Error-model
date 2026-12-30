"""Alternative for failed shape checks. Fit the worst multiplicative deviation on training bins."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

import numpy as np
from scipy.optimize import linprog

from imu_error_model import AxisConfig
from imu_catalog.qualification.analytical import ou_variance
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.adis_paths import configure
from research.allan.models.growth import flicker
from research.allan.models.sparse_figures import SparseData
from research.allan.models.trend_stress import bins


__all__ = ["PeakFit", "bounded", "select"]


@dataclass(frozen=True, slots=True, kw_only=True)
class PeakFit:
    """Minimum peak absolute log10 error and net late changes on the supplied training grid."""

    code: str
    train_peak: float
    train_change: float
    modeled_change: float
    amplitudes_si: Mapping[str, float]
####


def bounded(
    t: np.ndarray, y: np.ndarray, white: float, kernels: Mapping[str, np.ndarray], *, drive: float = 0.
) -> PeakFit:
    """Fit nonnegative variances. Return amplitudes by process and errors in log10 deviation.

    Given variance ratios r = fixed_ratio + B v, minimize z subject to
    1/z <= r <= z. Both constraints are convex on z >= 1. Scaling columns
    keeps the solver independent of the sensor's choice of SI units. A
    reported bias drive fixes K as well as N and excludes a second walk.
    """
    if (t.ndim != 1 or not t.size or y.shape != t.shape or not np.isfinite(t).all()
            or np.any(t <= 0) or np.any(np.diff(t) <= 0) or not np.isfinite(y).all() or np.any(y <= 0)
            or not np.isfinite(white) or white < 0):
        raise ValueError("Expected increasing times, positive observations and nonnegative white noise")
    ####
    if not kernels or any(
        values.shape != t.shape or not np.isfinite(values).all() or np.any(values < 0) or not values.any()
        for values in kernels.values()
    ):
        raise ValueError("Each variance contribution needs a finite nonnegative training column with positive scale")
    ####
    fixed = (white / y) ** 2 / t
    if drive:
        if not np.isfinite(drive) or drive < 0 or "R" in kernels:
            raise ValueError("A fixed bias drive must be nonnegative, finite and used only once")
        ####
        fixed += (drive / y) ** 2 * t / 3
    ####
    raw = np.column_stack(list(kernels.values())) / y[:, None] ** 2
    scale = raw.max(axis=0)
    basis = raw / scale

    # The tangent of 1/z is a global lower bound. Each LP bounds the
    # optimum from below, while the attained variance ratios bound it
    # from above. Stop only when the two agree, even on a nearly flat path.
    z = 1.
    for _ in range(16):
        rows = np.vstack((np.column_stack((basis, -np.ones(len(t)))),
                          np.column_stack((-basis, -np.full(len(t), 1 / z**2)))))
        result = linprog(np.r_[np.zeros(len(scale)), 1.], rows, np.r_[-fixed, fixed - 2 / z],
                         bounds=[(0, None)] * len(scale) + [(1, None)],
                         options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9})
        solution = result.x
        if not result.success or solution is None or not np.isfinite(solution).all():
            raise ValueError(f"Unresolved peak-error fit: {result.message}")
        ####
        z = solution[-1]
        ratio = fixed + basis @ solution[:-1]
        if ratio.min() > 0 and max(ratio.max(), 1 / ratio.min()) <= z + 1e-7:
            break
        ####
    else:
        raise ValueError("Unresolved multiplicative residual bound")
    ####
    variance = solution[:-1] / scale
    ratio = fixed + raw @ variance
    error = .5 * np.log10(ratio)
    peak = float(np.max(np.abs(error)))
    first = int(np.searchsorted(t, min(300., t[-1] / 10)))
    change = float(np.log10(y[-1] / y[first]))
    modeled = change + float(error[-1] - error[first])
    return PeakFit(code="".join(kernels), train_peak=peak, train_change=change, modeled_change=modeled,
                amplitudes_si=dict(zip(kernels, np.sqrt(variance).tolist(), strict=True)))
####


def select(paths: dict[str, SparseData], end: float, *, continuous_path: bool = False) -> tuple[AxisConfig, dict]:
    """Choose a shared GM time. Return the complete channel and training diagnostics by printed axis.

    Use original training samples only, including the final training point.
    A PDF stroke retains alternate coordinates to capture resolved bends between
    bin centers. Repeated vertices cannot gain weight in the peak objective.
    A sparse recording uses quarter decades and the final pair of readings. Require a
    resolved late rise before adding an unbounded walk in either case.
    """
    def trials(path: SparseData):
        use = (path.tau >= 1) & (path.tau <= end) & ~np.isin(path.tau, path.check_only)
        keep = bins(path.tau, use)
        occupied = keep.sum()
        if occupied < 6:
            raise ValueError("Insufficient calibration points")
        ####
        if continuous_path:
            keep = use.copy()
            keep[np.flatnonzero(use)[1::2]] = False
        else:
            keep[np.flatnonzero(use)[-2:]] = True
        ####
        keep[np.flatnonzero(use)[-1]] = True
        t, y = path.tau[keep], path.observed[keep]
        late = y[t >= min(300., t[-1] / 10)]
        rising = len(late) >= 3 and np.log10(min(late[-2:]) / min(late)) > 2 * path.allowance
        f = {"F": np.asarray(flicker(t))}
        walk = {"R": t / 3}
        options = [bounded(t, y, path.white, f)]
        if rising:
            options.append(bounded(t, y, path.white, f | walk))
        ####

        def fails(row: PeakFit) -> bool:
            direction = row.train_change
            return row.train_peak > LOG_TOLERANCE or (
                abs(direction) > 2 * path.allowance and direction * row.modeled_change <= 0
            )
        ####

        def at(time: float | None) -> tuple[dict, bool]:
            choices = options.copy()
            if time is not None:
                gm = {"G": ou_variance(t, time, 1.)}
                choices.append(bounded(t, y, path.white, f | gm))
                if rising and occupied >= 10:
                    choices.append(bounded(t, y, path.white, f | gm | walk))
                ####
            ####
            best = choices[0]
            for row in choices[1:]:
                # Prefer resolved shape and residuals. Otherwise require 20% per extra term.
                penalty = .8 ** (len(row.code) - len(best.code))
                if (fails(best) and not fails(row)) or (
                    fails(row) == fails(best) and row.train_peak < penalty * best.train_peak
                ):
                    best = row
                ####
            ####
            return dict(asdict(best), train_s=t.tolist(), rise_resolved=bool(rising),
                        training="alternate vertices" if continuous_path else "quarter decades"), fails(best)
        ####
        return at
    ####

    axes = {a: trials(p) for a, p in paths.items()}

    def shared(time: float | None) -> tuple[tuple[int, float], float | None, dict]:
        selected = {a: trial(time) for a, trial in axes.items()}
        score = sum(miss for _, miss in selected.values()), sum(row["train_peak"]**4 for row, _ in selected.values())
        return score, time, {a: row for a, (row, _) in selected.items()}
    ####
    _, time, rows = min((shared(t) for t in [None, *np.geomspace(1, end / 2, 33)]), key=lambda item: item[0])
    return configure(AxisConfig(), paths, time, {a: row["amplitudes_si"] for a, row in rows.items()}), rows
####
