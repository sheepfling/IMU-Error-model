"""Compare a selected model and its optional alternatives on identical figure readings.

Only the declared averaging-time domains are eligible. This is a retrospective
check on plots (including calibration material), never independent qualification.
"""

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterator
from math import log10
from typing import Any

import numpy as np

from examples.catalog.cases import alternative, change, prediction, restrict
from examples.qualification.horizon import TIMES
from imu_error_model import catalog
from imu_error_model.qualification import horizon_evidence, load_ledger, run_scenario, short_noise_case, stress_case
from imu_error_model.qualification.comparison import AxisTrace, LocalComparison
from imu_error_model.qualification.scenarios import RunScenario, ShortNoiseCase
from research.allan.validation.closeout import panels

SHORT = (.1, .25, .5, 1)
Case = RunScenario | ShortNoiseCase
Row = dict[str, Any]


def offers() -> Iterator[tuple[str, str, str, Case]]:
    """Yield the device, source profile, role and inactive configuration."""
    for review in load_ledger().reviews:
        d, k = review.device, review.profile
        if k == "nominal" and (short := short_noise_case(d)):
            yield d, k, "short", short
        if case := run_scenario(d, k):
            yield d, k, "comparison", case
        if stress := stress_case(d, k):
            yield d, k, "stress", stress


def error_bounds(trace: AxisTrace, point: LocalComparison) -> tuple[float, float] | tuple[()]:
    """Bracket peak absolute log error under figure placement and any supplied intervals."""
    if not point.observed_over_model or point.edge_sensitive:
        return ()
    ranges = point.source_bounds_over_model or tuple((r, r) for r in point.observed_over_model)
    floor = ceiling = 0.
    for t, (lo, hi) in zip(point.times_s, ranges, strict=True):
        tolerance = max(trace.reading_allowance_decades,
                        trace.edge_height_decades if t in trace.supplemental_s else 0.)
        a, b = log10(lo) - tolerance, log10(hi) + tolerance
        floor, ceiling = max(floor, a, -b), max(ceiling, b, -a)
    return floor, ceiling


def trace_rows(device: str, profile: str, case: Case, role: str, times: tuple[float, ...]) -> Iterator[Row]:
    """Return per-trace checks. Keep repeated studies and ambiguous panels separate."""
    base = catalog[device].resolve(profile).config
    for panel, study, axis, label, trace in panels(device, profile):
        sensor = panel.sensor
        calculated = prediction(base, sensor, axis, trace.tau_s)
        if trace.predicted_si and (not calculated or not np.allclose(calculated, trace.predicted_si, rtol=1e-10, atol=0)):
            raise ValueError(f"Saved and recomputed predictions disagree for {device} {profile} {sensor} {label}")
        other, limits = alternative(trace, sensor, axis, case)
        for t in times:
            left, right = trace.at(t), restrict(other, t, limits)
            if left.status == "outside":
                continue
            eligible = bool(left.observed_over_model and right.observed_over_model and not left.edge_sensitive)
            yield dict(
                device=device, profile=profile, role=role, averaging_s=t, sensor=sensor, axis=axis,
                panel=study, trace=label, source_sha256=panel.source_sha256, title=panel.title,
                points_s=left.times_s, configured_status=left.status, case_status=right.status,
                edge_sensitive=left.edge_sensitive, paired=eligible,
                observed_over_configured=left.observed_over_model, observed_over_case=right.observed_over_model,
                observed_si=[trace.observed_si[bisect_left(trace.tau_s, u)] for u in left.times_s],
                unit="rad/s" if sensor == "gyro" else "m/s²", reading_allowance_decades=trace.reading_allowance_decades,
                configured_peak_range=error_bounds(trace, left), case_peak_range=error_bounds(other, right),
                **change(trace, other, t, limits),
            )


def describe(rows: list[Row], prefix: str) -> Row:
    """Preserve the sign and location of the largest absolute log residual."""
    points = (
        (ratio, row["sensor"] + " " + row["axis"], time)
        for row in rows
        for time, ratio in zip(row["points_s"], row["observed_over_" + prefix], strict=True)
    )
    peak = max(points, key=lambda p: abs(log10(p[0])))
    ranges = [row[prefix + "_peak_range"] for row in rows]
    return {prefix + "_close": all(row[prefix + "_status"] == "close" for row in rows),
            prefix + "_worst_axis": peak[1], prefix + "_worst_s": peak[2], prefix + "_worst_observed_over_model": peak[0],
            prefix + "_peak_min_decades": max(a for a, _ in ranges),
            prefix + "_peak_max_decades": max(b for _, b in ranges)}


