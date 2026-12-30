"""Validated catalog declarations and compatibility views for scenario callers."""

from collections.abc import Mapping
from enum import StrEnum
from math import radians
from functools import lru_cache
from importlib.resources import files
from typing import Literal, Self

from pydantic import HttpUrl, PositiveFloat, Field, StrictFloat, model_validator

from ..characterizations import (
    AccelerometerCharacterization, AccelerometerOverrides, Characterization, GyroscopeCharacterization,
    GyroscopeOverrides, ImuOverrides, ThermalParameters,
)
from imu_error_model.config import AxisConfig, ImuConfig, ProfileMetadata, ProfileSource
from .discovery import Directory
from ..example_profiles import list_example_profiles, load_example_profile
from imu_error_model.profiles import LoadedProfile
from ..quantities import (
    Acceleration, AccelerationEstimate, AccelerationNoise, AccelerationNoiseEstimate, AccelerationNoiseUnit,
    AccelerationUnit, AngleEstimate, AngleUnit, AngularRate, AngularRateEstimate, AngularRateNoise,
    AngularRateNoiseEstimate, AngularRateNoiseUnit, AngularRateUnit, Duration, DurationEstimate, DurationUnit,
    Evidence, EvidenceKind, Fixed, Fraction, FractionEstimate, FractionUnit, Specification, Unknown,
)

__all__ = ["CalibrationPerformance", "PerformanceCondition", "ReportedPerformance", "PerformanceTable",
           "SpecificationSource", "PackageSpecification", "PublishedPerformance", "CatalogManifest", "FamilyEnvelope", "ScenarioParameter", "profile_families", "scenario_parameters",
           "profile_scenario"]


class Binding(StrEnum):
    ACCEL_NOISE = "accelerometer.white_noise_density"
    GYRO_NOISE = "gyroscope.white_noise_density"
    ACCEL_BIAS = "accelerometer.bias_std"
    GYRO_BIAS = "gyroscope.bias_std"
    ACCEL_START = "accelerometer.turn_on_bias_std"
    GYRO_START = "gyroscope.turn_on_bias_std"
    SCALE = "both.scale_factor"
    CORRELATION = "both.bias_correlation_time"
####


class ScenarioParameter(Specification):
    """Read-only slider projection. The characterization owns the physical quantity."""

    field: Binding
    unit: str
    description: str = ""
    evidence: EvidenceKind = EvidenceKind.ASSUMED
    distribution: Literal["fixed", "triangular", "uniform", "gaussian"] = "triangular"
    scale: Literal["linear", "log"] = "linear"
    si_factor: StrictFloat = Field(gt=0)
    anchors: tuple[StrictFloat, StrictFloat, StrictFloat]

    @model_validator(mode="after")
    def check_anchors(self) -> Self:
        low, mode, high = self.anchors
        if not low <= mode <= high or low == high or (self.scale == "log" and low <= 0):
            raise ValueError("expected ordered anchors and a nonempty slider range")
        ####
        return self
    ####
####


class ScenarioValues(Specification):
    """Compatibility input in display units for the original flat API."""

    accel_noise: StrictFloat | None = None
    gyro_noise: StrictFloat | None = None
    accel_bias: StrictFloat | None = None
    gyro_bias: StrictFloat | None = None
    accel_start: StrictFloat | None = None
    gyro_start: StrictFloat | None = None
    scale: StrictFloat | None = None
    correlation: StrictFloat | None = None
####


