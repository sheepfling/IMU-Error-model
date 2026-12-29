"""Compare frozen catalog predictions against separately captured hardware studies.

Flag reuse of the Hou coefficient. The slow HG1700 trial changes
only the assumed correlation time for comparison on Z. Its source is a
different statistic on an unspecified unit. It is never a catalog profile.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from hashlib import sha256
from math import log10
from types import MappingProxyType
from typing import Final
from zlib import crc32

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, simulate_window
from imu_error_model import AxisConfig, ImuConfig
from imu_catalog.qualification import model_guide
from imu_catalog.qualification.analytical import components, prediction
from imu_catalog.qualification.engineering import with_startup
from imu_catalog.qualification.transitions import native_moments
from research.allan.capture.field_records import FieldData
from research.allan.capture.field_units import digitize
from research.run_export import CsvRow
from .drift import WalkInterval, interval
from .events import Diagnostic, diagnostic
from .forecast import Errors, Point
from .holdout import errors
from .panels import ReadingSet, honeywell

__all__ = [
    "CPT7", "Comparison", "FieldStudy", "HOURS", "Match", "PairedReading", "Projection", "RING_LASER", "Score",
    "TACTICAL", "Trial", "Window", "comparisons", "horizons", "simulated_window", "study", "trials",
]

TACTICAL: Final = ("hg1700ag58", "hg1700ag59", "hg1700ag60", "hg1700ag61", "hg1700ag71")
RING_LASER: Final = (*TACTICAL, "hg5700aa01", "hg5700ba01", "hg5700ca01", "hg9900")
# Both CPT7 generations can report 100 Hz. The stream does not establish the suffix.
CPT7: Final = ("hg4930an01", "hg4930an04")
HOURS: Final = (2, 4, 8, 12, 24)


@dataclass(frozen=True, slots=True, kw_only=True)
class Trial:
    """A frozen configuration and the provenance of the comparison it represents."""

    role: str
    config: ImuConfig
    dt: float
    basis: str
    source_sha256: str | None = None
    assumption: str = "Stationary additive model. No independent elapsed-time qualification."
####




def trials(device: str, sensor: str, axis: str, field: FieldData) -> list[Trial]:
    """Keep both catalog cases frozen. Only test the longer correlations on the reported HG1700 axis."""
    guide = model_guide(device)
    base, extension = guide.selected.config, guide.extended
    dt = guide.selected.sample_period_s
    if not extension or extension.allan_window_s or extension.document.sample_period_s != dt:
        raise ValueError(f"Recheck the unbounded comparison and native rate for {device}")
    ####
    result = [
        Trial(role="configured", config=base, dt=dt, basis="Catalog nominal"),
        Trial(
            role="growth", config=extension.config, dt=dt, basis=extension.label + " · " + extension.source,
            assumption=extension.warning,
        ),
    ]
    if device in TACTICAL and axis == "Z":
        (row,) = (f for f in field.nassar if f.sensor == sensor and f.axis == axis)
        attr = "gyroscope" if sensor == "gyro" else "accelerometer"
        channel = base.gyroscope if sensor == "gyro" else base.accelerometer
        if not channel.bias_correlation_time or not np.any(channel.bias_std):
            raise ValueError("The correlation trial requires existing stationary drift")
        ####
        # AxisConfig has a single correlation time. Only the Z marginal is scored or projected.
        variant = channel.model_copy(update={"bias_correlation_time": row.reported_correlation_s})
        cfg = base.model_copy(update={attr: variant})
        result.append(
            Trial(
                role="lag_trial",
                config=cfg,
                dt=dt,
                basis="Nassar Fig. " + row.figure + " · fixed stationary spread, grade unknown",
                source_sha256=row.sha256,
                assumption=(
                    "Z marginal only. The family correlation estimate is approximate and does not identify "
                    "the drift amplitude."
                ),
            )
        )
    ####
    return result
####




@dataclass(frozen=True, slots=True, kw_only=True)
class _Study:
    """Source readings, the comparison target and the scope of the hardware match."""

    source: ReadingSet
    device: str
    scope: str
    rate_hz: float
####


def _stream_sets(data: FieldData, sensor: str) -> list[_Study]:
    """Pair stream readings with comparison IDs, scope and reported stream rate."""
    output = []
    for stream, record in data.boxi.items():
        lines = record.deviation_si[sensor]
        axes = {
            axis: tuple(Point(t, v, v, v, 0.0) for t, v in zip(record.tau_s, values, strict=True))
            for axis, values in lines.items()
        }
        source = ReadingSet(stream, record.sha256, record.url, record.record_s, axes)
        scopes = {
            "cpt7": "family only · suffix unknown",
            "adis": "exact part · different output rate · possible level change",
            "alphasense": "camera assembly · same chip",
            "livox": "conditional raw topic × 9.806"
            if sensor == "accel"
            else "original LiDAR stream · revised calibration",
        }
        for device in CPT7 if stream == "cpt7" else record.devices:
            output.append(_Study(source=source, device=device, scope=scopes[stream], rate_hz=record.sample_hz))
        ####
    ####
    for label in ("Hou", "Yi"):
        study = honeywell(label, sensor)
        for name in TACTICAL:
            output.append(_Study(source=study, device=name, scope="family only · suffix unknown", rate_hz=100.0))
        ####
    ####
    return output
####




@dataclass(frozen=True, slots=True, kw_only=True)
class Match:
    """One source and modeled axis. No comparison here validates a physical run length."""

    study: str
    device: str
    profile: str
    sensor: str
    axis: str
    role: str
    unit: str
    scope: str
    study_rate_hz: float
    catalog_period_s: float
    record_s: float | None
    terms: str
    correlation_s: float | None
    uses_same_study: bool
    source_sha256: str
    source_url: str
    config_sha256: str
    basis: str
    assumption: str
    lag_source_sha256: str | None
    physical_run_limit_s: None = None
####


@dataclass(frozen=True, slots=True, kw_only=True)
class PairedReading:
    """A source point, the model deviation and its active additive variances in squared SI units."""

    match: Match
    observed: Point
    predicted: float
    variances: Mapping[str, float]

    def row(self) -> CsvRow:
        """Flatten the pair for CSV. Blank variance columns indicate omitted mechanisms."""
        low, high = self.observed.limits
        return dict(
            **asdict(self.match),
            tau_s=self.observed.t,
            observed=self.observed.y,
            reading_low=low,
            reading_high=high,
            predicted=self.predicted,
            signed_decades=log10(self.predicted / self.observed.y),
            **{f"variance_{key}": self.variances.get(key) for key in "WFGR"},
        )
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Score:
    """Marginal agreement and feasibility of varying just the walk coefficient over one interval."""

    region: str
    errors: Errors
    walk: WalkInterval
    last: PairedReading

    @property
    def last_complete_windows(self) -> int | None:
        """Count whole intervals at the last averaging time when recording duration is documented."""
        duration = self.last.match.record_s
        return int(duration // self.last.observed.t) if duration is not None else None
    ####

    @property
    def last_ratio(self) -> float:
        """Return prediction divided by reading. Values below one indicate underprediction."""
        return self.last.predicted / self.last.observed.y
    ####

    def row(self) -> CsvRow:
        """Serialize one axis and region with a separate column for each feasibility constraint."""
        return dict(
            **asdict(self.last.match),
            region=self.region,
            **asdict(self.errors),
            walk_q_si=self.walk.q_si,
            walk_feasible=self.walk.feasible,
            walk_required_min_si=self.walk.required_min_si,
            walk_allowed_max_si=self.walk.allowed_max_si,
            walk_non_walk_already_high=self.walk.non_walk_already_high,
            walk_lower_at_s=self.walk.lower_at_s,
            walk_upper_at_s=self.walk.upper_at_s,
            last_observed_si=self.last.observed.y,
            last_prediction_si=self.last.predicted,
            last_complete_windows=self.last_complete_windows,
            last_prediction_over_observed=self.last_ratio,
        )
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Comparison:
    """Per-axis scores and the underlying observations, in study and averaging-time order."""

    scores: tuple[Score, ...]
    paired: tuple[PairedReading, ...]
####


def _axis(
    probe: _Study, case: Trial, sensor: str, axis: str, samples: tuple[Point, ...]
) -> tuple[PairedReading, ...]:
    """Pair unchanged readings with an analytical prediction at each original averaging time."""
    source = probe.source
    times = tuple(p.t for p in samples)
    if source.record_s is not None and max(times) * 2 > source.record_s:
        raise ValueError("Two Allan blocks exceed the stated record")
    ####
    predicted = prediction(case.config, sensor, axis, times)
    channel = case.config.gyroscope if sensor == "gyro" else case.config.accelerometer
    parts = components(channel, np.asarray(times))
    variances = {
        key: np.broadcast_to(value, (3, len(times)))["XYZ".index(axis)] for key, value in parts.items()
    }
    # Hou's accelerometer K participates in the growth case. It is not a fresh test on Hou.
    match = Match(
        study=source.label,
        device=probe.device,
        profile="nominal",
        sensor=sensor,
        axis=axis,
        role=case.role,
        unit="rad/s" if sensor == "gyro" else "m/s²",
        scope=probe.scope,
        study_rate_hz=probe.rate_hz,
        catalog_period_s=case.dt,
        record_s=source.record_s,
        terms="".join(variances),
        correlation_s=channel.bias_correlation_time,
        uses_same_study=source.label == "Hou" and case.role == "growth" and sensor == "accel",
        source_sha256=source.digest,
        source_url=source.source,
        config_sha256=sha256(case.config.model_dump_json().encode()).hexdigest(),
        basis=case.basis,
        assumption=case.assumption,
        lag_source_sha256=case.source_sha256,
    )
    return tuple(
        PairedReading(
            match=match, observed=point, predicted=y,
            variances=MappingProxyType({k: float(v[i]) for k, v in variances.items()}),
        )
        for i, (point, y) in enumerate(zip(samples, predicted, strict=True))
    )
####


def _scores(pairs: tuple[PairedReading, ...]) -> list[Score]:
    """Score all matched points and each nonempty time band, leaving other variances fixed."""
    fixed = np.array([sum(v for k, v in p.variances.items() if k != "R") for p in pairs])
    current_q = float(np.sqrt(3 * pairs[0].variances.get("R", 0.0) / pairs[0].observed.t))
    scores = []
    for name, start, end in (
        ("all", 0, np.inf),
        ("below_100", 0, 100),
        ("100_to_1000", 100, 1000),
        ("from_1000", 1000, np.inf),
    ):
        chosen = [j for j, p in enumerate(pairs) if start <= p.observed.t < end]
        if not chosen:
            continue
        ####
        line = tuple(pairs[j].observed for j in chosen)
        values = np.asarray([pairs[j].predicted for j in chosen])
        # A free walk drive cannot repair a fixed term that is already too high.
        scores.append(Score(
            region=name,
            errors=errors(line, values, pairs[0].match.record_s),
            walk=interval(line, fixed[chosen], current_q, robust=False),
            last=pairs[chosen[-1]],
        ))
    ####
    return scores
####


def comparisons(data: FieldData) -> Comparison:
    """Score each source and case separately without pooling repeats or unassigned studies."""
    scores, raw = [], []
    for sensor in ("gyro", "accel"):
        for probe in _stream_sets(data, sensor):
            for axis, samples in probe.source.traces.items():
                for case in trials(probe.device, sensor, axis, data):
                    pairs = _axis(probe, case, sensor, axis, samples)
                    raw.extend(pairs)
                    scores.extend(_scores(pairs))
                ####
            ####
        ####
    ####
    return Comparison(scores=tuple(scores), paired=tuple(raw))
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Window:
    """Numerical check of the Allan and integrated errors at a single native-grid time scale."""

    requested_h: int
    native_period_s: float
    native_samples: int
    integral_unit: str
    elapsed_s: float
    integral_sigma: float
    simulation_integral_rms: float
    allan_unit: str
    tau_s: float
    allan_deviation: float
    simulation_allan_rms: float
    simulation_record_s: float
    seed: int
    runs: int
    blocks: int
    physical_run_limit_s: None
####


def simulated_window(ch: AxisConfig, axis: int, dt: float, hours: int, seed: int, sensor: str) -> Window:
    """Check one analytical channel against native-grid block draws. Report Allan and integral separately."""
    count = round(hours * 3600 / dt)
    theory = native_moments(ch, dt, count)
    sample = simulate_window(ch, dt, count, np.random.default_rng(seed))
    np.testing.assert_allclose(theory.sigma, sample.sigma[:2], rtol=1e-12, atol=0)
    return Window(
        requested_h=hours,
        native_period_s=dt,
        native_samples=count,
        integral_unit="rad" if sensor == "gyro" else "m/s",
        elapsed_s=count * dt,
        integral_sigma=float(theory.integral_sigma[axis]),
        simulation_integral_rms=float(sample.rms[1, axis]),
        allan_unit="rad/s" if sensor == "gyro" else "m/s²",
        tau_s=count * dt,
        allan_deviation=float(theory.allan_deviation[axis]),
        simulation_allan_rms=float(sample.rms[0, axis]),
        simulation_record_s=sample.record_s,
        seed=seed,
        runs=RUNS,
        blocks=WINDOWS,
        physical_run_limit_s=None,
    )
####




@dataclass(frozen=True, slots=True, kw_only=True)
class Projection:
    """One ring-laser Z-axis scenario and the result after removing its independent startup offset."""

    device: str
    profile: str
    sensor: str
    axis: str
    role: str
    basis: str
    assumption: str
    lag_source_sha256: str | None
    correlation_s: float | None
    config_sha256: str
    known_startup_sigma: float
    window: Window

    def row(self) -> CsvRow:
        """Flatten case metadata followed by the projection and simulation columns for CSV."""
        return dict(
            device=self.device, profile=self.profile, sensor=self.sensor, axis=self.axis,
            role=self.role, basis=self.basis, assumption=self.assumption,
            lag_source_sha256=self.lag_source_sha256, correlation_s=self.correlation_s,
            config_sha256=self.config_sha256, known_startup_sigma=self.known_startup_sigma,
            **asdict(self.window),
        )
    ####
####


def horizons(data: FieldData) -> tuple[Projection, ...]:
    """Project the representative Z marginal at fixed horizons and verify by native-grid block sampling."""
    rows = []
    for name in RING_LASER:
        guide = model_guide(name)
        for sensor in ("gyro", "accel"):
            for case in trials(name, sensor, "Z", data):
                ch = case.config.gyroscope if sensor == "gyro" else case.config.accelerometer
                # A growth case can retain its initial drift in the same field as startup.
                # Replace only the nominal independent offset, as model_guide.project does.
                known = with_startup(
                    guide.selected.config if case.role == "growth" else case.config,
                    guide.extended if case.role == "growth" else None,
                    gyro_rad_s=0.0,
                    accel_m_s2=0.0,
                )
                known_channel = known.gyroscope if sensor == "gyro" else known.accelerometer
                for hours in HOURS:
                    count = round(hours * 3600 / case.dt)
                    seed = crc32(f"field-v1/{name}/{sensor}/{case.role}/{hours}".encode())
                    residual = float(native_moments(known_channel, case.dt, count).integral_sigma[2])
                    rows.append(
                        Projection(
                            device=name,
                            profile="nominal",
                            sensor=sensor,
                            axis="Z",
                            role=case.role,
                            basis=case.basis,
                            assumption=case.assumption,
                            lag_source_sha256=case.source_sha256,
                            correlation_s=ch.bias_correlation_time,
                            config_sha256=sha256(case.config.model_dump_json().encode()).hexdigest(),
                            known_startup_sigma=residual,
                            window=simulated_window(ch, 2, case.dt, hours, seed, sensor),
                        )
                    )
                ####
            ####
        ####
    ####
    return tuple(rows)
####




@dataclass(frozen=True, slots=True, kw_only=True)
class FieldStudy:
    """Matched observations, independent numerical projections and level-change tests by stream."""

    sources: FieldData
    comparison: Comparison
    projections: tuple[Projection, ...]
    events: tuple[Diagnostic, ...]
####


def study() -> FieldStudy:
    """Keep source evidence distinct from each comparison, simulation check and alternative hypothesis."""
    field = digitize()
    return FieldStudy(
        sources=field,
        comparison=comparisons(field),
        projections=horizons(field),
        events=tuple(diagnostic(stream) for stream in field.boxi.values()),
    )
####
