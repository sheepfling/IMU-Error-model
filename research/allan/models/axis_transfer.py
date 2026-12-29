"""Retrospective, axis-resolved screen of the paired fits withheld by long-fit-v1."""

from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import JsonValue, NonNegativeFloat, PositiveFloat

from research.records import Record

from imu_catalog.qualification import AxisTrace, figure_comparison, load_ledger, profile_scope
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.fit import rms
from research.allan.models.solver import solve

__all__ = ["review", "screens"]


class _Forecast(Record):
    """Log10 residuals from alternating samples and a separately fitted early prefix."""

    amplitudes_si: dict[str, NonNegativeFloat]
    prefix_amplitudes_si: dict[str, NonNegativeFloat]
    alternating: NonNegativeFloat
    last_quarter: NonNegativeFloat
    late: NonNegativeFloat
    supplemental_max: NonNegativeFloat | None
    change_log10: float
####


class _Check(Record):
    """One retrospective split, distinct from a forward prediction."""

    max_error: NonNegativeFloat
    worst_s: PositiveFloat
    rms: NonNegativeFloat
    change: float
    inner_change: float
    amplitudes_si: dict[str, NonNegativeFloat]
####


class _Trial(Record):
    checks: dict[str, _Check]
    failures: tuple[str, ...]
####


class _Replay(Record):
    model: str
    failures: tuple[str, ...]
    max_error: NonNegativeFloat
    sensitive: bool
    change: float
    rise: float
    first_s: PositiveFloat
    last_s: PositiveFloat
    models: dict[str, _Trial]
####


class _Axis(Record):
    """Preserve the exact allocation of observed averaging times to each screen."""

    model: str
    models: dict[str, _Forecast]
    failures: tuple[str, ...]
    change_log10: float
    reading_allowance: NonNegativeFloat
    sensitive: bool
    first_s: PositiveFloat
    last_s: PositiveFloat
    late_s: tuple[PositiveFloat, PositiveFloat]
    train_s: tuple[PositiveFloat, ...]
    validation_s: tuple[PositiveFloat, ...]
    prefix_s: tuple[PositiveFloat, ...]
    tail_s: tuple[PositiveFloat, ...]
    supplemental_s: tuple[PositiveFloat, ...]
    replay: _Replay | None = None
####


class _Panel(Record):
    title: str
    source: str
    sha256: str
    shared_devices: tuple[str, ...]
    condition: str
    axes: dict[str, _Axis]
####


class _BandChoice(Record):
    model: str
    failures: tuple[str, ...]
####


class _Band(Record):
    passes: bool
    axes: dict[str, _BandChoice]
####


class _Screen(Record):
    panels: dict[Literal["gyro", "accel"], _Panel]
    passes: bool
    reading_sensitive: bool
    replay_passes: bool | None = None
    replay_sensitive: bool | None = None
    band_checks: dict[str, _Band] | None = None
####