class FamilyEnvelope(Specification):
    """Paired channel controls in a shared device family."""

    accel_noise: AccelerationNoiseEstimate
    gyro_noise: AngularRateNoiseEstimate
    accel_bias: AccelerationEstimate
    gyro_bias: AngularRateEstimate
    accel_start: AccelerationEstimate
    gyro_start: AngularRateEstimate
    scale: FractionEstimate
    correlation: DurationEstimate

    def sliders(self) -> dict[str, ScenarioParameter]:
        result: dict[str, ScenarioParameter] = {}
        for binding, estimate in (
            (Binding.ACCEL_NOISE, self.accel_noise), (Binding.GYRO_NOISE, self.gyro_noise),
            (Binding.ACCEL_BIAS, self.accel_bias), (Binding.GYRO_BIAS, self.gyro_bias),
            (Binding.ACCEL_START, self.accel_start), (Binding.GYRO_START, self.gyro_start),
            (Binding.SCALE, self.scale), (Binding.CORRELATION, self.correlation),
        ):
            bounds = estimate.exploration
            if bounds is None or estimate.nominal is None or isinstance(estimate.distribution, Unknown):
                continue
            ####
            result[binding.name.lower()] = ScenarioParameter(
                field=binding, unit=estimate.unit.value, si_factor=estimate.unit.si_factor,
                description=estimate.description, evidence=estimate.evidence.kind,
                anchors=(bounds.minimum, estimate.nominal, bounds.maximum), distribution=estimate.distribution.kind,
            )
        ####
        return result
    ####

    def display_values(self, config: ImuConfig) -> tuple[float, ...]:
        """Read scalar settings in the same order as the paired slider controls."""
        a, g = config.accelerometer, config.gyroscope
        values = (
            (self.accel_noise, a.white_noise_density), (self.gyro_noise, g.white_noise_density),
            (self.accel_bias, a.bias_std), (self.gyro_bias, g.bias_std),
            (self.accel_start, a.turn_on_bias_std), (self.gyro_start, g.turn_on_bias_std),
            (self.scale, a.scale_factor), (self.correlation, a.bias_correlation_time),
        )
        result: list[float] = []
        for parameter, value in values:
            if parameter.exploration is not None:
                if not isinstance(value, float):
                    raise ValueError("expected scalar scenario values")
                ####
                result.append(value / parameter.unit.si_factor)
            ####
        ####
        return tuple(result)
    ####

    def overrides(self, values: Mapping[str, float]) -> ImuOverrides:
        unknown = set(values).difference(self.sliders())
        if unknown:
            raise ValueError(f"unknown scenario controls: {sorted(unknown)}")
        ####
        v = ScenarioValues.model_validate(values)
        scale = Fraction(value=v.scale, unit=self.scale.unit) if v.scale is not None else None
        time = Duration(value=v.correlation, unit=self.correlation.unit) if v.correlation is not None else None
        return ImuOverrides(
            accelerometer=AccelerometerOverrides(
                white_noise_density=AccelerationNoise(value=v.accel_noise, unit=self.accel_noise.unit)
                if v.accel_noise is not None else None,
                bias_std=Acceleration(value=v.accel_bias, unit=self.accel_bias.unit) if v.accel_bias is not None else None,
                turn_on_bias_std=Acceleration(value=v.accel_start, unit=self.accel_start.unit)
                if v.accel_start is not None else None,
                scale_factor=scale, bias_correlation_time=time,
            ),
            gyroscope=GyroscopeOverrides(
                white_noise_density=AngularRateNoise(value=v.gyro_noise, unit=self.gyro_noise.unit)
                if v.gyro_noise is not None else None,
                bias_std=AngularRate(value=v.gyro_bias, unit=self.gyro_bias.unit) if v.gyro_bias is not None else None,
                turn_on_bias_std=AngularRate(value=v.gyro_start, unit=self.gyro_start.unit)
                if v.gyro_start is not None else None,
                scale_factor=scale, bias_correlation_time=time,
            ),
        )
    ####
####


class Alternative(Specification):
    description: str
    accelerometer_noise: AccelerationNoise
    gyroscope_noise: AngularRateNoise

    def apply(self, profile: LoadedProfile, label: str) -> LoadedProfile:
        config = profile.config
        accel = AxisConfig.model_validate((config.accelerometer.model_dump() | dict(white_noise_density=self.accelerometer_noise.si)))
        gyro = AxisConfig.model_validate((config.gyroscope.model_dump() | dict(white_noise_density=self.gyroscope_noise.si)))
        metadata = ProfileMetadata.model_validate((profile.metadata.model_dump() | dict(
            revision=f"{profile.metadata.revision}-{label}", active=False,
        )))
        return LoadedProfile(
            model_name=profile.model_name, metadata=metadata, source_path=profile.source_path,
            sample_period_s=profile.sample_period_s,
            config=ImuConfig(accelerometer=accel, gyroscope=gyro,
                             output_scale_accelerometer=config.output_scale_accelerometer,
                             output_scale_gyroscope=config.output_scale_gyroscope),
        )
    ####
