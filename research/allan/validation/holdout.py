"""Predict later Allan deviations without giving the solver the target readings.

The unit of exclusion for transfer is a source block, not a suffix or
axis. The target may supply its catalog white input and (in a separately
labelled test) a tabulated stability scale. Neither is a blinded laboratory
measurement. The original manufacturer profiles are never edited here.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from math import log10, sqrt
from statistics import median
from typing import Final, Literal

import numpy as np

from imu_catalog import DeviceKind, catalog
from imu_catalog.qualification import (
    AxisTrace,
    figure_comparison,
    horizon_evidence,
    instrument_class,
    profile_scope,
)
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.growth import MODELS, solve
from .forecast import (
    Anchor, Citation, Control, Donor, Errors, Estimate, Excluded, Experiment, Features, Fit, Forecast,
    ForecastTrace, Method, Point, Prefix, Selected, SourceSet, Trace, Transfer, Trial,
)

__all__ = [
    "arrays", "compatible", "earlier", "errors", "fit", "generate", "library", "points", "predict",
    "source_group", "sources", "sufficient", "transfer", "weights",
]

# Withhold both channels together. Several drawings are almost identical
# even in different PDF editions. Suffixes and near-copies cannot teach
# one another. The two Pulse-80 identities use the same panel pair.
_REUSE: Final[dict[str, set[str]]] = {
    "adis16475-77": {"ADIS16475-1", "ADIS16475-2", "ADIS16475-3", "ADIS16477-1", "ADIS16477-2", "ADIS16477-3"},
    "adis16500-07": {
        "ADIS16500",
        "ADIS16501",
        "ADIS16505-1",
        "ADIS16505-2",
        "ADIS16505-3",
        "ADIS16507-1",
        "ADIS16507-2",
        "ADIS16507-3",
    },
    "adis16575-77": {"ADIS16575-2", "ADIS16576-2", "ADIS16576-3", "ADIS16577-2", "ADIS16577-3"},
    "pulse80": {"sbg_pulse_80", "sbg_pulse_80_oem"},
}


def source_group(device: str) -> str:
    """Keep reused sources together, including shared curves in separate publications."""
    groups = [key for key, devices in _REUSE.items() if device in devices]
    if len(groups) > 1:
        raise ValueError(f"Overlapping source groups for {device}")
    ####
    return groups[0] if groups else device
####


def points(trace: AxisTrace, record_s: float | None) -> tuple[Point, ...]:
    """Skip uncertain edge coordinates and impossible averaging windows. Keep gaps."""
    result = []
    for i, (t, y) in enumerate(zip(trace.tau_s, trace.observed_si, strict=True)):
        if t > 86400 or (record_s is not None and 2 * t > record_s):
            continue
        ####
        if t in trace.supplemental_s and trace.edge_position_decades:
            continue
        ####
        low, high = trace.source_interval_si[i] if trace.source_interval_si else (y, y)
        allowance = max(
            trace.reading_allowance_decades, trace.edge_height_decades if t in trace.supplemental_s else 0.0
        )
        result.append(Point(t, y, low, high, allowance))
    ####
    return tuple(result)
####


def sources() -> SourceSet:
    """Return scored primary traces and explicit exclusions for every nominal hardware channel."""
    traces: list[Trace] = []
    unavailable: list[Excluded] = []
    blocks: dict[str, str] = {}
    for name in sorted(catalog):
        if catalog[name].identity.kind != DeviceKind.HARDWARE:
            continue
        ####
        spec = profile_scope(name)
        group = source_group(name)
        record_s = horizon_evidence(name).source_record_s
        for sensor in ("gyro", "accel"):
            panel = figure_comparison(name, sensor=sensor)
            if not panel or panel.provisional:
                unavailable.append(
                    Excluded(
                        device=name,
                        sensor=sensor,
                        reason="provisional" if panel else "no primary figure",
                        source_sha256=panel.source_sha256 if panel else None,
                    )
                )
                continue
            ####
            if blocks.setdefault(panel.source_sha256, group) != group or any(
                source_group(shared) != group for shared in panel.shared_devices
            ):
                raise ValueError("Group all uses of the same source before cross-validation")
            ####
            channel = spec.gyro if sensor == "gyro" else spec.accel
            for axis, trace in sorted(panel.axes.items()):
                white = channel.white_input_si(axis)
                samples = points(trace, record_s)
                if not white or not samples:
                    unavailable.append(
                        Excluded(device=name, sensor=sensor, axis=axis, reason="no comparable input or sample")
                    )
                    continue
                ####
                stability = channel.stability
                b = None
                if stability and (axis != "unspecified" or len(set(stability.xyz)) == 1):
                    # Reuse the package's conversion. white_equal_s = (N/B)^2.
                    j = 0 if axis == "unspecified" else "XYZ".index(axis)
                    b = white / sqrt(stability.white_equal_s[j])
                ####
                features = Features(name, sensor, axis, group, panel.source_sha256, instrument_class(name), white, b)
                citation = Citation(
                    title=panel.title,
                    url=panel.url,
                    condition=panel.condition,
                    shared_devices=panel.shared_devices,
                    statistic=trace.printed_statistic,
                    original_unit=trace.printed_unit,
                    unit_si="rad/s" if sensor == "gyro" else "m/s²",
                    stability_source=stability.source if stability else None,
                    stability_is_allan_minimum=stability.is_allan_minimum if stability else None,
                    condition_on_white_input=spec.noise_input,
                    omitted_times_s=tuple(sorted(set(trace.tau_s) - {p.t for p in samples})),
                )
                traces.append(Trace(inputs=features, points=samples, record_s=record_s, citation=citation))
            ####
        ####
    ####
    return SourceSet(traces=tuple(traces), excluded=tuple(unavailable))
####


def arrays(samples: tuple[Point, ...]) -> tuple[np.ndarray, np.ndarray]:
    """Return aligned arrays of averaging times in seconds and SI deviations in source order."""
    return np.array([p.t for p in samples]), np.array([p.y for p in samples])
####


def weights(samples: tuple[Point, ...], record_s: float | None) -> np.ndarray:
    """Balance occupied decades within this split only. Weights are not confidence levels."""
    t, _ = arrays(samples)
    _, groups, counts = np.unique(np.floor(np.log10(t)), return_inverse=True, return_counts=True)
    w = 1.0 / counts[groups]
    if record_s is not None:
        w *= np.minimum(1.0, record_s / (10 * t))
    ####
    span = np.array([log10(p.high / p.low) for p in samples])
    return w / (1 + (span / (2 * LOG_TOLERANCE)) ** 2)
####


@lru_cache(maxsize=4096)
def fit(
    samples: tuple[Point, ...], white: float | None, record_s: float | None, code: str
) -> Fit:
    """Fit against exactly the supplied training prefix. No later values, weights or grid limits."""
    t, y = arrays(samples)
    if (white is None) != ("N" in code):
        raise ValueError("Fit one white term or supply a fixed one")
    ####
    fixed = np.zeros_like(t) if white is None else white**2 / t
    result = solve(
        t, fixed[None, :], y[None, :], np.ones(len(t), dtype=bool), code, weights=weights(samples, record_s)
    )
    a = result.amplitudes
    params = Estimate(
        float(a["N"]) if white is None else white,
        float(a.get("F", 0)),
        float(a.get("R", 0)),
        float(a.get("G", 0)),
        float(result.time) if result.time is not None else None,
    )
    np.testing.assert_allclose(params.predict(t), result.prediction[0], rtol=1e-11, atol=0)
    return Fit(params=params, rms_decades=float(result.train), edge=bool(result.edge))
####


def sufficient(samples: tuple[Point, ...]) -> bool:
    return len(samples) >= 6 and samples[-1].t >= 10 * samples[0].t
####


def errors(samples: tuple[Point, ...], prediction: np.ndarray, record_s: float | None) -> Errors:
    """Positive signed residual means overprediction. Preserve both directions and extreme misses."""
    t, y = arrays(samples)
    if not samples or prediction.shape != y.shape or not np.all(np.isfinite(prediction) & (prediction > 0)):
        raise ValueError("Predictions must be finite, positive and paired to the observations")
    ####
    e = np.log10(prediction / y)
    low, high = np.array([p.limits for p in samples]).T
    lo = np.log10(prediction / high)
    hi = np.log10(prediction / low)
    w = weights(samples, record_s)
    return Errors(
        first_s=float(t[0]),
        last_s=float(t[-1]),
        count=len(t),
        signed_decades=float(np.average(e, weights=w)),
        rms_decades=sqrt(float(np.average(e**2, weights=w))),
        median_factor=10 ** float(np.median(np.abs(e))),
        max_factor=10 ** float(np.max(np.abs(e))),
        robust_close=bool(np.all((lo >= -LOG_TOLERANCE) & (hi <= LOG_TOLERANCE))),
        under_1_5x=int(np.sum(-hi > log10(1.5))),
        under_2x=int(np.sum(-hi > log10(2.0))),
        over_1_5x=int(np.sum(lo > log10(1.5))),
        over_2x=int(np.sum(lo > log10(2.0))),
    )
####


def earlier(
    samples: tuple[Point, ...], white: float, record_s: float | None, *, cutoff_s: float
) -> Selected | None:
    """Nested time split. Use the last quarter of the prefix to select a structure, then refit."""
    split = 3 * len(samples) // 4
    inner, check = samples[:split], samples[split:]
    if not sufficient(inner) or len(check) < 2:
        return None
    ####
    scores = {}
    for code in MODELS:
        trial = fit(inner, white, record_s, code)
        pred = trial.params.predict(arrays(check)[0])
        val = errors(check, pred, record_s)
        scores[code] = Trial(inner_rms=val.rms_decades, edge=trial.edge, inner_params=trial.params)
    ####
    best = min(s.inner_rms for s in scores.values() if not s.edge)
    allowance = max(p.allowance for p in check)
    choices = [code for code, s in scores.items() if not s.edge and s.inner_rms <= best + allowance]
    # Fewer amplitudes and time parameters break ties within reading precision.
    choices.sort(key=lambda k: (0 if k == "W" else len(k) + int("G" in k), scores[k].inner_rms))
    for code in choices:
        refit = fit(samples, white, record_s, code)
        if not refit.edge:
            return Selected(
                cutoff_s=cutoff_s,
                code=code,
                params=refit.params,
                prefix_rms=refit.rms_decades,
                inner_last_s=inner[-1].t,
                training_last_s=samples[-1].t,
                training_count=len(samples),
                trials=scores,
            )
        ####
    ####
    return None
####


def library(traces: Sequence[Trace]) -> tuple[Donor, ...]:
    """Keep all eligible source fits, including poor fits. Never filter using target performance."""
    donors = []
    for tr in traces:
        if tr.inputs.axis == "unspecified" or not sufficient(tr.points) or tr.points[-1].t < 1000:
            continue
        ####
        trial = fit(tr.points, tr.inputs.white_si, tr.record_s, "FR")
        donors.append(Donor(tr.inputs, trial.params, trial.rms_decades, tr.points[0].t, tr.points[-1].t))
    ####
    return tuple(donors)
####


def compatible(target: Features, source: Features, pool: str, factor: float) -> bool:
    """Match the channel, form, technology and catalog grade, excluding source relatives."""
    if (
        source.group == target.group
        or source.source_sha256 == target.source_sha256
        or source.device == target.device
        or source.sensor != target.sensor
        or "unspecified" in (source.axis, target.axis)
    ):
        return False
    ####
    a, b = target.instrument, source.instrument
    if a.packaging != b.packaging or a.packaging == "unclassified" or a.grade != b.grade:
        return False
    ####
    tech, other = (a.gyro, b.gyro) if target.sensor == "gyro" else (a.accel, b.accel)
    if not tech or tech != other:
        return False
    ####
    if pool == "family" and a.family != b.family:
        return False
    ####
    if pool == "class" and (a.family == b.family or a.grade is None):
        return False
    ####
    if pool not in ("class", "family"):
        raise ValueError("Unrecognized donor pool")
    ####
    return 1 / factor <= source.white_si / target.white_si <= factor
####


def transfer(
    target: Features, donors: Sequence[Donor], pool: str, scale: str, factor: float = 4.0
) -> Transfer | None:
    """Equal source-block weights. No target ordinates, endpoint or empirical drift fit enter here."""
    if scale not in ("white", "stability"):
        raise ValueError("Unrecognized transfer scale")
    ####
    norm = target.white_si if scale == "white" else target.stability_si
    if norm is None:
        return None
    ####
    blocks: dict[str, dict[tuple[str, str, float, float | None, float, float], Donor]] = {}
    for row in donors:
        s = row.inputs
        if not compatible(target, s, pool, factor) or (scale == "stability" and not s.stability_si):
            continue
        ####
        # A reused panel with the same white input contributes once.
        key = (
            s.source_sha256,
            s.axis,
            s.white_si,
            s.stability_si if scale == "stability" else None,
            row.coefficients.f,
            row.coefficients.r,
        )
        blocks.setdefault(s.group, {})[key] = row
    ####
    if not blocks:
        return None
    ####

    def coefficient(term: Literal["f", "r"]) -> float:
        ratios = []
        for block in blocks.values():
            group = []
            for donor in block.values():
                d = donor.inputs
                normalizer = d.white_si if scale == "white" else d.stability_si
                assert normalizer is not None
                amplitude = donor.coefficients.f if term == "f" else donor.coefficients.r
                group.append(amplitude / normalizer)
            ####
            ratios.append(median(group))
        ####
        return norm * median(ratios)
    ####

    return Transfer(
        params=Estimate(target.white_si, coefficient("f"), coefficient("r")),
        pool=pool,
        scale=scale,
        white_factor=factor,
        donors={k: tuple(item.inputs.key for item in v.values()) for k, v in blocks.items()},
        latest_donor_s=max(item.last_s for v in blocks.values() for item in v.values()),
    )
####


def predict(trace: Trace, donors: Sequence[Donor]) -> ForecastTrace:
    """Generate predictions without scoring. Train temporal models only within their cutoffs."""
    inputs = trace.inputs
    white = inputs.white_si
    # The generic walk control assumes white noise alone at its anchor. It is
    # independent of the catalog's walk_case, which may use a fitted parent.
    methods: dict[str, Method] = {
        "white": Control(params=Estimate(white)),
        "white_walk_2h": Control(params=Estimate(white, r=sqrt(3) * white / 7200)),
    }
    for cutoff in (100, 1000):
        prefix = tuple(p for p in trace.points if p.t <= cutoff)
        if len(prefix) == len(trace.points):
            continue
        ####
        result = earlier(prefix, white, trace.record_s, cutoff_s=cutoff)
        if result:
            methods[f"prefix_{cutoff}"] = result
        ####
        if sufficient(prefix):
            for code in ("FR", "NFR"):
                comparison = fit(prefix, white if code == "FR" else None, trace.record_s, code)
                methods[f"prefix_{cutoff}_{code}"] = Prefix(
                    cutoff_s=cutoff, training_last_s=prefix[-1].t, params=comparison.params,
                    prefix_rms=comparison.rms_decades,
                )
            ####
            if cutoff == 1000:
                # A controlled test of the assumed crossover rule. Only the
                # fixed white and early flicker fit determine the parent.
                parent = fit(prefix, white, trace.record_s, "F")
                for hours in (0, 1, 2, 4):
                    anchor = hours * 3600.0
                    drive = float(parent.params.predict(np.array([anchor]))[0] * sqrt(3 / anchor)) if hours else 0.0
                    params = Estimate(white, parent.params.f, drive)
                    key = "prefix_1000_F" + (f"_walk_{hours}h" if hours else "")
                    methods[key] = Anchor(
                        cutoff_s=cutoff, training_last_s=prefix[-1].t, params=params, parent_rms=parent.rms_decades,
                    )
                ####
            ####
        ####
    ####
    for pool in ("family", "class"):
        for scale in ("white", "stability"):
            for factor in (4, 2):
                trial = transfer(inputs, donors, pool, scale, factor)
                if trial:
                    methods[f"{pool}_{scale}_{factor}"] = trial
                ####
            ####
        ####
    ####
    forecasts = {}
    for name, method in methods.items():
        end = method.cutoff_s if isinstance(method, (Prefix, Anchor, Selected)) else 0.
        times = tuple(p.t for p in trace.points if p.t > end)
        values = method.params.predict(np.asarray(times))
        forecasts[name] = Forecast(basis=method, times_s=times, prediction_si=tuple(values.tolist()))
    ####
    return ForecastTrace(trace=trace, methods=forecasts)
####


def generate() -> Experiment:
    """Freeze the time splits and source exclusions before using any outer residuals."""
    data = sources()
    donors = library(data.traces)
    results = []
    for trace in data.traces:
        # Exclusion here and inside transfer prevents a source from entering
        # its own evaluation, even if another variant refers to it.
        others = [d for d in donors if d.inputs.group != trace.inputs.group]
        results.append(predict(trace, others))
    ####
    return Experiment(traces=tuple(results), excluded=data.excluded, library=donors)
####