def compare_axis(trace: AxisTrace, upper: float) -> _Axis:
    """Use only the original grid for fitting. Keep later digitizations for separate checks."""
    t = np.asarray(trace.tau_s)
    observed = np.asarray([trace.observed_si])
    original = ~np.isin(t, trace.supplemental_s)
    indices = np.cumsum(original)
    alternating = original & (indices % 2 == 1)
    prefix = original & (indices <= int(0.75 * original.sum()))
    late = original & (t >= 300) & (t <= 7200)
    if original.sum() < 8 or late.sum() < 3:
        raise ValueError("Too few original or late readings")
    ####
    white = np.square([trace.predicted_si])
    first, last = np.flatnonzero(late)[[0, -1]]
    allowance = trace.reading_allowance_decades
    change = float(np.log10(observed[0, last] / observed[0, first]))
    models = {}
    for code in ("W", "F", "FR"):
        fit = solve(t, white, observed, alternating, code, upper)
        cut = solve(t, white, observed, prefix, code, upper)
        pred = fit.prediction
        ratios = pred / observed
        supplemental = np.abs(np.log10(ratios[0, ~original]))
        models[code] = _Forecast(
            amplitudes_si=fit.amplitudes, prefix_amplitudes_si=cut.amplitudes,
            alternating=rms(ratios[:, original & ~alternating]),
            last_quarter=rms((cut.prediction / observed)[:, original & ~prefix]),
            late=rms(ratios[:, late]),
            supplemental_max=float(supplemental.max()) if supplemental.size else None,
            change_log10=float(np.log10(pred[0, last] / pred[0, first])),
        )
    ####
    base, level, walk = (models[key] for key in ("W", "F", "FR"))
    # A rising endpoint alone does not justify unbounded growth.
    choose_walk = (change > 2 * allowance and walk.change_log10 > 0
                   and walk.alternating < 0.8 * level.alternating
                   and walk.last_quarter < level.last_quarter)
    choice = "FR" if choose_walk else "F"
    result = models[choice]
    failures = []
    if result.alternating >= min(LOG_TOLERANCE, 0.8 * base.alternating):
        failures.append("alternating points")
    ####
    if result.last_quarter > LOG_TOLERANCE:
        failures.append("last quarter")
    ####
    if result.late > LOG_TOLERANCE or result.late >= base.late:
        failures.append("late residual")
    ####
    if result.supplemental_max is not None and result.supplemental_max > LOG_TOLERANCE:
        failures.append("extra readings")
    ####
    if abs(change) > 2 * allowance and result.change_log10 * change <= 0:
        failures.append("late direction")
    ####
    scores = [result.alternating, result.last_quarter, result.late, result.supplemental_max or 0.]
    return _Axis(model=choice, models=models, failures=tuple(failures), change_log10=change,
                reading_allowance=allowance, sensitive=max(scores) + allowance > LOG_TOLERANCE,
                first_s=float(t[original][0]), last_s=float(t[original][-1]),
                late_s=(float(t[first]), float(t[last])), train_s=t[alternating].tolist(),
                validation_s=t[original & ~alternating].tolist(), prefix_s=t[prefix].tolist(),
                tail_s=t[original & ~prefix].tolist(), supplemental_s=t[~original].tolist())
####


def _screen(upper: float) -> dict[str, _Screen]:
    """Keep all decisions, including failed devices. No entry changes a qualification."""
    results = {}
    for row in load_ledger().reviews:
        if row.decision != "withheld":
            continue
        ####
        scope = profile_scope(row.device, row.profile)
        if row.profile != "nominal" or any(x.terms != ("white",) for x in (scope.gyro, scope.accel)):
            raise ValueError("Expected a white-only baseline for the withheld figure")
        ####
        panels = {}
        for sensor in ("gyro", "accel"):
            figure = figure_comparison(row.device, sensor=sensor)
            if not figure or figure.provisional or set(figure.axes) != set("XYZ"):
                raise ValueError("Expected primary XYZ traces")
            ####
            axes = {axis: compare_axis(figure.axes[axis], upper) for axis in "XYZ"}
            panels[sensor] = _Panel(title=figure.title, source=figure.url, sha256=figure.source_sha256,
                                  shared_devices=figure.shared_devices, condition=figure.condition, axes=axes)
        ####
        rows = [a for p in panels.values() for a in p.axes.values()]
        results[row.device] = _Screen(panels=panels, passes=all(not a.failures for a in rows),
                                   reading_sensitive=any(a.sensitive for a in rows))
    ####
    return results
####


def screens() -> dict[str, _Screen]:
    """Map devices to primary decisions and sensitivity checks. Only 10,000 s decides eligibility."""
    default = _screen(10000.)
    alternatives = {str(limit): _screen(limit) for limit in (1000, 100000)}
    rows = {}
    for device, result in default.items():
        if not result.passes:
            result = replay_screen(device, result)
        ####
        bands = {
            upper: _Band(
                passes=screen[device].passes,
                axes={
                    key + " " + axis: _BandChoice(model=fit.model, failures=fit.failures)
                    for key, panel in screen[device].panels.items() for axis, fit in panel.axes.items()
                },
            )
            for upper, screen in alternatives.items()
        }
        rows[device] = result.model_copy(update={"band_checks": bands})
    ####
    return rows
