"""Compare each selected offering and its explicit long-duration alternatives in SI units."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from math import isclose
from typing import Final, Literal, NamedTuple, TypeAlias

import numpy as np

from examples.catalog.cases import alternative, restrict
from examples.catalog.terms import terms as process_terms
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import (
    InstrumentClass, LocalComparison, ModelGuide, ReadingAgreement, RunScenario, StressCase,
    figure_comparison, model_guide,
)
from imu_catalog.qualification.engineering import with_startup
from imu_catalog.qualification.scenarios import RunComparison
from imu_catalog.qualification.transitions import density_covariance, native_moments
from research.allan.validation.replay import integral_rtol
from research.contracts import ModelQualification, OptionRole
from research.index import Sensor
from research.ingestion import Review

__all__ = [
    "AxisEvidence", "Decision", "GuideSummary", "Inspection", "Projection", "Replay", "RunReview",
    "TraceAgreement", "WINDOWS", "WindowKey", "audit", "guide_summary", "inspect_profile",
]

WINDOWS: Final = (1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)
_SENSORS: Final[tuple[Sensor, Sensor]] = ("gyro", "accel")
_Use: TypeAlias = Literal["reference only", "noise isolation only", "configured dynamics",
                          "opt-in sensitivity only", "incomplete dynamics"]


class WindowKey(NamedTuple):
    """One XYZ comparison on a sensor's native grid. Field order also defines the replay seed."""

    device: str
    profile: str
    role: Literal["configured"] | OptionRole
    sensor: Sensor
    requested_s: int
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Projection:
    """Analytical SI moments at one native window. The optional reading retains its original brackets."""

    key: WindowKey
    seed: int | None
    kind: str
    axis: str
    native_samples: int
    elapsed_s: float
    integral_sigma: float
    known_startup_sigma: float
    independent_startup_sigma_si: float
    independent_startup_basis: str
    startup_variance_fraction: float | None
    allan_deviation: float
    point: LocalComparison | None
    provisional: bool | None
    source_url: str | None
    terms: tuple[str, ...]
    changes_white: bool
    donor: str | None
    physical_run_limit_s: float | None
    restriction: str

    @property
    def integral_unit(self) -> str:
        """Return the unit of both integrated standard deviations."""
        return "rad" if self.key.sensor == "gyro" else "m/s"
    ####

    @property
    def deviation_unit(self) -> str:
        """Return the unit of the rate or acceleration Allan deviation."""
        return "rad/s" if self.key.sensor == "gyro" else "m/s²"
    ####

    @property
    def figure_status(self) -> str:
        """Give precedence to source limitations over a local residual classification."""
        if self.provisional:
            return "provisional"
        ####
        if not self.point:
            return "no matched axis"
        ####
        return "edge sensitive" if self.point.edge_sensitive else self.point.status
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Replay:
    """One projection and its independent ensemble check, with identical SI units."""

    projection: Projection
    simulation_seed: int
    runs: int
    blocks_per_run: int
    simulated_record_s: float
    allan_ensemble_rms: float
    integral_ensemble_rms: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class TraceAgreement:
    """Local agreements keyed by the printed axis. Missing keys have no eligible comparison."""

    selected: Mapping[str, ReadingAgreement]
    extended: Mapping[str, ReadingAgreement]
####


@dataclass(frozen=True, slots=True, kw_only=True)
class GuideSummary:
    """Instrument and agreements shared by the offline site and evidence export."""

    instrument: InstrumentClass
    extended_role: str | None
    comparison_profile: str | None
    agreement: Mapping[Sensor, TraceAgreement]
####


@dataclass(frozen=True, slots=True, kw_only=True)
class AxisEvidence:
    """Comparison with one printed trace or one explicit absence for a sensor."""

    device: str
    profile: str
    sensor: Sensor
    axis: str | None
    status: Literal["no primary figure", "provisional", "primary"]
    source_sha256: str | None
    record_s: float | None
    first_reading_s: float | None
    last_reading_s: float | None
    selected: ReadingAgreement | None
    extended: ReadingAgreement | None
    extended_role: str | None
    separate_panels: int
    physical_run_limit_s: float | None
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Inspection:
    """Results for one profile. Each full-day role maps to the axes lacking any dynamic bias."""

    projections: tuple[Projection, ...]
    gaps: Mapping[str, tuple[str, ...]]
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Decision:
    """Retain the approved model, its guide and the per-role checks without changing the offering."""

    record: ModelQualification
    guide: ModelGuide | None
    long_use: _Use
    separate_profile: str | None
    six_axis_close: Mapping[int, tuple[str, ...]]
    gaps: Mapping[str, tuple[str, ...]]

    @property
    def key(self) -> tuple[str, str]:
        """Return the exact device and profile identifiers in catalog order."""
        return self.record.identity.device, self.record.identity.profile
    ####

    @property
    def dynamic_cases(self) -> tuple[str, ...]:
        """Return the full-day roles with dynamic bias on all axes, in inspection order."""
        return tuple(role for role, missing in self.gaps.items() if not missing)
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class RunReview:
    """One disposition per profile, analytical windows and checks per printed trace."""

    decisions: tuple[Decision, ...]
    projections: tuple[Projection, ...]
    agreement: tuple[AxisEvidence, ...]
