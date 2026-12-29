"""Reproduce the offline time-support register and point-by-point technical audit."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict
import csv
from io import StringIO
import json
from pathlib import Path
from typing import TypedDict

import numpy as np

from examples.catalog_explorer import horizon_report
from examples.catalog.projection import interval_review, review_windows
from examples.qualification.horizon import TIMES, timing_study
from research import benchmarks
from research.tables import location, serialize
from imu_catalog import catalog
from imu_catalog.qualification import figure_comparison, horizon_evidence, profile_scope, repeated_studies
from imu_catalog.qualification.comparison import passes
from research.allan.validation.inputs import reconcile
from research.allan.models.run_scenarios import CHANNELS
from imu_catalog.qualification.transitions import native_moments


HERE = Path(__file__).parent
OUT = Path("artifacts/catalog-scales")


def compare(figure):
    """Aggregate readings independently per printed axis. Preserve holes and ambiguous labels."""
    if not figure:
        return {}
    return {
        label: dict(
            source_sha256=figure.source_sha256,
            first_s=a.tau_s[0],
            last_s=a.tau_s[-1],
            observed_over_model_last=a.observed_si[-1] / a.predicted_si[-1] if a.predicted_si else None,
            matching_brackets_s=a.matching_brackets(),
            reading_allowance_decades=a.reading_allowance_decades,
        )
        for label, a in figure.axes.items()
    }


def evidence_points(device, profile, figure):
    if not figure:
        return
    for axis, trace in figure.axes.items():
        for j, t in enumerate(trace.tau_s):
            result = trace.at(t)
            yield dict(
                device=device,
                profile=profile,
                sensor=figure.sensor,
                axis=axis,
                tau_s=t,
                observed_adev_si=trace.observed_si[j],
                source_lower95_si=trace.source_interval_si[j][0] if trace.source_interval_si else None,
                source_upper95_si=trace.source_interval_si[j][1] if trace.source_interval_si else None,
                predicted_adev_si=trace.predicted_si[j] if trace.predicted_si else None,
                observed_over_model=next(iter(result.observed_over_model), None),
                status=result.status,
                reading_allowance_decades=trace.reading_allowance_decades,
                provisional=figure.provisional,
                coordinate_check=figure.coordinate_check,
                extra_reading=t in trace.supplemental_s,
                edge_sensitive=result.edge_sensitive,
                edge_height_decades=trace.edge_height_decades if result.edge_sensitive else None,
                edge_position_decades=trace.edge_position_decades if result.edge_sensitive else None,
                printed_value=trace.printed_values[j],
                printed_unit=trace.printed_unit,
                printed_statistic=trace.printed_statistic,
                figure=figure.title,
                condition=figure.condition,
                source=figure.url,
                sha256=figure.source_sha256,
                shared_devices=list(figure.shared_devices),
            )


def largest(terms, statistic, j):
    active = {key: v[statistic][j] for key, v in terms.items() if v[statistic][j] > 0}
    return max(active, key=active.get) if active else None


def scale_checks(record, usage, windows, figure, cases):
    """The two time interpretations share a grid, never an evidence claim."""
    for w in windows:
        t = w["tau_s"]
        c = cases[str(w["requested_s"])]
        observed = figure.at(t) if figure else {}
        screened = any(lo <= t <= hi for lo, hi in record["separate_long_fit_intervals_s"])
        for j, label in enumerate("XYZ"):
            reading = observed.get(label)
            values = (
                asdict(reading)
                if reading
                else dict(
                    status="no figure"
                    if not figure
                    else "axis unspecified"
                    if "unspecified" in observed
                    else "axis absent",
                    times_s=[],
                    observed_over_model=[],
                )
            )
            # Do not replicate an unlabeled trace as three independent comparisons.
            yield dict(
                device=record["device"],
                profile=record["profile"],
                sensor=record["sensor"],
                axis=label,
                requested_s=w["requested_s"],
                actual_s=t,
                native_steps_per_average=w["native_samples"],
                prediction_adev_si=w["sigma"][0][j],
                simulation_adev_si=w["rms"][0][j],
                dominant_allan_term=largest(w["variance"], 0, j),
                observation=values["status"],
                edge_sensitive=values.get("edge_sensitive", False),
                compared_tau_s=list(values["times_s"]),
                observed_over_model=list(values["observed_over_model"]),
                source_bounds_over_model=list(values.get("source_bounds_over_model", ())),
                # Unnamed traces stay in agreement.csv and readings.csv, never on XYZ.
                reported_stability=usage.stability.xyz[j] if usage.stability else None,
                reported_stability_unit=usage.stability.unit if usage.stability else None,
                white_equal_residual_s=usage.stability.white_equal_s[j] if usage.stability else None,
                above_hypothetical_residual_scale=bool(t >= usage.stability.white_equal_s[j])
                if usage.stability
                else None,
                provisional=figure.provisional if figure else None,
                separate_long_fit_passes_sensor_screen=screened,
                prediction_integral_sigma_si=w["sigma"][1][j],
                simulation_integral_rms_si=w["rms"][1][j],
                dominant_integral_term=largest(w["variance"], 1, j),
                white_equivalent_offset_si=c.get("white_equivalent_offset_si", [None] * 3)[j],
                persistent_to_stationary_drift=c.get("persistent_to_stationary_drift", [None] * 3)[j],
                run_caution=usage.caution(t),
                physical_run_limit_s=record["physical_run_limit_s"],
            )


def independent_panels():
    for row in catalog.offerings():
        profiles = [row.profile]
        if horizon_evidence(row.device, row.profile).primary_fit_intervals_s:
            profiles.append("long-fit-v1")
        for profile in profiles:
            for panel in repeated_studies(row.device, profile):
                yield (
                    dict(
                        device=row.device,
                        profile=profile,
                        source=panel.url,
                        source_sha256=panel.source_sha256,
                        study=panel.title,
                        panel=panel.group,
                        sensor=panel.sensor,
                        axis=panel.axis,
                        sample_hz=panel.sample_hz,
                        record_s=panel.record_s,
                        condition=panel.condition,
                    ),
                    panel,
                )


def independent_readings():
    for meta, panel in independent_panels():
        for label, trace in panel.traces.items():
            for j, t in enumerate(trace.tau_s):
                local = trace.at(t)
                yield dict(
                    **meta,
                    line=label,
                    tau_s=t,
                    printed_value=trace.printed_values[j],
                    printed_unit=trace.printed_unit,
                    printed_statistic=panel.printed_statistic,
                    observed_adev_si=trace.observed_si[j],
                    predicted_adev_si=trace.predicted_si[j] if trace.predicted_si else None,
                    observed_over_prediction=next(iter(local.observed_over_model), None),
                    reading_allowance_decades=trace.reading_allowance_decades,
                    status=local.status,
                )


def independent_checks():
    for meta, panel in independent_panels():
        for t in TIMES:
            yield {**meta, "averaging_s": t, **asdict(panel.at(t))}


def agreement(name, profile, figures, scope):
    """One vote per profile, on all reported axes of both sensors at a common time.

    The all-axes count is separate. Partial and provisional evidence never
    becomes a complete measurement by repeating an axis or a shared curve.
    """
    panels = repeated_studies(name, profile)
    observed = [f for f in figures.values() if f]
    provisional = any(f.provisional for f in observed)
    named = len(observed) == 2 and all(set(f.axes) == set("XYZ") for f in observed)
    for t in TIMES:
        local = {k: f.at(t) if f else {} for k, f in figures.items()}
        points = [r for group in local.values() for r in group.values()]
        codes = {r.status for r in points}
        # A mixed case must never count as a match.
        low = bool(codes & {"underpredicts", "mixed"})
        high = bool(codes & {"overpredicts", "mixed"})
        if not observed:
            group = "panels_only" if panels else "no_trace"
        elif provisional:
            group = "provisional"
        elif len(observed) < 2:
            group = "one_sensor"
        elif "outside" in codes:
            group = "outside"
        elif "gap" in codes:
            group = "gap"
        elif "incomparable" in codes:
            group = "incomparable"
        elif any(x.edge_sensitive for x in points):
            group = "edge"
        elif low and high:
            group = "mixed"
        elif low:
            group = "low"
        elif high:
            group = "high"
        elif codes == {"close"}:
            group = "close"
        else:
            group = "borderline"
        ratios = [v for x in points for v in x.observed_over_model]
        yield dict(
            device=name,
            profile=profile,
            averaging_s=t,
            coverage=group,
            central_close=all(passes(x) for x in ratios) if group in ("close", "borderline", "mixed", "low", "high") else None,
            source_record_s=scope.source_record_s,
            source_whole_windows=scope.whole_windows(t),
            both_sensors_xyz=named,
            provisional=provisional,
            separate_panels=[asdict(s.at(t)) for s in panels],
            gyro={a: asdict(v) for a, v in local["gyro"].items()},
            accel={a: asdict(v) for a, v in local["accel"].items()},
            min_available_observed_over_model=min(ratios, default=None),
            max_available_observed_over_model=max(ratios, default=None),
            experimental_fit_central_sensors=[
                key for key, v in scope.primary_fit_intervals_s.items() if any(lo <= t <= hi for lo, hi in v)
            ],
            experimental_fit_coordinate_sensors=[
                key for key, v in scope.coordinate_fit_intervals_s.items() if any(lo <= t <= hi for lo, hi in v)
            ],
            experimental_fit_screened_sensors=[
                key for key, v in scope.alternative_intervals_s.items() if any(lo <= t <= hi for lo, hi in v)
            ],
            physical_run_limit_s=scope.physical_run_limit_s,
        )


def summary(agreements):
    for t in TIMES:
        rows = [r for r in agreements if r["averaging_s"] == t]
        counts = Counter(r["coverage"] for r in rows)
        if len(rows) != len(catalog.offerings()):
            raise ValueError("Incomplete scale review")
        results = ["low", "high", "mixed", "close", "borderline"]
        yield dict(
            averaging_s=t,
            total=len(rows),
            **{
                k: counts[k]
                for k in [
                    "no_trace",
                    "panels_only",
                    "one_sensor",
                    "provisional",
                    "outside",
                    "gap",
                    "incomparable",
                    "edge",
                    *results,
                ]
            },
            compared=sum(counts[k] for k in results),
            central_close=sum(r["central_close"] is True for r in rows),
            devices_compared=len({r["device"] for r in rows if r["coverage"] in results}),
            both_sensors_low=sum(
                r["coverage"] == "low"
                and all(any(p["status"] == "underpredicts" for p in r[key].values()) for key in ("gyro", "accel"))
                for r in rows
            ),
            compared_xyz=sum(r["both_sensors_xyz"] and r["coverage"] in results for r in rows),
            close_xyz=sum(r["both_sensors_xyz"] and r["coverage"] == "close" for r in rows),
            separate_experimental_both=sum(len(r["experimental_fit_screened_sensors"]) == 2 for r in rows),
            physical_duration_supported=sum(
                r["physical_run_limit_s"] is not None and r["physical_run_limit_s"] >= t for r in rows
            ),
        )


def inventory(*, checks=None, points=None, agreements=None, reviewed=False):
    """Join current evidence to the small numerical record or a freshly computed full run."""
    saved = benchmarks.reviewed().horizons if reviewed else None
    if saved is not None and checks is not None:
        raise ValueError("Detailed scale checks require a fresh numerical report")
    for row in catalog.offerings():
        device = catalog[row.device]
        seed = 117 if row.requires_seed else None
        profile = device.resolve(row.profile, seed=seed)
        report = None if saved is not None else horizon_report(row, profile)
        if saved is None and (not report or report["draw_seed"] != seed):
            raise ValueError(f"Regenerate numerical report for {row.device}/{row.profile}")
        scope = horizon_evidence(row.device, row.profile)
        use = profile_scope(row.device, row.profile, seed=seed)
        figures = {}
        for sensor, cfg in (("gyro", profile.config.gyroscope), ("accel", profile.config.accelerometer)):
            usage = getattr(use, sensor)
            source, n, k = reconcile(row, sensor, use, profile)
            fig = figure_comparison(row.device, row.profile, sensor=sensor)
            figures[sensor] = fig
            axes = compare(fig)
            if bool(axes) != (sensor in scope.figure_ranges_s):
                raise ValueError("Stale figure evidence")
            intervals = scope.alternative_intervals_s.get(sensor, [])
            if saved is not None:
                run=saved[f"{row.device}/{row.profile}"][sensor]
            else:
                windows = report["windows"][sensor]
                dt = profile.sample_period_s
                moments = review_windows(cfg, dt)
                for requested, window in zip(moments, windows, strict=True):
                    expected = moments[requested]
                    if requested != window["requested_s"] or expected.native_samples != window["native_samples"]:
                        raise ValueError("Saved window uses a different time grid")
                    np.testing.assert_allclose(expected.sigma, window["sigma"][:2], rtol=1e-12, atol=0)
                actual = interval_review(cfg, dt, moments, hardware=device.identity.kind == "hardware")
                if set(actual["terms"]) != set(usage.terms):
                    raise ValueError(f"Missing simulated term in {row.device}/{row.profile}/{sensor}")
                run=benchmarks.RunCheck(
                    native_simulation_s=report["native"]["duration_s"],
                largest_tested_tau_s=windows[-1]["tau_s"],
                max_relative_adev_error=max(
                    (
                        abs(emp / ref - 1)
                        for w in windows
                        for emp, ref in zip(w["rms"][0], w["sigma"][0], strict=True)
                        if ref
                    ),
                    default=None,
                ),
                )
            record = dict(
                vendor=device.identity.manufacturer or device.identity.vendor,
                device=row.device,
                profile=row.profile,
                sensor=sensor,
                draw_seed=seed,
                purpose=use.purpose,
                restriction=use.restriction,
                condition=use.condition,
                walk_statistic=use.walk_statistic,
                input_kind=use.noise_input,
                input_reference=source,
                input_source_device=use.source_inputs.source_device if use.source_inputs else None,
                input_source_access=use.source_inputs.access if use.source_inputs else None,
                input_condition=use.source_inputs.condition if use.source_inputs else None,
                input_url=use.source_inputs.url if use.source_inputs else None,
                input_digest=use.source_inputs.sha256 if use.source_inputs else None,
                white_below_typical_minimum_s=usage.white_below_minimum_s(),
                reference_density_si=n,
                reference_bias_walk_si=k,
                configured_density_si=list(usage.density_si),
                reported_stability=usage.stability.xyz if usage.stability else None,
                stability_unit=usage.stability.unit if usage.stability else None,
                stability_source=usage.stability.source if usage.stability else None,
                white_equal_residual_s=usage.stability.white_equal_s if usage.stability else None,
                missing_bias_dynamics=not bool(set(usage.terms) & {"drift", "flicker", "walk"})
                if usage.stability
                else None,
                operating_notes=[
                    f"{c.source_sha256 or c.url}#{c.page}/{c.kind}"
                    for c in scope.conditions
                    if c.sensor in ("both", sensor)
                ],
                rate_hz=row.output_hz,
                configured_range_si=usage.range_si,
                clipping=usage.clipping,
                quantization_si=usage.quantization_si,
                active_terms=list(usage.terms),
                correlation_s=usage.correlation_s,
                flicker_band_s=usage.flicker_band_s,
                basis=scope.basis,
                noise=row.noise_evidence.value,
                source_record_s=scope.source_record_s,
                figure=fig.title if fig else None,
                independent_panels=[
                    dict(
                        group=s.group,
                        axis=s.axis,
                        title=s.title,
                        source=s.url,
                        total=len(s.traces),
                        record_s=s.record_s,
                        condition=s.condition,
                    )
                    for s in repeated_studies(row.device, row.profile)
                    if s.sensor == sensor
                ],
                original_fit_intervals_s=scope.primary_fit_intervals_s.get(sensor, []),
                coordinate_fit_intervals_s=scope.coordinate_fit_intervals_s.get(sensor, []),
                figure_url=fig.url if fig else None,
                figure_condition=fig.condition if fig else None,
                provisional=fig.provisional if fig else None,
                figure_first_s=scope.figure_ranges_s.get(sensor, (None, None))[0],
                figure_last_s=scope.figure_ranges_s.get(sensor, (None, None))[1],
                **run.model_dump(),
                physical_run_limit_s=scope.physical_run_limit_s,
                active_screened_intervals_s=scope.screened_intervals_s.get(sensor, []),
                separate_long_fit_intervals_s=intervals,
                note=scope.note,
                sources=[str(s.url) for s in row.sources],
                figure_comparison=axes,
            )
            if checks is not None:
                checks.extend(scale_checks(record, usage, windows, fig, actual["cases"]))
            if points is not None:
                points.extend(evidence_points(row.device, row.profile, fig))
                if scope.primary_fit_intervals_s:
                    points.extend(
                        evidence_points(
                            row.device, "long-fit-v1", figure_comparison(row.device, "long-fit-v1", sensor=sensor)
                        )
                    )
            yield record
        if agreements is not None:
            agreements.extend(agreement(row.device, row.profile, figures, scope))


def scale_label(row):
    """A summary of matched printed brackets, never a claim of qualification."""
    primary = {
        "close": "Close" if row["both_sensors_xyz"] else "Close on unnamed axis",
        "low": "Model low",
        "high": "Model high",
        "mixed": "Mixed errors",
        "gap": "Gap",
        "incomparable": "Not comparable",
        "edge": "Near endpoint",
        "borderline": "Reading sensitive",
        "provisional": "Provisional",
        "no_trace": "No trace",
        "panels_only": "No primary figure",
        "outside": "Outside",
        "one_sensor": "Partial",
    }[row["coverage"]]
    panels = [s for s in row["separate_panels"] if s["available"]]
    if panels:
        if row["coverage"] in ("panels_only", "outside"):
            return "Separate study only"
        if any(s["available"] != s["close"] for s in panels):
            return primary + " / repeats differ"
    return primary


def quicklook(profiles, agreements):
    """One row per selectable configuration, with every requested scale visible."""
    cases = {(r["device"], r["profile"], r["averaging_s"]): r for r in agreements}
    if len(cases) != len(agreements):
        raise ValueError("Duplicate time check")
    records = {(r["device"], r["profile"], r["sensor"]): r for r in profiles}

    def label(t):
        if t < 60:
            return f"{t} s"
        return f"{t // 60} min" if t < 3600 else f"{t // 3600} h"

    for (name, profile, sensor), r in records.items():
        if sensor != "gyro":
            continue
        accel = records[name, profile, "accel"]
        rows = [cases[name, profile, t] for t in TIMES]
        yield {
            "Manufacturer": r["vendor"],
            "Device": name,
            "Profile": profile,
            "Use": r["purpose"],
            "Limitation": r["restriction"],
            "Hardware run duration": "No hardware claim" if r["basis"] == "reference" else "Unverified",
            "Evidence": r["basis"],
            "Condition": r["condition"],
            "Configured Hz": r["rate_hz"],
            "Gyro terms": ", ".join(r["active_terms"]) or "None",
            "Acceleration terms": ", ".join(accel["active_terms"]) or "None",
            **{f"Allan {label(t)}": scale_label(case) for t, case in zip(TIMES, rows, strict=True)},
            "Both sensors with reported XYZ": bool(rows[0]["both_sensors_xyz"]),
            "Gyro with stability but no evolving bias": r["missing_bias_dynamics"],
            "Acceleration with stability but no evolving bias": accel["missing_bias_dynamics"],
            "Reported record (s)": r["source_record_s"],
            "Source limitations": r["note"],
            "Gyro figure": r["figure_url"],
            "Acceleration figure": accel["figure_url"],
            "Other figures": " | ".join(
                dict.fromkeys(p["source"] for c in (r, accel) for p in c["independent_panels"])
            ),
            "Input basis": r["input_reference"],
            "Input source device": r["input_source_device"],
            "Source access": r["input_source_access"],
            "Source condition": r["input_condition"],
            "Input document": r["input_url"],
            "White gyro below typical Allan minimum after (s)": r["white_below_typical_minimum_s"],
            "Draw seed": r["draw_seed"],
        }


class TimingRow(TypedDict):
    """Per-axis standard deviations with one timing assumption varied, in the stated physical units."""

    device: str
    profile: str
    basis: str
    sensor: str
    axis: str
    rate_unit: str
    integral_unit: str
    nominal_seconds: int
    seconds: float
    sample_period_s: float
    samples: int
    stationary_rms: float
    test_correlation_s: int
    basis_deviation: float
    test_deviation: float
    deviation_ratio: float
    basis_integral_sd: float
    test_integral_sd: float
    integral_sd_ratio: float
    scope: str


def timing_rows() -> Iterator[TimingRow]:
    """Reallocate stationary variance at fixed time scales, separately for each selected or optional model."""
    from imu_catalog.qualification import load_ledger, run_scenario, stress_case

    for review in load_ledger().reviews:
        if review.decision == "reference":
            continue
        d, k = review.device, review.profile
        selected = catalog[d].resolve(k, seed=review.draw_seed)
        models = [("selected", selected.config, selected.sample_period_s, None)]
        for case in (run_scenario(d, k), stress_case(d, k)):
            if case:
                models.append((case.kind, case.document, case.document.sample_period_s, case.allan_window_s))
        for kind, cfg, dt, limits in models:
            for field, sensor in CHANNELS:
                axis = getattr(cfg, field)
                if axis.bias_correlation_time is None and not any(np.atleast_1d(axis.flicker_bias_std)):
                    continue
                for requested in (1, 60, 7200, 86400):
                    n = round(requested / dt)
                    if limits and not limits[0] <= n*dt <= limits[1]:
                        continue
                    ref = native_moments(axis, dt, n)
                    for test in timing_study(axis, dt, ref):
                        for i, label in enumerate("XYZ"):
                            if test["stationary_rms_si"][i] <= 0:
                                continue
                            yield TimingRow(
                                device=d, profile=k, basis=kind, sensor=sensor, axis=label,
                                rate_unit="rad/s" if sensor == "gyro" else "m/s²",
                                integral_unit="rad" if sensor == "gyro" else "m/s",
                                nominal_seconds=requested, seconds=ref.tau_s, sample_period_s=dt, samples=n,
                                stationary_rms=test["stationary_rms_si"][i], test_correlation_s=test["correlation_s"],
                                basis_deviation=float(ref.allan_deviation[i]), test_deviation=test["allan_si"][i],
                                deviation_ratio=test["allan_ratio"][i],
                                basis_integral_sd=float(ref.integral_sigma[i]), test_integral_sd=test["integral_si"][i],
                                integral_sd_ratio=test["integral_ratio"][i], scope="Timing sensitivity only",
                            )


def csv_bytes(rows) -> bytes:
    """Encode report rows identically for both exports, including nested coordinate arrays."""
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: json.dumps(v, allow_nan=False, separators=(",", ":"))
                if isinstance(v, (tuple, list, dict))
                else v
                for k, v in row.items()
            }
        )
    return stream.getvalue().encode("utf-8")


def write(rows, path: Path):
    path.write_bytes(csv_bytes(rows))


if __name__ == "__main__":
    from research.allan.capture import bmi085_guides
    from research.allan.validation import paired

    checks, points, agreements = [], [], []
    data = list(inventory(checks=checks, points=points, agreements=agreements))
    OUT.mkdir(parents=True, exist_ok=True)
    location("horizons").parent.mkdir(parents=True,exist_ok=True)
    location("horizons").write_bytes(serialize("horizons", data))
    write(data, OUT / "profiles.csv")
    write(checks, OUT / "scales.csv")
    write(list(timing_rows()), OUT / "bias_timing.csv")
    write(list(bmi085_guides.coefficients()), OUT / "bmi085_intercepts.csv")
    write(list(bmi085_guides.comparison()), OUT / "bmi085_replay.csv")
    for name, rows in paired.tables().items():
        write(rows, OUT / f"{name}.csv")
    write(points, OUT / "readings.csv")
    write(agreements, OUT / "agreement.csv")
    write(list(quicklook(data, agreements)), OUT / "quicklook.csv")
    write(list(independent_readings()), OUT / "independent_readings.csv")
    write(list(independent_checks()), OUT / "independent_checks.csv")
    write(list(summary(agreements)), OUT / "summary.csv")
    write(
        [
            dict(device=r.device, **asdict(note))
            for r in catalog.offerings()
            if r.profile == "nominal"
            for note in horizon_evidence(r.device).conditions
        ],
        OUT / "conditions.csv",
    )
    print(
        len(data),
        "profile and sensor assessments,",
        len(checks),
        "axis and time reviews,",
        len(points),
        "point comparisons",
    )
