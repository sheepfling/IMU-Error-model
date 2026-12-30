"""Does changing just the bias diffusion coefficient reconcile a printed trace?

All times are Allan averaging seconds. This is an in-sample feasibility
test. It never writes a coefficient to a profile or an evidence record.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import sqrt

import numpy as np

from imu_error_model import AxisConfig
from imu_catalog.qualification import RunScenario
from imu_catalog.qualification.analytical import components
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.ingestion import Review
from .forecast import Experiment, Point
from .holdout import arrays

__all__ = ["WalkInterval", "audit", "interval"]


@dataclass(frozen=True, slots=True, kw_only=True)
class WalkInterval:
    """Constraints on the SI bias walk drive. A negative variance ceiling has no real upper drive."""

    rule: str
    q_si: float
    compatible: bool
    feasible: bool
    required_min_si: float
    allowed_max_si: float | None
    lower_at_s: float | None
    upper_at_s: float
    non_walk_already_high: bool
    readings: int
    first_s: float
    last_s: float
####


def interval(
    samples: tuple[Point, ...],
    base: np.ndarray,
    q: float,
    *,
    robust: bool,
    tolerance: float = 10**LOG_TOLERANCE,
    native_period_s: float | None = None,
) -> WalkInterval:
    """Intersect constraints on a single SI walk drive with all other variances fixed.

    'possible' gives every reading its most favorable value inside its
    interval. 'robust' requires all positions in the interval to pass.
    A negative upper bound on q² rejects even zero. Keep the limiting
    pair of source times to explain why any intersection is empty.
    """
    t, _ = arrays(samples)
    if not len(t) or t.shape != base.shape or not np.isfinite(base).all() or np.any(base < 0):
        raise ValueError("Supply the non-walk variance at each original time")
    ####
    sensitivity = components(AxisConfig(bias_random_walk_density=1.0), t)["R"][0]
    if native_period_s is not None:
        if native_period_s <= 0 or not np.isfinite(native_period_s):
            raise ValueError("Expected a positive sample period")
        ####
        m = t / native_period_s
        if np.any(m < 1) or not np.allclose(m, np.rint(m), rtol=0, atol=1e-8):
            raise ValueError("Averaging times must use whole sample counts")
        ####
        # Triangular innovation weights for adjacent post-update walk averages.
        sensitivity = native_period_s * (2 * m**2 + 1) / (6 * m)
    ####
    if not np.isfinite(q) or q < 0:
        raise ValueError("Expected a nonnegative finite walk drive")
    ####
    lower, upper = np.array([p.limits for p in samples]).T
    if robust:
        lower, upper = upper, lower
    ####
    if tolerance < 1 or not np.isfinite(tolerance):
        raise ValueError("Expected a multiplicative tolerance of at least one")
    ####
    minimum = ((lower / tolerance) ** 2 - base) / sensitivity
    maximum = ((upper * tolerance) ** 2 - base) / sensitivity
    i, j = int(minimum.argmax()), int(maximum.argmin())
    low = max(float(minimum[i]), 0.0)
    high = float(maximum[j])
    return WalkInterval(
        rule="robust" if robust else "possible",
        q_si=q,
        compatible=bool(low <= q**2 <= high),
        feasible=low <= high,
        required_min_si=sqrt(low),
        allowed_max_si=sqrt(high) if high >= 0 else None,
        lower_at_s=float(t[i]) if low > 0 else None,
        upper_at_s=float(t[j]),
        non_walk_already_high=high < 0,
        readings=len(t),
        first_s=float(t[0]),
        last_s=float(t[-1]),
    )
####




def audit(data: Experiment, checked: Review) -> list[dict]:
    """Return diagnostic intervals per source axis and each available model hypothesis."""
    rows = []
    for fold in data.traces:
        tr = fold.trace
        source = tr.inputs
        key = source.key
        record = checked.profiles[source.device, "nominal"]
        cases = {"configured": record.model.config}
        for role in record.comparison.growth_roles():
            case = record.comparison.opt_in[role]
            if not isinstance(case, RunScenario):
                raise ValueError("Expected a duration comparison")
            ####
            cases[role] = case.config
        ####
        samples = tr.points
        t, _ = arrays(samples)
        regions = {"all": t > 0, "late": t >= 7200}
        if tr.record_s is not None:
            regions["through_tenth"] = t <= tr.record_s / 10
            regions["beyond_tenth"] = t > tr.record_s / 10
        ####
        for label, cfg in cases.items():
            axis = cfg.gyroscope if source.sensor == "gyro" else cfg.accelerometer
            terms = components(axis, t)
            walk = terms.pop("R", np.zeros((3, len(t))))
            fixed = np.asarray(sum(terms.values()))
            if source.axis == "unspecified":
                if not (np.all(fixed == fixed[0]) and np.all(walk == walk[0])):
                    continue
                ####
                j = 0
            else:
                j = "XYZ".index(source.axis)
            ####
            q = float(
                np.broadcast_to(
                    axis.bias_std
                    if axis.bias_correlation_time is None and np.any(axis.bias_std)
                    else axis.bias_random_walk_density,
                    3,
                )[j]
            )
            np.testing.assert_allclose(walk[j], q * q * t / 3, rtol=1e-13, atol=0)
            for region, use in regions.items():
                if not use.any():
                    continue
                ####
                subset = tuple(p for p, keep in zip(samples, use, strict=True) if keep)
                for robust in (False, True):
                    rows.append(
                        dict(
                            key=key,
                            block=source.group,
                            source_sha256=source.source_sha256,
                            role=label,
                            region=region,
                            unit=tr.citation.unit_si + " per √s",
                            **asdict(interval(subset, fixed[j, use], q, robust=robust)),
                        )
                    )
                ####
            ####
        ####
    ####
    return rows
####
