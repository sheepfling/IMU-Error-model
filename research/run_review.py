"""Check the two uses of each accepted offering, with no automatic model substitutions."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import isclose
from typing import TYPE_CHECKING

import numpy as np

from examples.catalog.cases import alternative, restrict
from examples.catalog.projection import native_window
from examples.qualification.horizon import density_covariance
from imu_error_model.qualification import RunScenario, StressCase, figure_comparison
from imu_error_model.qualification.scenarios import RunComparison
from research.allan.validation.closeout import rows
from research.allan.validation.replay import integral_rtol
from research.contracts import ModelQualification

if TYPE_CHECKING:
    from research.ingestion import Review
####

CHANNELS = (("gyro", "gyroscope", "gyro_rad"), ("accel", "accelerometer", "accel_m_s"))
WINDOWS = (1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)


@dataclass
class RunReview:
    """One disposition per profile plus per-axis results at explicitly computed durations."""

    decisions: list[dict]
    projections: list[dict]
####


def _examples(record: ModelQualification, case: RunScenario) -> dict[int, RunComparison]:
    """Index stored samples on their native grid, retaining any explicit upper window."""
    dt = record.model.sample_period_s
    if case.document.sample_period_s != dt or case.base_sha256 != record.model.config_sha256:
        raise ValueError("Comparison has a different sample period or base model")
    ####
    changed = any(
        not np.array_equal(
            density_covariance(getattr(case.document, field)), density_covariance(getattr(record.model.config, field))
        )
        for _, field, _ in CHANNELS
    )
    if changed != case.changes_white_input:
        raise ValueError("White-noise covariance change disagrees with the scenario label")
    ####
    expected = [t for t in WINDOWS if not case.allan_window_s or t <= case.allan_window_s[1]]
    result = {}
    for seconds, example in zip(expected, case.examples, strict=True):
        if not isclose(example.seconds, dt * round(seconds / dt), rel_tol=1e-12):
            raise ValueError("Unexpected elapsed comparison time")
        ####
        result[seconds] = example
    ####
    return result
####


def _inspect(
    record: ModelQualification, output: list[dict], *, windows: tuple[int, ...] = (1, 7200, 86400)
) -> dict[str, list[str]]:
    """Map each day-long option to axes lacking time-varying bias. A turn-on offset cannot fill a gap."""
    dt = record.model.sample_period_s
    gaps: dict[str, list[str]] = {}
    cases: dict[str, RunScenario | None] = {"configured": None}
    for role, option in record.comparison.opt_in.items():
        if isinstance(option, RunScenario):
            cases[role] = option
        ####
    ####
    panels = {
        key: figure_comparison(record.identity.device, record.identity.profile, sensor=key) for key in ("gyro", "accel")
    }
    for role, case in cases.items():
        samples = _examples(record, case) if case else {}
        if case is None or WINDOWS[-1] in samples:
            gaps[role] = []
        ####
        for sensor, field, attr in CHANNELS:
            axis = getattr(case.document if case else record.model.config, field)
            for seconds in samples if case else windows:
                count = round(seconds / dt)
                block = native_window(axis, dt, count)
                sigma = np.asarray(block["sigma"])
                if not np.isfinite(sigma).all():
                    raise ValueError(f"Nonfinite projection for {record.identity.device}/{role}")
                ####
                if case:
                    sample = samples[seconds]
                    original = getattr(record.model.config, field)
                    baseline = native_window(original, dt, count)
                    for config, values, key in ((original, baseline["sigma"][1], attr), (axis, sigma[1], "scenario_" + attr)):
                        tolerance = integral_rtol(config, dt, sample.seconds)
                        if not np.allclose(values, getattr(sample, key), rtol=tolerance, atol=0):
                            raise ValueError(f"{record.identity.device}/{role} changed {key} at {sample.seconds} s")
                        ####
                    ####
                ####
                if seconds not in windows:
                    continue
                ####
                for i, label in enumerate("XYZ"):
                    terms = [name for name, values in block["variance"].items() if values[1][i] > 0]
                    dynamic = set(terms) & {"drift", "walk", "flicker"}
                    if seconds == 86400 and not dynamic:
                        gaps[role].append(f"{sensor} {label}")
                    ####
                    panel = panels[sensor]
                    trace = panel.axes.get(label) if panel else None
                    point = None
                    if trace:
                        target, limits = alternative(trace, sensor, label, case) if case else (trace, None)
                        point = restrict(target, block["tau_s"], limits)
                    ####
                    output.append(
                        dict(
                            device=record.identity.device,
                            profile=record.identity.profile,
                            seed=record.model.draw_seed,
                            role=role,
                            kind=case.kind if case else record.comparison.decision,
                            sensor=sensor,
                            axis=label,
                            requested_s=seconds,
                            native_samples=count,
                            elapsed_s=block["tau_s"],
                            integral_sigma=float(sigma[1, i]),
                            integral_unit="rad" if sensor == "gyro" else "m/s",
                            averaging_s=block["tau_s"],
                            allan_deviation=float(sigma[0, i]),
                            deviation_unit="rad/s" if sensor == "gyro" else "m/s²",
                            figure_check=point.status if point else None,
                            reading_times_s=" | ".join(map(str, point.times_s)) if point else None,
                            observed_over_continuous_model=" | ".join(map(str, point.observed_over_model))
                            if point
                            else None,
                            edge_sensitive=point.edge_sensitive if point else None,
                            provisional=panel.provisional if panel else None,
                            source_url=panel.url if panel else None,
                            terms=" | ".join(terms) or "none",
                            changes_white=case.changes_white_input if case else False,
                            donor=case.donor_device if isinstance(case, StressCase) else None,
                            physical_run_limit_s=case.physical_run_limit_s
                            if case
                            else record.comparison.horizon.physical_run_limit_s,
                            restriction=case.warning if case else record.comparison.restriction,
                        )
                    )
                ####
            ####
        ####
    ####
    return gaps
####


def audit(checked: Review) -> RunReview:
    """Resolve each profile independently. Report an isolation profile's sibling without borrowing its terms."""
    coverage = {(r["device"], r["profile"]): r for r in rows()}
    if coverage.keys() != checked.profiles.keys():
        raise ValueError("Run review and accepted offerings differ")
    ####
    projections: list[dict] = []
    decisions = []
    for key, record in sorted(checked.profiles.items()):
        name, profile = key
        evidence = coverage[key]
        start = len(projections)
        gaps = _inspect(record, projections)
        close = Counter(
            (row["requested_s"], row["role"])
            for row in projections[start:]
            if row["figure_check"] == "close" and not row["provisional"] and not row["edge_sensitive"]
        )
        docs = record.sources.documents
        option = record.comparison.long_option
        sibling = None
        if option == "reference":
            use = "reference only"
        elif option == "isolation":
            nominal = checked.profiles[name, "nominal"]
            if nominal.comparison.long_option in ("isolation", "reference", "open"):
                raise ValueError(f"Missing separate nominal comparison for {name}")
            ####
            sibling = f"{name}/nominal"
            use = "noise isolation only"
        elif not gaps["configured"]:
            use = "configured dynamics"
        elif any(not missing for missing in gaps.values()):
            use = "opt-in sensitivity only"
        else:
            use = "incomplete dynamics"
        ####
        decisions.append(
            dict(
                family=record.identity.family,
                device=name,
                profile=profile,
                short_basis=evidence["short_input"],
                source_device=evidence["source_device"],
                one_second_check=evidence["one_second_check"],
                decision=record.comparison.decision,
                source_editions=len(docs),
                exact_archives=sum(bool(doc.exact_archives) for doc in docs),
                condition=record.comparison.condition,
                parameter_draw_seed=record.model.draw_seed,
                long_use=use,
                **{
                    f"six_axis_close_at_{t}s": " | ".join(
                        role for (seconds, role), count in close.items() if seconds == t and count == 6
                    )
                    for t in (1, 7200, 86400)
                },
                separate_profile=sibling,
                long_option=option,
                six_axis_dynamic_cases=" | ".join(role for role, missing in gaps.items() if not missing),
                missing_dynamic_axes="; ".join(
                    f"{role}: {', '.join(missing)}" for role, missing in gaps.items() if missing
                ),
                physical_run_limit_s=record.comparison.horizon.physical_run_limit_s,
                restriction=evidence["restriction"],
                config_sha256=record.model.config_sha256,
            )
        )
    ####
    return RunReview(decisions, projections)
####
