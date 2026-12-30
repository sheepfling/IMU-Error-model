"""Build an auditable map from each offering to its two levels of use.

These are availability and evidence counters, never quality scores. A
family key is catalog metadata and is not permission to borrow coefficients.
"""

from collections import defaultdict
from collections.abc import Iterator
import json
from math import log10, sqrt
from pathlib import Path
from typing import TypedDict

import numpy as np

from imu_catalog import catalog
from imu_catalog.qualification import (
    ModelCoverage, RunScenario, StressCase,
    figure_comparison, horizon_evidence, load_ledger, model_coverage, profile_scope, repeated_studies,
    run_scenario, short_noise_case, stress_case,
)
from imu_catalog.qualification.comparison import LOG_TOLERANCE, close_in_time
from research.allan.models.growth import components
from research.allan.ledger import csv_text
from research.records import LongOption, manifest
from research.allan.capture.pulse_visibility import readings as pulse_readings

HERE = Path(__file__).resolve().parents[2] / "evidence"
OFFERINGS = manifest().exports["evidence.scale_coverage"].file
FAMILIES = manifest().exports["evidence.family_coverage"].file
LIMITS = manifest().exports["evidence.curve_limits"].file
SHORT = manifest().exports["evidence.short_windows"].file
WALK = manifest().exports["evidence.walk_times"].file


def long_option(coverage: ModelCoverage | None, scenario: RunScenario | None, stress: StressCase | None) -> LongOption:
    """Describe the available comparison without upgrading it to physical validation."""
    if not coverage:
        return "reference"
    ####
    if scenario and scenario.allan_window_s:
        return "bounded_and_stress" if stress else "bounded_only"
    ####
    if scenario:
        return "comparison"
    ####
    if coverage.long_basis == "Isolated white input":
        return "isolation"
    ####
    if coverage.long_basis == "Configured bias dynamics":
        return "configured"
    ####
    return "stress_only" if stress else "open"
####


def rows():
    """Return one row per ledger decision, including deliberate omissions."""
    result = []
    for r in load_ledger().reviews:
        d, k = r.device, r.profile
        identity = catalog[d].identity
        c = model_coverage(d, k) if r.decision != "reference" else None
        short = short_noise_case(d) if k == "nominal" else None
        scenario, stress = run_scenario(d, k), stress_case(d, k)
        h = horizon_evidence(d, k)
        choice = long_option(c, scenario, stress)
        result.append(dict(
            manufacturer=identity.vendor, family=identity.family, device=d, profile=k, decision=r.decision,
            short_input=c.short_basis if c else None, source_device=r.source_device,
            one_second_check=c.short_check if c else None,
            primary_xyz_close_at_s=" | ".join(map(str, c.close_xyz_s)) if c else None,
            short_case=short.source if short else None,
            configured_gyro=" | ".join(c.gyro_terms) if c else None,
            configured_accel=" | ".join(c.accel_terms) if c else None,
            primary_figure_spans_s=json.dumps(h.figure_ranges_s) if h.figure_ranges_s else None,
            primary_record_s=h.source_record_s, separate_panels=len(repeated_studies(d, k)),
            screened_alternative_s=json.dumps(h.alternative_intervals_s) if any(h.alternative_intervals_s.values()) else None,
            long_option=choice, comparison=scenario.kind if scenario else None,
            comparison_window_s=json.dumps(scenario.allan_window_s) if scenario and scenario.allan_window_s else None,
            stress=stress.kind if stress else None, stress_donor=stress.donor_device if stress else None,
            stress_changes_white=stress.changes_white_input if stress else None,
            physical_run_limit_s=h.physical_run_limit_s,
            restriction=c.limitation if c else r.reason,
            extra_stress_warning=stress.warning if stress and choice != "stress_only" else None,
        ))
    ####
    return result
####


def families(records):
    """Summarize by catalog group. Count short and long choices once per nominal hardware entry."""
    groups = defaultdict(list)
    for r in records:
        if r["decision"] != "reference":
            groups[r["manufacturer"], r["family"]].append(r)
        ####
    ####
    result = []
    for (maker, family), members in sorted(groups.items()):
        nominal = [r for r in members if r["profile"] == "nominal"]
        if len(nominal) != len({r["device"] for r in members}):
            raise ValueError("Need one nominal profile per device")
        ####
        inputs = sum(r["source_device"] == r["device"] for r in nominal)
        proxy = sum(r["short_input"] == "Component proxy" for r in nominal)
        assumptions = sum(r["short_input"] in {"Engineering assumptions", "GS520 assumptions"} for r in nominal)
        if inputs + proxy + assumptions != len(nominal):
            raise ValueError(f"Unclassified short input in {family}")
        ####
        result.append(dict(
            manufacturer=maker, family=family, hardware=len(nominal), profiles=len(members),
            own_input=inputs, component_input=proxy, assumed_input=assumptions,
            xyz_close_at_one_second=sum(r["one_second_check"] == "XYZ agreement" for r in nominal),
            paired_fit_screen=sum(r["decision"] == "experimental" for r in nominal),
            separate_comparison=sum(bool(r["comparison"]) for r in nominal),
            configured_alone_or_with_stress=sum(r["long_option"] == "configured" for r in nominal),
            stress_only=sum(r["long_option"] == "stress_only" for r in nominal),
            day_option=sum(r["long_option"] in ("comparison", "bounded_and_stress", "stress_only", "configured")
                           for r in nominal),
            duration_qualified=sum(r["physical_run_limit_s"] is not None for r in nominal),
            open_profiles=sum(r["long_option"] in ("open", "bounded_only") for r in members),
            isolated_white_profiles=sum(r["long_option"] == "isolation" for r in members),
        ))
    ####
    return result