####


AxisTriplet = tuple[PositiveFloat, PositiveFloat, PositiveFloat]


class SpecificationSource(ProfileSource):
    """Edition or revision history entry, independent of the access date."""

    revision: str = Field(min_length=1)
    history_url: HttpUrl | None = None
    preliminary: bool = False
####


class PackageSpecification(Specification):
    source: SpecificationSource
    dimensions_mm: AxisTriplet
    mass_upper_bound: bool = False
    mass_g: PositiveFloat
    power_w: PositiveFloat
    power_upper_bound: bool
    interface: str | None = Field(default=None, min_length=1)

    @property
    def volume_cm3(self) -> float:
        """Bounding box, excluding connectors and mounting clearance."""
        x, y, z = self.dimensions_mm
        return x * y * z / 1000
    ####
####


class PerformanceCondition(StrEnum):
    ROOM_TEMPERATURE = "room_temperature"
    FULL_TEMPERATURE = "full_temperature"
    STANDARD = "standard"
    FACTORY_FRESH = "factory_fresh"
    TEN_YEAR = "ten_year"
####


class CalibrationPerformance(Specification):
    """Published 1σ calibration errors and vibration test results in original units."""

    gyro_scale_repeatability_ppm: PositiveFloat
    accel_scale_accuracy_ppm: PositiveFloat
    gyro_linearity_ppm: PositiveFloat
    accel_nonlinearity_ppm: PositiveFloat
    gyro_misalignment_urad: PositiveFloat
    accel_misalignment_urad: PositiveFloat
    gyro_vibration_rectification_deg_h: PositiveFloat
    accel_vibration_rectification_mg: PositiveFloat
####


class ReportedPerformance(Specification):
    """One source row, with its original units and statistical qualifications."""

    condition: PerformanceCondition
    temperature_bounds_c: tuple[float, float] | None = None
    performance_grade: Literal["A", "B", "C"] | None = None
    gyro_repeatability_deg_h: PositiveFloat
    gyro_stability_deg_h: PositiveFloat
    accel_repeatability_mg: PositiveFloat
    accel_stability_mg: PositiveFloat
    arw_deg_sqrt_h: PositiveFloat | AxisTriplet
    vrw: PositiveFloat
    vrw_unit: Literal["ft/s/√h", "m/s/√h"]
    walk_statistic: Literal["maximum", "typical", "grade_table"]
    bias_statistic: Literal["1σ"]
    method: str = Field(min_length=1)
    calibration: CalibrationPerformance | None = None

    @model_validator(mode="after")
    def check_conditions(self) -> Self:
        if self.temperature_bounds_c is not None:
            low, high = self.temperature_bounds_c
            if low >= high or self.condition != PerformanceCondition.FULL_TEMPERATURE:
                raise ValueError("temperature bounds require an ordered full-temperature interval")
            ####
        ####
        return self
    ####
####


def _noise_channel(axis: AxisConfig, densities: AxisTriplet, factor: float) -> AxisConfig:
    x, y, z = (v * factor for v in densities)
    scalar = x == y == z
    covariance = None if scalar else ((x*x, 0, 0), (0, y*y, 0), (0, 0, z*z))
    return AxisConfig.model_validate(axis.model_dump() | dict(
        white_noise_density=x if scalar else 0.0, noise_covariance=covariance,
    ))
####


def _white_profile(base: LoadedProfile, revision: str, accel: AxisTriplet, gyro: AxisTriplet,
                   accel_factor: float, gyro_factor: float, source: ProfileSource | None = None) -> LoadedProfile:
    """Retain the selected mode and provenance but isolate independent sample noise."""
    metadata = base.metadata
    tags = tuple(t for t in metadata.tags if t not in ("baseline", "temperature_dependent", "white_noise_only"))
    def channel(axis: AxisConfig, values: AxisTriplet, factor: float) -> AxisConfig:
        clean = AxisConfig(measurement_range=axis.measurement_range, apply_clipping=False)
        return _noise_channel(clean, values, factor)
    ####

    return LoadedProfile(
        model_name=base.model_name, source_path=base.source_path, sample_period_s=base.sample_period_s,
        metadata=ProfileMetadata.model_validate(metadata.model_dump() | dict(
            active=False, revision=revision, source_date=source.date if source else metadata.source_date,
            sources=(source,) if source else metadata.sources, tags=tags + ("white_noise_only",),
        )),
        config=ImuConfig(accelerometer=channel(base.config.accelerometer, accel, accel_factor),
                         gyroscope=channel(base.config.gyroscope, gyro, gyro_factor)),
    )
