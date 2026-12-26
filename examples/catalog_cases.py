"""Evaluate optional profiles on the original figure coordinates used by the research tables."""

from bisect import bisect_left
from dataclasses import replace
from math import log10
from typing import Any

import numpy as np

from imu_error_model import AxisConfig
from imu_error_model.config import ImuConfig, ProfileDocument
from imu_error_model.processes import flicker_component_parameters
from imu_error_model.qualification import AxisTrace, LocalComparison, RunScenario, ShortNoiseCase

if __package__:
    from .catalog_allan import density_covariance
    from .catalog_experiments import ou_variance
else:
    from catalog_allan import density_covariance
    from catalog_experiments import ou_variance
####


def components(axis: AxisConfig, tau: np.ndarray) -> dict[str, np.ndarray]:
    """Independent Allan variances in SI. Keys W, F, R and G denote white, flicker, walk and drift.

    Arrays are indexed by axis and averaging time. Identical axis rows
    may be broadcast when one coefficient describes the whole triad.
    """
    terms = {"W": density_covariance(axis).diagonal()[:, None] / tau}
    if np.any(axis.flicker_bias_std):
        terms["F"] = np.asarray(sum(
            ou_variance(tau, t, s[:, None] if np.ndim(s) else s)
            for t, s in zip(*flicker_component_parameters(axis), strict=True)
        ))
    ####
    if np.any(axis.bias_random_walk_density):
        terms["R"] = np.broadcast_to(axis.bias_random_walk_density, (3,))[:, None] ** 2 * tau / 3
    ####
    if np.any(axis.bias_std):
        s = np.broadcast_to(axis.bias_std, (3,))[:, None]
        if axis.bias_correlation_time:
            terms["G"] = s**2 * ou_variance(tau, axis.bias_correlation_time, 1.0)
        else:
            terms["R"] = s**2 * tau / 3
        ####
    ####
    return terms
####


def prediction(config: ImuConfig | ProfileDocument, sensor: str, axis: str, times: tuple[float, ...]) -> tuple[float, ...]:
    """Compute continuous additive deviation in SI, respecting unnamed axes."""
    channel = config.gyroscope if sensor == "gyro" else config.accelerometer
    y = np.sqrt(sum(components(channel, np.asarray(times)).values()))
    if axis == "unspecified":
        if not np.all(y == y[0]):
            return ()
        ####
        return tuple(y[0])
    ####
    return tuple(y["XYZ".index(axis)])
####


def restrict(trace: AxisTrace, t: float, limits: tuple[float, float] | None) -> LocalComparison:
    """Require the query and both source neighbors inside the declared case limits."""
    local = trace.at(t)
    if limits and not all(limits[0] <= u <= limits[1] for u in (t, *local.times_s)):
        return LocalComparison("case_limit", local.times_s)
    ####
    return local
####


def change(trace: AxisTrace, other: AxisTrace, t: float, limits: tuple[float, float] | None) -> dict[str, Any]:
    """Net log changes from the observed endpoints of the preceding decade.

    Return the actual time span, three changes in decades, and the direction
    discernible after allowing for plot coordinates and any source intervals.
    """
    empty = dict(from_s=None, to_s=None, observed_change_decades=None, configured_change_decades=None,
                 case_change_decades=None, observed_direction=None)
    start, end = restrict(other, t / 10, limits), restrict(other, t, limits)
    if any(not p.observed_over_model or p.edge_sensitive for p in (start, end)) or not trace.predicted_si:
        return empty
    ####
    a, b = start.times_s[-1], end.times_s[0]
    i, j = bisect_left(trace.tau_s, a), bisect_left(trace.tau_s, b)
    if log10(b / a) < .5 - 1e-12 or any(i < k <= j for k in trace.gap_indices()):
        return empty
    ####
    if min(trace.predicted_si[i], trace.predicted_si[j]) <= 0:
        return empty
    ####
    delta = log10(trace.observed_si[j] / trace.observed_si[i])
    allowance = sum(
        max(trace.reading_allowance_decades, trace.edge_height_decades if u in trace.supplemental_s else 0.)
        for u in (a, b)
    )
    lower = upper = delta
    if trace.source_interval_si:
        first, last = trace.source_interval_si[i], trace.source_interval_si[j]
        lower = log10(last[0] / first[1])
        upper = log10(last[1] / first[0])
    ####
    direction = "up" if lower > allowance else "down" if upper < -allowance else "unresolved"
    return dict(from_s=a, to_s=b, observed_change_decades=delta,
                configured_change_decades=log10(trace.predicted_si[j] / trace.predicted_si[i]),
                case_change_decades=log10(other.predicted_si[j] / other.predicted_si[i]), observed_direction=direction)
####


def alternative(trace: AxisTrace, sensor: str, axis: str, case: RunScenario | ShortNoiseCase) -> tuple[AxisTrace, tuple[float, float] | None]:
    """Return the same observations under a separate model and its declared averaging window."""
    limits = (.1, 1.) if isinstance(case, ShortNoiseCase) else case.allan_window_s
    return replace(trace, predicted_si=prediction(case.document, sensor, axis, trace.tau_s)), limits
####


def readings(trace: AxisTrace, sensor: str, axis: str, case: RunScenario | ShortNoiseCase, times: tuple) -> dict:
    """Index local figure ratios, status and endpoint changes by requested averaging time in seconds."""
    other, limits = alternative(trace, sensor, axis, case)
    result = {}
    for t in times:
        if limits and not limits[0] <= t <= limits[1]:
            continue
        ####
        point = restrict(other, t, limits)
        if point.status in ("gap", "outside", "incomparable") or point.edge_sensitive:
            continue
        ####
        trend = change(trace, other, t, limits)
        result[str(t)] = dict(status=point.status, observed_over_model=point.observed_over_model,
                              trend=trend if trend["observed_direction"] in ("up", "down") else None)
    ####
    return result
####
