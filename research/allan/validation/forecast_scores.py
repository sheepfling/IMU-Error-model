"""Compare predictions only on their own test grids and retain the original source groups."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from math import sqrt
from statistics import fmean, median
from typing import Literal

import numpy as np

from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.run_export import CsvRow
from .forecast import Errors, Experiment, Features, Forecast, Retrospective, Transfer
from .holdout import errors

__all__ = ["Pair", "Score", "Summary", "band", "late_band", "pair_checks", "scores", "summaries"]


def band(t: float) -> str:
    """Descriptive averaging-time bins in seconds, never elapsed validity intervals."""
    if not 0 < t <= 86400:
        raise ValueError("Expected an averaging time up to 24 h")
    ####
    for upper, label in ((1.0, "below_1"), (100.0, "1_to_100"), (1000.0, "100_to_1000"), (7200.0, "1000_to_7200")):
        if t < upper:
            return label
        ####
    ####
    return "7200_to_86400"
####


def late_band(t: float) -> str:
    """Break down the pooled late result to expose how quickly source coverage thins."""
    if not 7200 <= t <= 86400:
        raise ValueError("Expected an averaging time from 2 to 24 h")
    ####
    for start, end in ((2, 4), (4, 8), (8, 12)):
        if t < end * 3600:
            return f"{start}h_to_{end}h"
        ####
    ####
    return "12h_to_24h"
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Score:
    """One source axis, method and time band, paired with white noise on the same observations."""

    inputs: Features
    method: str
    forecast: Forecast
    band: str
    metrics: Errors
    white_rms_decades: float
    beyond_all_donors: int | None

    @property
    def retrospective(self) -> bool:
        """Whether this method can use the same readings it is scored against."""
        return isinstance(self.forecast.basis, Retrospective)
    ####

    def row(self) -> CsvRow:
        """Flatten the trace and fitted basis for one trace-errors.csv record."""
        f, basis = self.inputs, self.forecast.basis
        return dict(
            key=f.key, device=f.device, sensor=f.sensor, axis=f.axis, block=f.group, method=self.method,
            role=basis.role if isinstance(basis, Retrospective) else None,
            band=self.band, retrospective=self.retrospective, training_end_s=self.forecast.training_last_s,
            latest_donor_s=basis.latest_donor_s if isinstance(basis, Transfer) else None,
            packaging=f.instrument.packaging, grade=f.instrument.grade, technology=f.technology,
            family=f.instrument.family, source_sha256=f.source_sha256, beyond_all_donors=self.beyond_all_donors,
            **asdict(self.metrics), white_rms_decades=self.white_rms_decades,
            donors=" | ".join(sorted(basis.donors)) if isinstance(basis, Transfer) else "",
        )
    ####
####


def scores(data: Experiment) -> list[Score]:
    """Score each trace against matched white noise in disjoint bands and pooled regions."""
    rows = []
    for fold in data.traces:
        trace = fold.trace
        f = trace.inputs
        samples = {p.t: p for p in trace.points}
        for name, result in fold.methods.items():
            times = result.times_s
            donor_end = result.basis.latest_donor_s if isinstance(result.basis, Transfer) else None
            regions = ["all", *sorted({band(t) for t in times})]
            regions.extend(sorted({late_band(t) for t in times if t >= 7200}))
            for group in regions:
                pairs = [
                    (samples[t], pred)
                    for t, pred in zip(times, result.prediction_si, strict=True)
                    if group == "all" or band(t) == group or (t >= 7200 and late_band(t) == group)
                ]
                obs = tuple(p for p, _ in pairs)
                pred = np.asarray([value for _, value in pairs])
                white = errors(obs, f.white_si / np.sqrt([p.t for p in obs]), trace.record_s)
                rows.append(Score(
                    inputs=f, method=name, forecast=result, band=group,
                    metrics=errors(obs, pred, trace.record_s),
                    white_rms_decades=white.rms_decades,
                    beyond_all_donors=sum(p.t > donor_end for p in obs) if donor_end is not None else None,
                ))
            ####
        ####
    ####
    return rows
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Summary:
    """Raw observation counts and equally weighted source-block statistics for a single time band."""

    method: str
    sensor: str
    band: str
    source_blocks: int
    traces: int
    omit_one_rms_min: float | None
    omit_one_rms_max: float | None
    first_s: float
    last_s: float
    observations: int
    retrospective: bool
    rms_decades: float
    paired_white_rms_decades: float
    signed_decades: float
    median_trace_factor: float
    worst_factor: float
    blocks_all_close: int
    under_1_5x_count: int
    over_1_5x_count: int
    under_2x_count: int
    over_2x_count: int
    under_1_5x_fraction: float
    over_1_5x_fraction: float
    under_2x_fraction: float
    over_2x_fraction: float
####


def _summarize(method: str, sensor: str, region: str, blocks: dict[str, list[Score]]) -> Summary:
    """Average traces within each source block before giving each source equal weight."""
    def average(value: Callable[[Score], float]) -> float:
        return fmean(fmean(value(r) for r in group) for group in blocks.values())
    ####

    traces = [r for group in blocks.values() for r in group]
    metrics = [r.metrics for r in traces]
    reject_one = []
    if len(blocks) > 1:
        mse = [fmean(r.metrics.rms_decades ** 2 for r in group) for group in blocks.values()]
        reject_one = [sqrt(fmean(mse[:i] + mse[i + 1:])) for i in range(len(mse))]
    ####
    if len({r.retrospective for r in traces}) != 1:
        raise ValueError("A method cannot mix forward and retrospective comparisons")
    ####
    return Summary(
        method=method, sensor=sensor, band=region, source_blocks=len(blocks), traces=len(traces),
        omit_one_rms_min=min(reject_one, default=None), omit_one_rms_max=max(reject_one, default=None),
        first_s=min(m.first_s for m in metrics), last_s=max(m.last_s for m in metrics),
        observations=sum(m.count for m in metrics), retrospective=traces[0].retrospective,
        rms_decades=sqrt(average(lambda r: r.metrics.rms_decades ** 2)),
        paired_white_rms_decades=sqrt(average(lambda r: r.white_rms_decades ** 2)),
        signed_decades=average(lambda r: r.metrics.signed_decades),
        median_trace_factor=median(m.median_factor for m in metrics),
        worst_factor=max(m.max_factor for m in metrics),
        blocks_all_close=sum(all(r.metrics.robust_close for r in group) for group in blocks.values()),
        under_1_5x_count=sum(m.under_1_5x for m in metrics), over_1_5x_count=sum(m.over_1_5x for m in metrics),
        under_2x_count=sum(m.under_2x for m in metrics), over_2x_count=sum(m.over_2x for m in metrics),
        under_1_5x_fraction=average(lambda r: r.metrics.under_1_5x / r.metrics.count),
        over_1_5x_fraction=average(lambda r: r.metrics.over_1_5x / r.metrics.count),
        under_2x_fraction=average(lambda r: r.metrics.under_2x / r.metrics.count),
        over_2x_fraction=average(lambda r: r.metrics.over_2x / r.metrics.count),
    )
####


def summaries(rows: Sequence[Score]) -> list[Summary]:
    """Return a per-channel and combined summary for every observed method and band."""
    groups: dict[tuple[str, str, str], dict[str, list[Score]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for sensor in ("both", row.inputs.sensor):
            groups[row.method, sensor, row.band][row.inputs.group].append(row)
        ####
    ####
    return [_summarize(*key, blocks) for key, blocks in sorted(groups.items())]
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Pair:
    """Two predictions at one actual averaging time and the observed deviation interval in SI."""

    key: str
    device: str
    sensor: str
    axis: str
    block: str
    source_sha256: str
    record_s: float | None
    tau_s: float
    unit: str
    reading_si: float
    lower_si: float
    upper_si: float
    pair: str
    retrospective: bool
    first: str
    first_si: float
    second: str
    second_si: float
    direction: Literal["both low", "both high", "overlap"]
    gap_factor: float
    outside_tolerance: bool
####


def pair_checks(data: Experiment) -> list[Pair]:
    """Test both assumptions on each late reading. Overlap need not imply that either model matched."""
    rows = []
    for fold in data.traces:
        trace, methods = fold.trace, fold.methods
        f = trace.inputs
        for pair, a, b in (
            ("catalog", "review_configured", "review_extended"),
            ("early_flicker", "prefix_1000_F_walk_1h", "prefix_1000_F_walk_4h"),
        ):
            if a not in methods or b not in methods:
                continue
            ####
            values = [dict(zip(methods[m].times_s, methods[m].prediction_si, strict=True)) for m in (a, b)]
            for p in trace.points:
                if p.t < 7200:
                    continue
                ####
                x, y = (v[p.t] for v in values)
                low, high = p.limits
                under, over = low / max(x, y), min(x, y) / high
                gap = max(under, over, 1.0)
                rows.append(Pair(
                    key=f.key, device=f.device, sensor=f.sensor, axis=f.axis, block=f.group,
                    source_sha256=f.source_sha256, record_s=trace.record_s, tau_s=p.t,
                    unit=trace.citation.unit_si, reading_si=p.y, lower_si=low, upper_si=high,
                    pair=pair, retrospective=pair == "catalog", first=a, first_si=x, second=b, second_si=y,
                    direction="both low" if under > 1 else "both high" if over > 1 else "overlap",
                    gap_factor=gap, outside_tolerance=gap > 10**LOG_TOLERANCE,
                ))
            ####
        ####
    ####
    return rows
####