####


class WalkStudy(Specification):
    """Scalar walk row for hardware without a complete performance table."""
    kind: Literal["random_walk"]
    description: str = Field(min_length=1)
    arw_deg_sqrt_h: PositiveFloat
    vrw: PositiveFloat
    vrw_unit: Literal["ft/s/√h", "m/s/√h"]

    def apply(self, base: LoadedProfile) -> LoadedProfile:
        factor = .3048 if self.vrw_unit == "ft/s/√h" else 1.
        return _white_profile(base, base.metadata.revision + "-walk-v1", (self.vrw, self.vrw, self.vrw),
                              (self.arw_deg_sqrt_h, self.arw_deg_sqrt_h, self.arw_deg_sqrt_h), factor / 60, radians(1) / 60)
    ####
####


class WhiteNoiseFit(Specification):
    """Independent study accompanying a diffusion fit, in SI. An explicit rate belongs to the study."""
    source: ProfileSource
    accel_density: AxisTriplet
    gyro_density: AxisTriplet
    revision: str = Field(min_length=1)
    sample_rate_hz: PositiveFloat | None = Field(default=None, allow_inf_nan=False)
####


class BiasWalkStudy(Specification):
    """Experimental independent diffusion added to a white reference."""
    kind: Literal["bias_walk"]
    fit: WhiteNoiseFit | None = None
    label: str = Field(default="bias_walk", pattern=r"^[a-z][a-z0-9_]*$")
    description: str = Field(min_length=1)
    accel_m_s2_per_root_s: AxisTriplet
    gyro_rad_s_per_root_s: AxisTriplet

    def apply(self, base: LoadedProfile) -> LoadedProfile:
        if "white_noise_only" not in base.metadata.tags:
            raise ValueError("Bias walk study needs an isolated white reference")
        ####
        if self.fit:
            fit = self.fit
            base = _white_profile(base, fit.revision, fit.accel_density, fit.gyro_density, 1., 1., fit.source)
            if fit.sample_rate_hz is not None:
                base = base.model_copy(update={"sample_period_s": 1 / fit.sample_rate_hz})
            ####
        ####
        def channel(axis: AxisConfig, walk: AxisTriplet) -> AxisConfig:
            return AxisConfig.model_validate(axis.model_dump() | {"bias_random_walk_density": walk})
        ####
        tags = tuple(t for t in base.metadata.tags if t != "white_noise_only")
        return base.model_copy(update={
            "config": base.config.model_copy(update={
                "accelerometer": channel(base.config.accelerometer, self.accel_m_s2_per_root_s),
                "gyroscope": channel(base.config.gyroscope, self.gyro_rad_s_per_root_s),
            }),
            "metadata": base.metadata.model_copy(update={
                "tags": tags + (self.kind,), "revision": base.metadata.revision + "-walk", "active": False,
            }),
        })
    ####
####


class DensityStudy(Specification):
    """Axis-specific density substitution, without interpreting a PSD convention."""
    kind: Literal["band_density"]
    description: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    accel_ug_sqrt_hz: AxisTriplet
    gyro_deg_s_sqrt_hz: AxisTriplet

    def apply(self, base: LoadedProfile) -> LoadedProfile:
        return _white_profile(base, self.revision + "-density-v1", self.accel_ug_sqrt_hz,
                              self.gyro_deg_s_sqrt_hz, 9.80665e-6, radians(1))
    ####
####


