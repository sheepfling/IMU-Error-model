"""Flatten review records only at CSV boundaries. Retain the original public column order."""

from typing import TypeAlias

from imu_catalog.qualification import ReadingAgreement
from research.run_review import AxisEvidence, Decision, Projection, Replay

__all__ = ["CsvRow", "agreement_row", "decision_row", "projection_row", "replay_row"]

CsvRow: TypeAlias = dict[str, str | float | int | None]


def decision_row(choice: Decision) -> CsvRow:
    """Map each offering column to its value. Absent coverage leaves hardware fields blank."""
    record, guide = choice.record, choice.guide
    docs = record.sources.documents
    comparison = record.comparison
    return dict(
        family=record.identity.family,
        device=record.identity.device,
        profile=record.identity.profile,
        packaging=guide.instrument.packaging if guide else None,
        grade=guide.instrument.grade if guide else None,
        gyro_technology=guide.instrument.gyro if guide else None,
        accel_technology=guide.instrument.accel if guide else None,
        extended_kind=guide.extended.kind if guide and guide.extended else None,
        extended_warning=guide.extended.warning if guide and guide.extended else None,
        short_basis=guide.coverage.short_basis if guide else None,
        source_device=guide.coverage.source_device if guide else None,
        one_second_check=guide.coverage.short_check if guide else None,
        decision=comparison.decision,
        source_editions=len(docs),
        exact_archives=sum(bool(doc.exact_archives) for doc in docs),
        content_archives=sum(bool(doc.content_archive) for doc in docs),
        dated_git_paths=sum(bool(doc.origin_visit) for doc in docs),
        condition=comparison.condition,
        parameter_draw_seed=record.model.draw_seed,
        long_use=choice.long_use,
        **{f"six_axis_close_at_{t}s": " | ".join(roles) for t, roles in choice.six_axis_close.items()},
        separate_profile=choice.separate_profile,
        long_option=comparison.long_option,
        six_axis_walk_cases=" | ".join(comparison.growth_roles()),
        six_axis_dynamic_cases=" | ".join(choice.dynamic_cases),
        missing_dynamic_axes="; ".join(
            f"{role}: {', '.join(missing)}" for role, missing in choice.gaps.items() if missing
        ),
        physical_run_limit_s=comparison.horizon.physical_run_limit_s,
        restriction=guide.coverage.limitation if guide else comparison.reason,
        config_sha256=record.model.config_sha256,
    )
####


def projection_row(row: Projection) -> CsvRow:
    """Map one projection to CSV columns, keeping source times and ratios in matching order."""
    point, key = row.point, row.key
    return dict(
        device=key.device, profile=key.profile, seed=row.seed, role=key.role, kind=row.kind,
        sensor=key.sensor, axis=row.axis, requested_s=key.requested_s,
        native_samples=row.native_samples, elapsed_s=row.elapsed_s, integral_sigma=row.integral_sigma,
        known_startup_sigma=row.known_startup_sigma, independent_startup_sigma_si=row.independent_startup_sigma_si,
        independent_startup_basis=row.independent_startup_basis, startup_variance_fraction=row.startup_variance_fraction,
        integral_unit=row.integral_unit, averaging_s=row.elapsed_s, allan_deviation=row.allan_deviation,
        deviation_unit=row.deviation_unit, figure_check=point.status if point else None,
        reading_times_s=" | ".join(map(str, point.times_s)) if point else None,
        observed_over_continuous_model=" | ".join(map(str, point.observed_over_model)) if point else None,
        edge_sensitive=point.edge_sensitive if point else None, provisional=row.provisional, source_url=row.source_url,
        terms=" | ".join(row.terms) or "none", changes_white=row.changes_white, donor=row.donor,
        physical_run_limit_s=row.physical_run_limit_s, restriction=row.restriction,
    )
####


def replay_row(row: Replay) -> CsvRow:
    """Append ensemble statistics to the analytical window columns in the same SI units."""
    return dict(
        projection_row(row.projection), simulation_seed=row.simulation_seed, runs=row.runs,
        blocks_per_run=row.blocks_per_run, simulated_record_s=row.simulated_record_s,
        allan_ensemble_rms=row.allan_ensemble_rms, integral_ensemble_rms=row.integral_ensemble_rms,
    )
####


def _trace(prefix: str, result: ReadingAgreement | None) -> CsvRow:
    """Map a selected or extended trace to bracket and final ratio columns, blank when unavailable."""
    return {
        f"{prefix}_brackets_s": " | ".join(f"{lo}..{hi}" for lo, hi in result.brackets_s) if result else None,
        f"{prefix}_last_used_s": result.last_s if result else None,
        f"{prefix}_last_observed_over_model": result.observed_over_model if result else None,
    }
####


def agreement_row(row: AxisEvidence) -> CsvRow:
    """Map one recorded trace or absence to the published agreement columns."""
    return dict(
        device=row.device, profile=row.profile, sensor=row.sensor, axis=row.axis,
        status=row.status, source_sha256=row.source_sha256, record_s=row.record_s,
        first_reading_s=row.first_reading_s, last_reading_s=row.last_reading_s,
        **_trace("selected", row.selected), **_trace("extended", row.extended),
        extended_role=row.extended_role, separate_panels=row.separate_panels,
        physical_run_limit_s=row.physical_run_limit_s,
    )
####