####


def review() -> dict[str, dict[str, JsonValue]]:
    """Export the per-device screen before adding window and simulation diagnostics."""
    return {name: row.model_dump(mode="json", exclude_unset=True) for name, row in screens().items()}
####


def replay_axis(trace: AxisTrace, original: _Axis) -> _Replay:
    """Screen reproduction of the sampled curve separately from prediction of later points.

    Only amplitudes are fitted on each split. Model selection uses the whole
    figure, so even the withheld errors are retrospective diagnostics.
    """
    t = np.asarray(trace.tau_s)
    y = np.asarray([trace.observed_si])
    white = np.square([trace.predicted_si])
    primary = ~np.isin(t, trace.supplemental_s)
    late = np.flatnonzero(t >= original.late_s[0])
    first, last = late[0], late[-1]
    floor = float(np.min(y[0, late]))
    allowance = trace.reading_allowance_decades
    rise = float(np.log10(y[0, last] / floor))
    change = float(np.log10(y[0, last] / y[0, first]))
    # Avoid using a single high final point to add a walk.
    rising = rise > 2 * allowance and y[0, last-1] > floor and change > 0
    models = {}
    for code in ("F", "FR"):
        checks = {}
        for split, mask in (
            ("train_s", np.isin(t, original.train_s)), ("validation_s", np.isin(t, original.validation_s)), ("both", primary)
        ):
            fit = solve(t, white, y, mask, code)
            pred = fit.prediction[0]
            error = np.abs(np.log10(pred / y[0]))
            selected = np.ones(t.size, bool) if split == "both" else ~mask
            worst = np.flatnonzero(selected)[error[selected].argmax()]
            checks[split] = _Check(
                max_error=float(error[worst]), worst_s=float(t[worst]),
                rms=rms(pred[selected] / y[0, selected]),
                change=float(np.log10(pred[last] / pred[first])),
                inner_change=float(np.log10(pred[t == original.late_s[1]][0] / pred[first])),
                amplitudes_si=fit.amplitudes,
            )
        ####
        failures = []
        if max(x.max_error for x in checks.values()) > LOG_TOLERANCE:
            failures.append("point error")
        ####
        for delta, field, changes in (
            (original.change_log10, "inner_change", [check.inner_change for check in checks.values()]),
            (change, "change", [check.change for check in checks.values()]),
        ):
            if abs(delta) > 2 * allowance and any(value * delta <= 0 for value in changes):
                failures.append(field + " direction")
            ####
        ####
        if code == "FR" and not rising:
            failures.append("insufficient rise")
        ####
        models[code] = _Trial(checks=checks, failures=tuple(failures))
    ####
    choice = "F" if not models["F"].failures or not rising else "FR"
    best = models[choice]
    worst = max(x.max_error for x in best.checks.values())
    return _Replay(model=choice, failures=best.failures, max_error=worst,
                sensitive=worst + allowance > LOG_TOLERANCE, change=change, rise=rise,
                first_s=float(t[0]), last_s=float(t[-1]), models=models)
####


def replay_screen(device: str, review: _Screen) -> _Screen:
    """Return an annotated copy without changing the earlier forecast decision."""
    panels = {}
    rows = []
    for sensor, panel in review.panels.items():
        figure = figure_comparison(device, sensor=sensor)
        if figure is None or figure.source_sha256 != panel.sha256:
            raise ValueError("Missing original for retrospective screen")
        ####
        axes = {}
        for axis, original in panel.axes.items():
            row = replay_axis(figure.axes[axis], original)
            axes[axis] = original.model_copy(update={"replay": row})
            rows.append(row)
        ####
        panels[sensor] = panel.model_copy(update={"axes": axes})
    ####
    return review.model_copy(update={
        "panels": panels,
        "replay_passes": all(not row.failures for row in rows),
        "replay_sensitive": any(row.sensitive for row in rows),
    })
####