class PublishedPerformance(Specification):
    """Typical datasheet metrics, in X/Y/Z order. Temperature errors are magnitudes."""

    original: ReportedPerformance | None = None
    source: SpecificationSource | None = None
    package: PackageSpecification | None = None
    gyro_ranges_deg_s: tuple[PositiveFloat, ...] = ()
    max_output_hz: PositiveFloat | None = None
    gyro_sampling_hz: PositiveFloat | None = None
    accel_sampling_hz: PositiveFloat | None = None
    gyro_scale_error_ppm: PositiveFloat | None = None
    accel_scale_error_ppm: PositiveFloat | None = None
    gyro_nonlinearity_ppm_fs: PositiveFloat | None = None
    accel_nonlinearity_ppm_fs: PositiveFloat | None = None
    misalignment_mrad: PositiveFloat | None = None
    orthogonality_mrad: PositiveFloat | None = None
    arw_deg_sqrt_h: AxisTriplet
    vrw_m_s_sqrt_h: AxisTriplet
    gyro_stability_deg_h: AxisTriplet
    accel_stability_ug: AxisTriplet
    gyro_repeatability_deg_s: AxisTriplet | None = None
    accel_repeatability_mg: PositiveFloat | None = None
    gyro_temp_error_deg_s: AxisTriplet | None = None
    accel_temp_error_mg: PositiveFloat | None = None
    gyro_bandwidth_hz: AxisTriplet | None = None
    accel_bandwidth_hz: PositiveFloat | None = None
    gyro_density_deg_s_sqrt_hz: AxisTriplet | None = None
    accel_density_ug_sqrt_hz: AxisTriplet | None = None

    @property
    def gyro_repeatability_deg_h(self) -> AxisTriplet | None:
        """Long-term bias repeatability in the same units as gyro stability."""
        if self.gyro_repeatability_deg_s is None:
            return None
        ####
        x, y, z = self.gyro_repeatability_deg_s
        return x * 3600, y * 3600, z * 3600
    ####

    @property
    def accel_repeatability_ug(self) -> float | None:
        """Long-term bias repeatability in the same units as accelerometer stability."""
        return None if self.accel_repeatability_mg is None else self.accel_repeatability_mg * 1000
    ####

    def isolated_walk(self, base: LoadedProfile) -> LoadedProfile:
        """Build an independent white-noise comparison from the published walks."""
        if self.source is None:
            raise ValueError("isolated walk requires a performance reference")
        ####
        source = ProfileSource(url=self.source.url, date=self.source.date, archive_urls=self.source.archive_urls,
                               role=self.source.role)
        label = f"-{self.original.condition.value}" if self.original else ""
        return _white_profile(base, self.source.revision + label + "-walk-v1", self.vrw_m_s_sqrt_h,
                              self.arw_deg_sqrt_h, 1 / 60, radians(1) / 60, source)
    ####

    def band_density(self, base: LoadedProfile) -> LoadedProfile:
        """Substitute data sheet densities for both channels, preserving directional differences."""
        if self.gyro_density_deg_s_sqrt_hz is None or self.accel_density_ug_sqrt_hz is None:
            raise ValueError("incomplete density data")
        ####

        config = base.config
        return LoadedProfile(
            model_name=base.model_name, source_path=base.source_path, sample_period_s=base.sample_period_s,
            metadata=ProfileMetadata.model_validate(base.metadata.model_dump() | dict(
                active=False, revision=base.metadata.revision + "-band_density",
            )),
            config=ImuConfig(
                accelerometer=_noise_channel(config.accelerometer, self.accel_density_ug_sqrt_hz, 9.80665e-6),
                gyroscope=_noise_channel(config.gyroscope, self.gyro_density_deg_s_sqrt_hz, radians(1)),
                output_scale_accelerometer=config.output_scale_accelerometer,
                output_scale_gyroscope=config.output_scale_gyroscope,
            ),
        )
    ####
####