####


def panels(device, profile):
    """Yield actual paired or separate traces. Never identify a trial label as a body axis."""
    for sensor in ("gyro", "accel"):
        panel = figure_comparison(device, profile, sensor=sensor)
        if panel:
            for axis, trace in panel.axes.items():
                yield panel, "provisional" if panel.provisional else "primary", axis, axis, trace
            ####
        ####
    ####
    for panel in repeated_studies(device, profile):
        for label, trace in panel.traces.items():
            yield panel, panel.group, panel.axis, label, trace
        ####
    ####
####


class TraceLimit(TypedDict):
    """CSV columns for one trace. Unavailable limits and their supporting times stay empty."""

    device: str
    profile: str
    sensor: str
    axis: str
    study: str
    trace: str
    source_sha256: str
    title: str
    first_s: float
    last_s: float
    points: int
    white_si: float | None
    min_shape_error_decades: float
    pair_start_s: float | None
    pair_end_s: float | None
    min_white_error_decades: float | None
    white_time_s: float | None
    conflict: str | None
####


def limits() -> Iterator[TraceLimit]:
    """Yield CSV rows per profile and observed curve, including duplicates of shared panels."""
    for review in load_ledger().reviews:
        d, k = review.device, review.profile
        scope = None
        for panel, group, axis, label, trace in panels(d, k):
            if scope is None:
                scope = profile_scope(d, k)
            ####
            n = getattr(scope, panel.sensor).white_input_si(axis)
            check = trace.additive_limits(n)
            pair = check.shape_pair_s or (None, None)
            yield TraceLimit(
                device=d, profile=k, sensor=panel.sensor, axis=axis, study=group, trace=label,
                source_sha256=panel.source_sha256, title=panel.title,
                first_s=trace.tau_s[0], last_s=trace.tau_s[-1], points=len(trace.tau_s),
                white_si=n, min_shape_error_decades=round(check.shape_error_decades, 9),
                pair_start_s=pair[0], pair_end_s=pair[1],
                min_white_error_decades=(
                    None if check.white_error_decades is None else round(check.white_error_decades, 9)
                ),
                white_time_s=check.white_time_s, conflict=check.conflict,
            )
        ####
    ####
####


class ShortTrace(TypedDict):
    """One displayed profile against one reading series. Time limits and errors require observations."""

    device: str
    profile: str
    sensor: str
    axis: str
    study: str
    trace: str
    source_sha256: str
    registered_points: int
    extra_points: int
    first_s: float | None
    last_s: float | None
    wide_gaps: int | None
    endpoint_sensitive: bool | None
    reading_allowance_decades: float
    minimum_white_peak_decades: float | None
    min_observed_over_model: float | None
    max_observed_over_model: float | None
    selected_peak_decades: float | None
    selected_check: str
####