####


def _examples(record: ModelQualification, case: RunScenario) -> dict[int, RunComparison]:
    """Map requested seconds to native-grid comparisons up to the case limit."""
    dt = record.model.sample_period_s
    if case.document.sample_period_s != dt or case.base_sha256 != record.model.config_sha256:
        raise ValueError("Comparison has a different sample period or base model")
    ####
    changed = any(
        not np.array_equal(density_covariance(proposed), density_covariance(original))
        for proposed, original in (
            (case.document.gyroscope, record.model.config.gyroscope),
            (case.document.accelerometer, record.model.config.accelerometer),
        )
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


def _check_integrals(sample: RunComparison, sensor: Sensor, original: AxisConfig, proposed: AxisConfig,
                     dt: float, count: int, integral: np.ndarray) -> None:
    """Compare both branches of the stored integral with the same analytical sample grid."""
    base = native_moments(original, dt, count).integral_sigma
    if sensor == "gyro":
        expected = sample.gyro_rad
        trial = sample.scenario_gyro_rad
    else:
        expected = sample.accel_m_s
        trial = sample.scenario_accel_m_s
    ####
    if not np.allclose(base, expected, rtol=integral_rtol(original, dt, sample.seconds), atol=0):
        raise ValueError(f"Configured {sensor} integral changed at {sample.seconds} s")
    ####
    if not np.allclose(integral, trial, rtol=integral_rtol(proposed, dt, sample.seconds), atol=0):
        raise ValueError(f"Scenario {sensor} integral changed at {sample.seconds} s")
    ####
####


def inspect_profile(record: ModelQualification, *, windows: tuple[int, ...] = WINDOWS) -> Inspection:
    """Resolve SI projections and full-day gaps for each role without substituting a different profile.

    Each requested duration yields XYZ for both channels where the role covers that duration.
    A constant startup offset cannot fill a dynamic bias gap.
    """
    if not windows or any(s <= 0 for s in windows) or len(set(windows)) != len(windows):
        raise ValueError("Expected unique positive durations")
    ####
    output: list[Projection] = []
    dt = record.model.sample_period_s
    gaps: dict[str, list[str]] = {}
    cases: dict[Literal["configured"] | OptionRole, RunScenario | None] = {"configured": None}
    for role, option in record.comparison.opt_in.items():
        if isinstance(option, RunScenario):
            cases[role] = option
        ####
    ####
    descriptions = catalog[record.identity.device].describe(record.identity.profile)
    panels = {
        key: figure_comparison(record.identity.device, record.identity.profile, sensor=key) for key in _SENSORS
    }
    for role, case in cases.items():
        samples = _examples(record, case) if case else {}
        known = with_startup(record.model.config, case, gyro_rad_s=0., accel_m_s2=0.)
        if WINDOWS[-1] in windows and (case is None or WINDOWS[-1] in samples):
            gaps[role] = []
        ####
        selected = record.model.config
        proposed = case.config if case else selected
        for sensor in _SENSORS:
            if sensor == "gyro":
                axis, original, calibrated = proposed.gyroscope, selected.gyroscope, known.gyroscope
            else:
                axis, original, calibrated = proposed.accelerometer, selected.accelerometer, known.accelerometer
            ####
            initial = np.broadcast_to(original.turn_on_bias_std, 3)
            startup_basis = process_terms(original, sensor, descriptions, record.evidence.noise_input)["turn_on"]
            for seconds in samples if case else windows:
                count = round(seconds / dt)
                block = native_moments(axis, dt, count)
                sigma = block.sigma
                if not np.isfinite(sigma).all():
                    raise ValueError(f"Nonfinite projection for {record.identity.device}/{role}")
                ####
                if case:
                    _check_integrals(samples[seconds], sensor, original, axis, dt, count, sigma[1])
                ####
                if seconds not in windows:
                    continue
                ####
                # Remove only the original independent turn-on variance. Test
                # that frozen initial drift remains in the comparison.
                residual = native_moments(calibrated, dt, count).integral_sigma
                independent = (initial*block.tau_s)**2
                if not np.allclose(sigma[1]**2,residual**2+independent,rtol=1e-11,atol=0.):
                    raise ValueError("Startup decomposition changed the slow process")
                ####
                for i, label in enumerate("XYZ"):
                    terms = tuple(name for name, values in block.variance.items() if values[1][i] > 0)
                    dynamic = set(terms) & {"drift", "walk", "flicker"}
                    if seconds == 86400 and not dynamic:
                        gaps[role].append(f"{sensor} {label}")
                    ####
                    panel = panels[sensor]
                    trace = panel.axes.get(label) if panel else None
                    point = None
                    if trace:
                        target, limits = alternative(trace, sensor, label, case) if case else (trace, None)
                        point = restrict(target, block.tau_s, limits)
                    ####
                    output.append(Projection(
                        key=WindowKey(record.identity.device, record.identity.profile, role, sensor, seconds),
                        seed=record.model.draw_seed,
                        kind=case.kind if case else record.comparison.decision,
                        axis=label,
                        native_samples=count,
                        elapsed_s=block.tau_s,
                        integral_sigma=float(sigma[1, i]),
                        known_startup_sigma=float(residual[i]),
                        independent_startup_sigma_si=float(initial[i]),
                        independent_startup_basis=startup_basis if initial[i] else "disabled · zero",
                        startup_variance_fraction=(
                            min(1., float(independent[i] / sigma[1, i] ** 2)) if sigma[1, i] > 0 else None
                        ),
                        allan_deviation=float(sigma[0, i]),
                        point=point,
                        provisional=panel.provisional if panel else None,
                        source_url=panel.url if panel else None,
                        terms=terms,
                        changes_white=case.changes_white_input if case else False,
                        donor=case.donor_device if isinstance(case, StressCase) else None,
                        physical_run_limit_s=(case.physical_run_limit_s if case else
                                              record.comparison.horizon.physical_run_limit_s),
                        restriction=case.warning if case else record.comparison.restriction,
                    ))
                ####
            ####
        ####
    ####
    return Inspection(projections=tuple(output), gaps={role: tuple(missing) for role, missing in gaps.items()})
####


def guide_summary(record: ModelQualification, guide: ModelGuide) -> GuideSummary:
    """Bind the website and review tables to the exact source and run configurations."""
    options = record.comparison.growth_roles()
    extended = options[0] if options else None
    if (len(options) > 1 or record.model.config != guide.selected.config
            or guide.coverage.draw_seed != record.model.draw_seed
            or (record.comparison.opt_in[extended] if extended else None) != guide.extended):
        raise ValueError("Model guide and intake decision disagree")
    ####
    return GuideSummary(
        instrument=guide.instrument,
        extended_role=extended,
        comparison_profile="nominal" if record.comparison.long_option == "isolation" else None,
        agreement={
            sensor: TraceAgreement(
                selected=guide.agreement(sensor),
                extended=guide.agreement(sensor, extended=True) if extended else {},
            )
            for sensor in _SENSORS
        },
    )
####


def _source_rows(guide: ModelGuide, summary: GuideSummary) -> Iterator[AxisEvidence]:
    """Yield source checks in printed axis order. Preserve an anonymous trace as one trace."""
    for sensor in _SENSORS:
        evidence = guide.gyro if sensor == "gyro" else guide.accel
        panel = evidence.figure
        checks = summary.agreement[sensor]
        for axis in panel.axes if panel else (None,):
            trace = panel.axes[axis] if panel and axis is not None else None
            yield AxisEvidence(
                device=guide.coverage.device, profile=guide.coverage.profile, sensor=sensor, axis=axis,
                status="no primary figure" if not panel else ("provisional" if panel.provisional else "primary"),
                source_sha256=panel.source_sha256 if panel else None,
                record_s=evidence.horizon.source_record_s if panel else None,
                first_reading_s=trace.tau_s[0] if trace else None,
                last_reading_s=trace.tau_s[-1] if trace else None,
                selected=checks.selected.get(axis) if axis is not None else None,
                extended=checks.extended.get(axis) if axis is not None else None,
                extended_role=summary.extended_role, separate_panels=len(evidence.repeats),
                physical_run_limit_s=guide.coverage.physical_run_limit_s,
            )
        ####
    ####
####


def audit(checked: Review) -> RunReview:
    """Review each accepted offering once, keeping noise isolation separate from nominal cases."""
    if {(r.device, r.profile) for r in checked.evidence.reviews} != checked.profiles.keys():
        raise ValueError("Run review and accepted offerings differ")
    ####
    projections: list[Projection] = []
    decisions: list[Decision] = []
    agreement: list[AxisEvidence] = []
    for key, record in sorted(checked.profiles.items()):
        name, profile = key
        inspected = inspect_profile(record)
        projections.extend(inspected.projections)
        gaps = inspected.gaps
        close = Counter(
            (row.key.requested_s, row.key.role)
            for row in inspected.projections if row.figure_status == "close"
        )
        use: _Use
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
        guide = model_guide(name, profile) if option != "reference" else None
        if guide:
            agreement.extend(_source_rows(guide, guide_summary(record, guide)))
        ####
        decisions.append(Decision(
            record=record, guide=guide, long_use=use, separate_profile=sibling, gaps=gaps,
            six_axis_close={
                t: tuple(role for (seconds, role), count in close.items() if seconds == t and count == 6)
                for t in (1, 7200, 86400)
            },
        ))
    ####
    return RunReview(decisions=tuple(decisions), projections=tuple(projections), agreement=tuple(agreement))
####