class PerformanceTable(Specification):
    """Conditions share a document edition and the same hardware."""

    source: SpecificationSource
    nominal: ReportedPerformance
    alternative: ReportedPerformance | None = None
    package: PackageSpecification | None = None
    gyro_bandwidth_hz: PositiveFloat | None = None
    accel_bandwidth_hz: PositiveFloat | None = None

    @model_validator(mode="after")
    def distinct_conditions(self) -> Self:
        if self.alternative and self.alternative.condition == self.nominal.condition:
            raise ValueError("duplicate performance condition")
        ####
        return self
    ####

    def normalized(self, row: ReportedPerformance) -> PublishedPerformance:
        if row not in (self.nominal, self.alternative):
            raise ValueError("performance row must belong to this source")
        ####

        def xyz(value: float) -> AxisTriplet:
            return value, value, value
        ####

        vrw = row.vrw * (0.3048 if row.vrw_unit == "ft/s/√h" else 1.0)
        return PublishedPerformance(
            source=self.source, package=self.package, original=row,
            arw_deg_sqrt_h=row.arw_deg_sqrt_h if isinstance(row.arw_deg_sqrt_h, tuple) else xyz(row.arw_deg_sqrt_h),
            vrw_m_s_sqrt_h=xyz(vrw), gyro_stability_deg_h=xyz(row.gyro_stability_deg_h),
            gyro_repeatability_deg_s=xyz(row.gyro_repeatability_deg_h / 3600),
            accel_stability_ug=xyz(row.accel_stability_mg * 1000),
            accel_repeatability_mg=row.accel_repeatability_mg,
            gyro_bandwidth_hz=xyz(self.gyro_bandwidth_hz) if self.gyro_bandwidth_hz else None,
            accel_bandwidth_hz=self.accel_bandwidth_hz,
        )
    ####
####


class DeviceSpec(Specification):
    study: WalkStudy | DensityStudy | BiasWalkStudy | None = Field(default=None, discriminator="kind")
    caveats: tuple[str, ...] = ()
    reported: PerformanceTable | None = None
    isolate_walk: bool = False
    published: PublishedPerformance | None = None
    description: str
    range_evidence: EvidenceKind = EvidenceKind.ESTIMATE
    rate_evidence: EvidenceKind = EvidenceKind.ESTIMATE
    noise_evidence: EvidenceKind = EvidenceKind.ESTIMATE
    unknown_bandwidth: bool = False
    additional_rates_hz: tuple[int, ...] = ()
    alternatives: dict[str, Alternative] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_performance(self) -> Self:
        if self.additional_rates_hz:
            if self.study or self.alternatives or self.reported or self.published or self.isolate_walk:
                raise ValueError("rate variants require a single baseline")
            ####
            if min(self.additional_rates_hz) <= 0 or len(set(self.additional_rates_hz)) != len(self.additional_rates_hz):
                raise ValueError("additional rates must be distinct and positive")
            ####
        ####
        if self.study and (self.reported or self.published or self.isolate_walk or self.study.kind in self.alternatives):
            raise ValueError("standalone noise study conflicts with another performance declaration")
        ####
        if isinstance(self.study, BiasWalkStudy) and self.study.label in {
            "nominal", "stochastic", "optimistic", "pessimistic", *self.alternatives,
        }:
            raise ValueError("duplicate study name")
        ####
        if "nominal" in self.alternatives or (self.isolate_walk and "random_walk" in self.alternatives):
            raise ValueError("duplicate estimate name")
        ####
        if self.reported and self.published:
            raise ValueError("choose a reported table or normalized performance")
        ####
        return self
    ####
####


class Category(Specification):
    description: str
    format: Literal["yaml", "json", "jsonc"]
####


class CatalogManifest(Specification):
    schema_version: Literal[2]
    categories: dict[str, Category]
    envelopes: dict[str, FamilyEnvelope]
    devices: dict[str, DeviceSpec]
    directory: Directory = Field(default_factory=Directory)
    envelope_refs: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_envelope_refs(self) -> Self:
        for family, target in self.envelope_refs.items():
            if family in self.envelopes or target not in self.envelopes:
                raise ValueError(f"invalid envelope reference {family} -> {target}")
            ####
        ####
        return self
    ####

    def envelope_for(self, family: str) -> FamilyEnvelope | None:
        """Share sensitivity controls without merging hardware families."""
        return self.envelopes.get(self.envelope_refs.get(family, family))
    ####
####


@lru_cache(maxsize=1)
def packaged_manifest() -> CatalogManifest:
    resource = files("imu_catalog.data.example_profiles").joinpath("catalog.json")
    return CatalogManifest.model_validate_json(resource.read_bytes())
####