def summarize(device: str, profile: str, role: str, case: Case, t: float, rows: list[Row],
              expected: set[tuple[str, str]], screened: dict) -> Row:
    """Report a two-channel result only for matched primary trace neighborhoods."""
    primary = [r for r in rows if r["panel"] == "primary"]
    repeats = [r for r in rows if r["panel"] not in ("primary", "provisional") and r["paired"]]
    axes = {(r["sensor"], r["axis"]) for r in primary if r["paired"]}
    if any(r["panel"] == "provisional" for r in rows):
        coverage = "provisional"
    elif not expected:
        coverage = "no_primary"
    elif {s for s, _ in expected} != {"gyro", "accel"}:
        coverage = "one_sensor"
    elif not primary:
        coverage = "outside"
    elif any(r["case_status"] == "case_limit" for r in primary):
        coverage = "case_limit"
    elif axes != expected:
        coverage = "incomplete"
    else:
        named = {(s, a) for s in ("gyro", "accel") for a in "XYZ"}
        coverage = "xyz" if axes == named else "reported_axes"
    result: Row = dict(
        device=device, profile=profile, role=role,
        kind="short" if isinstance(case, ShortNoiseCase) else case.kind,
        averaging_s=t, primary_coverage=coverage, primary_axes_compared=len(axes),
        configured_rate_hz=1 / catalog[device].resolve(profile).sample_period_s,
        case_rate_hz=1 / case.document.sample_period_s,
        long_fit_screened_sensors=[s for s, windows in screened.items() if any(a <= t <= b for a, b in windows)]
        if getattr(case, "kind", None) == "experimental" else None,
    )
    for key in ("configured", "case"):
        if coverage in ("xyz", "reported_axes"):
            result.update(describe(primary, key))
        else:
            for suffix in ("close", "worst_axis", "worst_s", "worst_observed_over_model", "peak_min_decades", "peak_max_decades"):
                result[key + "_" + suffix] = None
        result[key + "_other_disagreements"] = sum(r[key + "_status"] != "close" for r in repeats) if repeats else None
    effect = None
    if coverage in ("xyz", "reported_axes"):
        if result["case_peak_max_decades"] < result["configured_peak_min_decades"]:
            effect = "smaller"
        elif result["case_peak_min_decades"] > result["configured_peak_max_decades"]:
            effect = "larger"
        else:
            effect = "ranges_overlap"
    return dict(**result, peak_error=effect, other_traces_compared=len(repeats), case_source=case.source, warning=case.warning)


def source_groups(checks: list[Row], details: list[Row]) -> Iterator[Row]:
    """Count complete comparisons once per ordered pair of primary source files at a scale.

    One document can contain different panels for several grades. Preserve every
    case and flag mixed outcomes. Different files need not imply independent trials.
    """
    def identity(row: Row) -> tuple[str, str, str, float]:
        return row["device"], row["profile"], row["role"], row["averaging_s"]

    sources: dict[tuple[str, str, str, float], dict[str, str]] = defaultdict(dict)
    for row in details:
        if row["panel"] == "primary" and row["paired"]:
            pair = sources[identity(row)]
            digest = row["source_sha256"]
            if not digest or pair.setdefault(row["sensor"], digest) != digest:
                raise ValueError(f"Ambiguous primary source for {identity(row)}")

    groups: dict[tuple[str, float, str, str], list[Row]] = defaultdict(list)
    for row in checks:
        if row["case_close"] is None:
            continue
        pair = sources[identity(row)]
        purpose = "short" if row["role"] == "short" else "long"
        groups[purpose, row["averaging_s"], pair["gyro"], pair["accel"]].append(row)

    for (purpose, time, gyro, accel), cases in sorted(groups.items()):
        close = sum(row["case_close"] for row in cases)
        yield dict(
            purpose=purpose, averaging_s=time, gyro_sha256=gyro, accel_sha256=accel,
            devices=sorted({row["device"] for row in cases}), cases=len(cases),
            configured_close=sum(row["configured_close"] for row in cases),
            case_close=close, outcome="all" if close == len(cases) else "mixed" if close else "none",
            members=[dict(device=r["device"], profile=r["profile"], role=r["role"],
                          configured_close=r["configured_close"], case_close=r["case_close"])
                     for r in sorted(cases, key=identity)],
        )


def tables() -> dict[str, list[Row]]:
    """Build linked checks, trace details and a view of primary source reuse."""
    checks, details = [], []
    for d, k, role, case in offers():
        if isinstance(case, ShortNoiseCase):
            times = SHORT
        else:
            bounds = case.allan_window_s
            times = tuple(t for t in TIMES if not bounds or bounds[0] <= t <= bounds[1])
        expected = {(p.sensor, a) for p, group, a, _, _ in panels(d, k) if group == "primary"}
        screened = horizon_evidence(d, k).alternative_intervals_s
        rows = list(trace_rows(d, k, case, role, times))
        details.extend(rows)
        for t in times:
            checks.append(summarize(d, k, role, case, t, [r for r in rows if r["averaging_s"] == t], expected, screened))
    return {"case_checks": checks, "case_traces": details, "case_sources": list(source_groups(checks, details))}
