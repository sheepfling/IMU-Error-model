"""Choose a reviewed model and explicitly compare one slow-error hypothesis."""

from dataclasses import dataclass, replace
from math import isfinite
from typing import Literal

from ..catalogs import Catalog, catalog
from imu_error_model.config import AxisValue, ImuConfig
from imu_error_model.profiles import LoadedProfile
from .analytical import prediction
from .classes import InstrumentClass, instrument_class
from .comparison import AxisTrace, passes
from .coverage import ModelCoverage, _coverage
from .engineering import growth_comparison, run_options, with_startup
from .ledger import ChannelEvidence, load_evidence
from .scenarios import RunScenario
from .transitions import native_moments


@dataclass(frozen=True)
class ReadingAgreement:
    """Consecutive comparable primary readings and the last usable source/model ratio.

    Intervals are in Allan averaging seconds. They exclude uncertain edge
    coordinates, gaps, provisional panels and isolated agreements. These
    descriptive checks affect neither independent repeat tests nor approval.
    """

    brackets_s: tuple[tuple[float, float], ...]
    last_s: float | None
    observed_over_model: float | None
####


def _agreement(trace: AxisTrace, record_s: float | None) -> ReadingAgreement:
    """Require agreement across the supplied vertical reading interval as well as its center."""
    eligible = []
    last = None
    ratio = None
    for t in trace.tau_s:
        local = trace.at(t)
        usable = local.usable_for_record(record_s)
        if usable:
            last = t
            ratio = local.observed_over_model[0]
        ####
        eligible.append(
            usable
            and all(
                passes(value, trace.reading_allowance_decades)
                for pair in local.source_bounds_over_model
                for value in pair
            )
        )
    ####
    if not trace.predicted_si:
        return ReadingAgreement((), None, None)
    ####
    # Leave ineligible coordinates in place to break brackets across them.
    brackets = trace.matching_brackets(eligible=tuple(eligible))
    return ReadingAgreement(tuple(brackets), last, ratio)
####


@dataclass(frozen=True)
class IntegratedSpread:
    """Additive XYZ standard deviations. Unwrapped radians and velocity in m/s."""

    angle_rad: tuple[float, ...]
    velocity_m_s: tuple[float, ...]
####


@dataclass(frozen=True)
class RunProjection:
    """An open-loop projection before clipping and rounding. Neither case is a bound."""

    elapsed_s: float
    native_samples: int
    selected: IntegratedSpread
    extended: IntegratedSpread | None
    startup_adjusted: bool
    physical_run_limit_s: float | None
####


@dataclass(frozen=True)
class ModelGuide:
    """One ledger draw, its actual evidence, and an optional six-axis drift sensitivity.

    selected.config is the unchanged advertised model. When present,
    extended.config tests continued bias growth. Its source and warning
    describe the assumptions. A better match on a training figure alone
    is insufficient to choose it as the default.
    """

    selected: LoadedProfile
    extended: RunScenario | None
    instrument: InstrumentClass
    coverage: ModelCoverage
    gyro: ChannelEvidence
    accel: ChannelEvidence

    def agreement(self, sensor: Literal["gyro", "accel"], *, extended: bool = False) -> dict[str, ReadingAgreement]:
        """Map printed axis names to primary checks. An unnamed trace stays unnamed."""
        if sensor not in ("gyro", "accel"):
            raise ValueError("Unknown sensor")
        ####
        if extended and self.extended is None:
            raise ValueError("No six-axis growth comparison for this profile")
        ####
        evidence = self.gyro if sensor == "gyro" else self.accel
        panel = evidence.figure
        if not panel or panel.provisional:
            return {}
        ####
        result = {}
        for axis, source in panel.axes.items():
            trace = source
            if extended and self.extended:
                y = prediction(self.extended.document, sensor, axis, source.tau_s)
                trace = replace(source, predicted_si=y)
            ####
            result[axis] = _agreement(trace, evidence.horizon.source_record_s)
        ####
        return result
    ####

    def project(
        self,
        duration_s: float,
        *,
        gyro_startup_rad_s: AxisValue | None = None,
        accel_startup_m_s2: AxisValue | None = None,
    ) -> RunProjection:
        """Compare additive integrated spreads at the closest native sample.

        Use a measured residual standard deviation only for independent
        startup error. Zero isolates a known initial offset. Thermal changes,
        filtering, fixed errors and navigation corrections are outside this calculation.
        """
        dt = self.selected.sample_period_s
        if not isfinite(duration_s) or duration_s < dt or duration_s > 86400:
            raise ValueError("Request a duration from one sample through 24 hours")
        ####
        count = round(duration_s / dt)
        base = self.selected.config

        def spread(case: RunScenario | None) -> IntegratedSpread:
            cfg: ImuConfig = with_startup(base, case, gyro_rad_s=gyro_startup_rad_s, accel_m_s2=accel_startup_m_s2)
            return IntegratedSpread(
                tuple(map(float, native_moments(cfg.gyroscope, dt, count).integral_sigma)),
                tuple(map(float, native_moments(cfg.accelerometer, dt, count).integral_sigma)),
            )
        ####

        other = None
        case = self.extended
        if case and case.examples[0].seconds <= count * dt <= case.examples[-1].seconds:
            other = spread(case)
        ####
        return RunProjection(
            count * dt,
            count,
            spread(None),
            other,
            gyro_startup_rad_s is not None or accel_startup_m_s2 is not None,
            self.coverage.physical_run_limit_s,
        )
    ####
####


def model_guide(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> ModelGuide:
    """Resolve both configurations and the source evidence for a reviewed hardware offering.

    Uses only the recorded parameter draw. Use resolve_for_horizon for a
    different draw, an experimental fit, or all available sensitivity cases.
    No scenario is borrowed from another profile. Review nominal separately
    when the requested offering isolates one error mechanism.
    """
    gyro = load_evidence(device, profile, sensor="gyro", index=index)
    accel = load_evidence(device, profile, sensor="accel", index=index)
    coverage = _coverage(gyro, accel, index=index)
    selected = index[device].resolve(profile, seed=coverage.draw_seed)
    cases = [case for case in run_options(device, profile, index=index).choices() if growth_comparison(case)]
    if len(cases) > 1:
        raise ValueError("Several six-axis comparisons need an explicit choice")
    ####
    return ModelGuide(
        selected, cases[0] if cases else None, instrument_class(device, index=index), coverage, gyro, accel
    )
####