def characterize(profile: LoadedProfile, envelope: FamilyEnvelope | None, spec: DeviceSpec) -> Characterization:
    """Promote fixed SI settings and shared estimates without changing the source profile."""
    a, g = profile.config.accelerometer, profile.config.gyroscope
    isolated_noise = bool({"white_noise_only", "bias_walk"}.intersection(profile.metadata.tags))
    estimate = Evidence(kind=EvidenceKind.ASSUMED if envelope else EvidenceKind.ESTIMATE)
    ranges = Evidence(kind=spec.range_evidence, sources=profile.metadata.sources)
    noise = Evidence(kind=spec.noise_evidence, sources=profile.metadata.sources)
    missing = Evidence(kind=EvidenceKind.UNKNOWN, rationale="Uncharacterized. Retain simulator baseline.")

    def duration(axis: AxisConfig) -> DurationEstimate | None:
        if envelope:
            return envelope.correlation
        ####
        if axis.bias_correlation_time is None:
            return None
        ####
        return DurationEstimate(unit=DurationUnit.SECOND, distribution=Fixed(value=axis.bias_correlation_time),
                                evidence=estimate)
    ####

    def fraction(value: float) -> FractionEstimate:
        if isolated_noise:
            return FractionEstimate(unit=FractionUnit.FRACTION, distribution=Unknown(), evidence=missing)
        ####
        return FractionEstimate(unit=FractionUnit.FRACTION, distribution=Fixed(value=value), evidence=estimate)
    ####

    def scale(axis: AxisConfig) -> FractionEstimate | None:
        if envelope:
            return envelope.scale
        ####
        return fraction(axis.scale_factor) if isinstance(axis.scale_factor, float) else None
    ####

    def angle(axis: AxisConfig) -> AngleEstimate:
        if (envelope or isolated_noise) and axis.misalignment_std == 0:
            return AngleEstimate(unit=AngleUnit.RADIAN, distribution=Unknown(), evidence=missing)
        ####
        return AngleEstimate(unit=AngleUnit.RADIAN, distribution=Fixed(value=axis.misalignment_std), evidence=estimate)
    ####

    def distribution(value: float, evidence: Evidence) -> Fixed | Unknown:
        """Unassessed inputs stay in the baseline without becoming physical estimates."""
        return Unknown() if evidence.kind == EvidenceKind.UNKNOWN else Fixed(value=value)
    ####

    def accel(value: float, evidence: Evidence = estimate) -> AccelerationEstimate:
        return AccelerationEstimate(unit=AccelerationUnit.SI, distribution=distribution(value, evidence), evidence=evidence)
    ####

    def gyro(value: float, evidence: Evidence = estimate) -> AngularRateEstimate:
        return AngularRateEstimate(unit=AngularRateUnit.SI, distribution=distribution(value, evidence), evidence=evidence)
    ####

    result = Characterization(
        identity=profile.model_name, revision=profile.metadata.revision, description=spec.description, provenance=profile.metadata,
        baseline=profile.config, shared_scale=envelope is not None, shared_correlation=envelope is not None,
        accelerometer=AccelerometerCharacterization(
            thermal=ThermalParameters.from_axis(a, missing if envelope or isolated_noise else estimate),
            white_noise_density=envelope.accel_noise if envelope else AccelerationNoiseEstimate(
                unit=AccelerationNoiseUnit.SI, distribution=distribution(a.white_noise_density, noise)
                if a.noise_covariance is None else Unknown(), evidence=noise if a.noise_covariance is None else missing),
            turn_on_bias_std=envelope.accel_start if envelope else (
                accel(a.turn_on_bias_std) if not isolated_noise and isinstance(a.turn_on_bias_std, float) else None),
            bias_std=envelope.accel_bias if envelope else (
                accel(a.bias_std) if isinstance(a.bias_std, float) and a.bias_correlation_time else None),
            bias_correlation_time=duration(a), scale_factor=scale(a), nonlinear_factor=fraction(a.nonlinear_factor),
            measurement_range=accel(a.measurement_range, ranges) if a.measurement_range else None,
            misalignment_std=angle(a),
            quantization_step=accel(a.quantization_step) if isinstance(a.quantization_step, float) else
            AccelerationEstimate(unit=AccelerationUnit.SI, distribution=Unknown(), evidence=missing) if envelope else None,
        ),
        gyroscope=GyroscopeCharacterization(
            thermal=ThermalParameters.from_axis(g, missing if envelope or isolated_noise else estimate),
            white_noise_density=envelope.gyro_noise if envelope else AngularRateNoiseEstimate(
                unit=AngularRateNoiseUnit.SI, distribution=distribution(g.white_noise_density, noise)
                if g.noise_covariance is None else Unknown(), evidence=noise if g.noise_covariance is None else missing),
            turn_on_bias_std=envelope.gyro_start if envelope else (
                gyro(g.turn_on_bias_std) if not isolated_noise and isinstance(g.turn_on_bias_std, float) else None),
            bias_std=envelope.gyro_bias if envelope else (
                gyro(g.bias_std) if isinstance(g.bias_std, float) and g.bias_correlation_time else None),
            bias_correlation_time=duration(g), scale_factor=scale(g), nonlinear_factor=fraction(g.nonlinear_factor),
            measurement_range=gyro(g.measurement_range, ranges) if g.measurement_range else None,
            misalignment_std=angle(g),
            quantization_step=gyro(g.quantization_step) if isinstance(g.quantization_step, float) else
            AngularRateEstimate(unit=AngularRateUnit.SI, distribution=Unknown(), evidence=missing) if envelope else None,
        ),
    )
    if result.nominal() != profile.config:
        raise ValueError("control nominal must match baseline configuration")
    ####
    return result