def short_windows() -> Iterator[ShortTrace]:
    """Screen the actual 0.1 to 1 s readings. Never assign a missing body axis or extend to a run duration."""
    extra = defaultdict(list)
    for r in pulse_readings():
        extra[r["sha256"], r["axis"]].append((r["averaging_s"], r["deviation_si"]))
    ####
    for review in load_ledger().reviews:
        d, k = review.device, review.profile
        base = None
        for panel, group, axis, label, trace in panels(d, k):
            indices = [i for i, t in enumerate(trace.tau_s) if .1 <= t <= 1.]
            points = [(trace.tau_s[i], trace.observed_si[i]) for i in indices]
            predicted = [trace.predicted_si[i] for i in indices] if trace.predicted_si else []
            supplements = extra.get((panel.source_sha256, axis), []) if group == "primary" else []
            if supplements:
                # Predict at the new abscissas. Never interpolate or extend an observation.
                if base is None:
                    base = catalog[d].resolve(k).config
                ####
                cfg = base.gyroscope if panel.sensor == "gyro" else base.accelerometer
                t = np.array([v[0] for v in supplements])
                values = np.sqrt(sum(components(cfg, t).values()))["XYZ".index(axis)]
                predicted.extend(values.tolist())
                points.extend(supplements)
            ####
            times = sorted(t for t, _ in points)
            if len(times) != len(set(times)):
                raise ValueError("Duplicate short reading")
            ####
            gaps = sum(not close_in_time(a, b) for a, b in zip(times, times[1:]))
            # White rate noise predicts y sqrt(t) = constant. Half the log spread
            # is the least possible maximum absolute residual over all constants.
            levels = [log10(y * sqrt(t)) for t, y in points]
            allowance = trace.reading_allowance_decades
            edges = {t for t in times if t in trace.supplemental_s and trace.at(t).edge_sensitive}
            edge = bool(edges)
            least = (max(levels) - min(levels))/2 if len(times) >= 2 else None
            comparable = len(predicted) == len(points) and all(v > 0 for v in predicted)
            ratios = [log10(y/p) for (_, y), p in zip(points, predicted, strict=True)] if comparable else []
            peak = max(map(abs, ratios)) if ratios else None
            if not times:
                result = "outside"
            elif peak is None:
                result = "incomparable"
            elif any(abs(r) > LOG_TOLERANCE + max(allowance, trace.edge_height_decades if t in edges else 0.)
                     for (t, _), r in zip(points, ratios, strict=True)):
                result = "mismatch"
            elif edge or peak > LOG_TOLERANCE - allowance:
                result = "sensitive"
            elif len(times) == 1:
                result = "single point"
            elif gaps:
                result = "gap"
            else:
                result = "close samples"
            ####
            yield ShortTrace(
                device=d, profile=k, sensor=panel.sensor, axis=axis, study=group, trace=label,
                source_sha256=panel.source_sha256, registered_points=len(indices), extra_points=len(supplements),
                first_s=times[0] if times else None, last_s=times[-1] if times else None,
                wide_gaps=gaps if times else None, endpoint_sensitive=edge if times else None,
                reading_allowance_decades=allowance, minimum_white_peak_decades=least,
                min_observed_over_model=10**min(ratios) if ratios else None,
                max_observed_over_model=10**max(ratios) if ratios else None,
                selected_peak_decades=peak, selected_check=result,
            )
        ####
    ####
####


def walk_times():
    """Join white/walk transition times to the selected study and any nearby readings on that same axis."""
    for review in load_ledger().reviews:
        d, k = review.device, review.profile
        if review.decision == "reference":
            continue
        ####
        scope = profile_scope(d, k, seed=review.draw_seed)
        for sensor in ("gyro", "accel"):
            channel = getattr(scope, sensor)
            if not channel.walk_crossings:
                continue
            ####
            h = horizon_evidence(d, k)
            panel = figure_comparison(d, k, sensor=sensor)
            source = scope.source_inputs
            for cross in channel.walk_crossings:
                label = cross.axis
                trace = panel.axes.get(label) if panel else None
                local = trace.at(cross.allan_s) if trace and cross.allan_s is not None else None
                noise = channel.white_input_si(label)
                n = round(cross.allan_s/scope.sample_period_s) if cross.allan_s is not None else None
                m = round(cross.integral_s/scope.sample_period_s) if cross.integral_s is not None else None
                yield dict(
                    device=d, profile=k, sensor=sensor, axis=label, sample_period_s=scope.sample_period_s,
                    rate_unit="rad/s" if sensor == "gyro" else "m/s²", white_per_sqrt_hz=noise,
                    walk_per_sqrt_s=cross.drive_si, allan_samples=n, averaging_s=cross.allan_s,
                    integral_samples=m, elapsed_s=cross.integral_s, record_s=h.source_record_s,
                    nearest_figure_check=local.status if local else None,
                    provisional=panel.provisional if panel and trace else None,
                    nearby_s=json.dumps(local.times_s) if local else None,
                    nearby_observed_over_model=json.dumps(local.observed_over_model) if local else None,
                    source=source.title if source else None, url=source.url if source else None,
                    sha256=source.sha256 if source else None,
                    condition=source.condition if source else None, restriction=scope.restriction,
                )
            ####
        ####
    ####
####


def snapshot() -> dict[Path, str]:
    """Map destinations to reproducible CSV content, using the reviewed ledger."""
    data = rows()
    return {OFFERINGS: csv_text(data), FAMILIES: csv_text(families(data)),
            LIMITS: csv_text(list(limits())), SHORT: csv_text(list(short_windows())), WALK: csv_text(list(walk_times()))}
####


if __name__ == "__main__":
    for path, content in snapshot().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="")
        print(path, len(content.splitlines())-1, "rows")
    ####
####
