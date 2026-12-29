"""Describe standard profiles using typed units and explicit evidence."""

from ..characterizations import (
    AccelerometerCharacterization, Characterization, GyroscopeCharacterization,
    ThermalParameters,
)
from ..config import AxisConfig
from ..profiles import LoadedProfile
from ..quantities import (
    AccelerationEstimate, AccelerationNoiseEstimate, AccelerationNoiseUnit,
    AccelerationUnit, AngleEstimate, AngleUnit, AngularRateEstimate, AngularRateNoiseEstimate,
    AngularRateNoiseUnit, AngularRateUnit, DurationEstimate, DurationUnit,
    Evidence, EvidenceKind, Fixed, FractionEstimate, FractionUnit, Specification, Unknown,
)


class DeviceSpec(Specification):
    """Declared evidence for the provider's nominal SI settings."""

    description: str
    range_evidence: EvidenceKind
    rate_evidence: EvidenceKind
    noise_evidence: EvidenceKind
####


def characterize(profile: LoadedProfile, spec: DeviceSpec) -> Characterization:
    """Describe fixed SI settings without changing the source profile."""
    a, g = profile.config.accelerometer, profile.config.gyroscope
    isolated_noise = bool({"white_noise_only", "bias_walk"}.intersection(profile.metadata.tags))
    estimate = Evidence(kind=EvidenceKind.ESTIMATE)
    ranges = Evidence(kind=spec.range_evidence, sources=profile.metadata.sources)
    noise = Evidence(kind=spec.noise_evidence, sources=profile.metadata.sources)
    missing = Evidence(kind=EvidenceKind.UNKNOWN, rationale="Uncharacterized. Retain simulator baseline.")

    def duration(axis: AxisConfig) -> DurationEstimate | None:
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
        return fraction(axis.scale_factor) if isinstance(axis.scale_factor, float) else None
    ####

    def angle(axis: AxisConfig) -> AngleEstimate:
        if isolated_noise and axis.misalignment_std == 0:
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
        baseline=profile.config,
        accelerometer=AccelerometerCharacterization(
            thermal=ThermalParameters.from_axis(a, missing if isolated_noise else estimate),
            white_noise_density=AccelerationNoiseEstimate(
                unit=AccelerationNoiseUnit.SI, distribution=distribution(a.white_noise_density, noise)
                if a.noise_covariance is None else Unknown(), evidence=noise if a.noise_covariance is None else missing),
            turn_on_bias_std=(
                accel(a.turn_on_bias_std) if not isolated_noise and isinstance(a.turn_on_bias_std, float) else None),
            bias_std=(
                accel(a.bias_std) if isinstance(a.bias_std, float) and a.bias_correlation_time else None),
            bias_correlation_time=duration(a), scale_factor=scale(a), nonlinear_factor=fraction(a.nonlinear_factor),
            measurement_range=accel(a.measurement_range, ranges) if a.measurement_range else None,
            misalignment_std=angle(a),
            quantization_step=accel(a.quantization_step) if isinstance(a.quantization_step, float) else None,
        ),
        gyroscope=GyroscopeCharacterization(
            thermal=ThermalParameters.from_axis(g, missing if isolated_noise else estimate),
            white_noise_density=AngularRateNoiseEstimate(
                unit=AngularRateNoiseUnit.SI, distribution=distribution(g.white_noise_density, noise)
                if g.noise_covariance is None else Unknown(), evidence=noise if g.noise_covariance is None else missing),
            turn_on_bias_std=(
                gyro(g.turn_on_bias_std) if not isolated_noise and isinstance(g.turn_on_bias_std, float) else None),
            bias_std=(
                gyro(g.bias_std) if isinstance(g.bias_std, float) and g.bias_correlation_time else None),
            bias_correlation_time=duration(g), scale_factor=scale(g), nonlinear_factor=fraction(g.nonlinear_factor),
            measurement_range=gyro(g.measurement_range, ranges) if g.measurement_range else None,
            misalignment_std=angle(g),
            quantization_step=gyro(g.quantization_step) if isinstance(g.quantization_step, float) else None,
        ),
    )
    if result.nominal() != profile.config:
        raise ValueError("nominal parameters must preserve the baseline configuration")
    ####
    return result
####