####


def profile_families() -> dict[str, tuple[str, ...]]:
    """Group directly loadable, category-qualified names by metadata family."""
    groups: dict[str, list[str]] = {}
    for name in list_example_profiles(None):
        family = load_example_profile(name).metadata.family
        groups.setdefault(family, []).append(name)
    ####
    return {family: tuple(groups[family]) for family in sorted(groups)}
####


def scenario_parameters(family: str) -> dict[str, ScenarioParameter]:
    """Return only documented controls. Families without an envelope return an empty mapping."""
    envelope = packaged_manifest().envelope_for(family)
    return envelope.sliders() if envelope else {}
####


def profile_scenario(
        name: str,
        *,
        preset: Literal["optimistic", "nominal", "pessimistic", "sample"] = "nominal",
        seed: int | None = None,
        values: Mapping[str, float] | None = None,
) -> LoadedProfile:
    """Realize one device before simulation, with optional overrides in display units.

    Sample uses independent triangular draws with nominal modes. A shared
    control applies the same draw to both channels. Use a separate simulator RNG.
    """
    profile = load_example_profile(name)
    manifest = packaged_manifest()
    envelope = manifest.envelope_for(profile.metadata.family)
    spec = manifest.devices.get(profile.source_path.stem, DeviceSpec(description=profile.model_name))
    return realize_scenario(profile, envelope, preset, seed, values, spec)
####


def realize_scenario(
        profile: LoadedProfile, controls: FamilyEnvelope | None, preset: str, seed: int | None,
        values: Mapping[str, float] | None, spec: DeviceSpec, *, model: Characterization | None = None,
) -> LoadedProfile:
    if controls is None and (values or not model or not model.supports_sampling or preset != "sample"):
        raise ValueError(f"no sensitivity envelope for {profile.metadata.family}")
    ####
    if (preset == "sample") != (seed is not None):
        raise ValueError("provide a seed exactly when preset='sample'")
    ####
    boundary = {"optimistic": -1, "nominal": 0, "pessimistic": 1, "sample": 0}
    if preset not in boundary:
        raise ValueError(f"unknown preset {preset}")
    ####
    model = model or characterize(profile, controls, spec)
    config = model.realize(seed=seed, boundary=boundary[preset],
                           overrides=controls.overrides(values) if controls and values else None)
    label = f"{preset}-{seed}" if seed is not None else preset
    if values:
        label += "-custom"
    ####
    metadata = ProfileMetadata.model_validate((profile.metadata.model_dump() | dict(
        revision=f"{profile.metadata.revision}-scenario-{label}")))
    return LoadedProfile(
        model_name=profile.model_name, source_path=profile.source_path, sample_period_s=profile.sample_period_s,
        metadata=metadata, config=config,
    )
####
