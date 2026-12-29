"""Resolve typed device knowledge into the existing numerical simulator input."""

from typing import Generic, TypeVar, Self

from numpy.random import Generator, SeedSequence, default_rng
from pydantic import model_validator

from imu_error_model.config import AxisConfig, AxisValue, ImuConfig, ProfileMetadata
from .quantities import (
    AccelerationNoiseUnit, AccelerationUnit, Angle, AngleEstimate, AngularRateNoiseUnit, AngularRateUnit,
    Duration, DurationEstimate, EngineeringUnit, Evidence, Fixed, Fraction, FractionEstimate, Gaussian, ParameterEstimate,
    Quantity, Specification, Triangular, Uniform, Unknown,
)

__all__ = [
    "AccelerometerOverrides",
    "GyroscopeOverrides",
    "ImuOverrides",
    "AccelerometerCharacterization",
    "GyroscopeCharacterization",
    "Characterization",
    "ThermalParameters",
]


Rate = TypeVar("Rate", bound=EngineeringUnit)
Noise = TypeVar("Noise", bound=EngineeringUnit)


class AxisOverrides(Specification, Generic[Rate, Noise]):
    white_noise_density: Quantity[Noise] | None = None
    turn_on_bias_std: Quantity[Rate] | None = None
    bias_std: Quantity[Rate] | None = None
    bias_correlation_time: Duration | None = None
    scale_factor: Fraction | None = None
    nonlinear_factor: Fraction | None = None
    measurement_range: Quantity[Rate] | None = None
    misalignment_std: Angle | None = None
    quantization_step: Quantity[Rate] | None = None
####


AccelerometerOverrides = AxisOverrides[AccelerationUnit, AccelerationNoiseUnit]
GyroscopeOverrides = AxisOverrides[AngularRateUnit, AngularRateNoiseUnit]


class ImuOverrides(Specification):
    accelerometer: AccelerometerOverrides = AccelerometerOverrides()
    gyroscope: GyroscopeOverrides = GyroscopeOverrides()
####


class ThermalParameters(Specification):
    """Bias coefficients in SI rate/°C and SI rate/°C², fractional changes per °C."""

    reference_temperature_celsius: float
    bias_coefficient: AxisValue
    bias_quadratic_coefficient: AxisValue = 0.0
    noise_coefficient: AxisValue
    scale_factor_coefficient: AxisValue
    evidence: Evidence

    @classmethod
    def from_axis(cls, config: AxisConfig, evidence: Evidence) -> Self:
        return cls(reference_temperature_celsius=config.reference_temperature_celsius,
                   bias_coefficient=config.thermal_bias_coefficient,
                   bias_quadratic_coefficient=config.thermal_bias_quadratic_coefficient,
                   noise_coefficient=config.thermal_noise_coefficient,
                   scale_factor_coefficient=config.thermal_scale_factor_coefficient, evidence=evidence)
    ####
####


class AxisCharacterization(Specification, Generic[Rate, Noise]):
    """Scalar estimates. Omitted fields retain the baseline, including three-axis settings."""

    thermal: ThermalParameters | None = None
    white_noise_density: ParameterEstimate[Noise]
    turn_on_bias_std: ParameterEstimate[Rate] | None = None
    bias_std: ParameterEstimate[Rate] | None = None
    bias_correlation_time: DurationEstimate | None = None
    scale_factor: FractionEstimate | None = None
    nonlinear_factor: FractionEstimate | None = None
    measurement_range: ParameterEstimate[Rate] | None = None
    misalignment_std: AngleEstimate | None = None
    quantization_step: ParameterEstimate[Rate] | None = None

    @property
    def stochastic(self) -> bool:
        return any(isinstance(item.distribution, (Gaussian, Triangular, Uniform)) for item in (
            self.white_noise_density, self.turn_on_bias_std, self.bias_std, self.bias_correlation_time,
            self.scale_factor, self.nonlinear_factor, self.measurement_range, self.misalignment_std,
            self.quantization_step,
        ) if item is not None)
    ####

    @model_validator(mode="after")
    def validate_domains(self) -> Self:
        for parameter, positive in (
            (self.white_noise_density, False), (self.turn_on_bias_std, False), (self.bias_std, False),
            (self.misalignment_std, False), (self.measurement_range, True), (self.quantization_step, True),
            (self.bias_correlation_time, True),
        ):
            if parameter is None or isinstance(parameter.distribution, Unknown):
                continue
            ####
            law = parameter.distribution
            if isinstance(law, Gaussian):
                raise ValueError("unbounded Gaussian cannot represent a nonnegative physical parameter")
            ####
            low = law.value if isinstance(law, Fixed) else law.minimum
            if parameter.exploration:
                low = min(low, parameter.exploration.minimum)
            ####
            if low < 0 or (positive and low == 0):
                raise ValueError("parameter support extends outside its physical domain")
            ####
        ####
        return self
    ####
####


AccelerometerCharacterization = AxisCharacterization[AccelerationUnit, AccelerationNoiseUnit]
GyroscopeCharacterization = AxisCharacterization[AngularRateUnit, AngularRateNoiseUnit]


def _value(parameter: ParameterEstimate | None, override: Quantity | None, rng: Generator | None,
           boundary: int) -> float | None:
    if parameter is None:
        if override is not None:
            raise ValueError("cannot override an unadvertised parameter")
        ####
        return None
    ####
    value = parameter.draw(rng)
    bounds = parameter.exploration
    if override is not None:
        if bounds is None:
            raise ValueError("cannot override a parameter without exploration bounds")
        ####
        factor = parameter.unit.si_factor
        if not bounds.minimum * factor <= override.si <= bounds.maximum * factor:
            raise ValueError(f"override must be between {bounds.minimum} and {bounds.maximum} {parameter.unit}")
        ####
        return override.si
    ####
    if boundary and bounds is not None:
        value = bounds.minimum if boundary < 0 else bounds.maximum
    ####
    return None if value is None else value * parameter.unit.si_factor
####


def _apply(base: AxisConfig, axis: AxisCharacterization, overrides: AxisOverrides, rng: Generator | None,
           boundary: int, noise: float | None, bias: float | None, startup: float | None,
           scale: float | None, correlation: float | None) -> AxisConfig:
    nonlinear = _value(axis.nonlinear_factor, overrides.nonlinear_factor, rng, boundary)
    limit = _value(axis.measurement_range, overrides.measurement_range, rng, boundary)
    alignment = _value(axis.misalignment_std, overrides.misalignment_std, rng, boundary)
    step = _value(axis.quantization_step, overrides.quantization_step, rng, boundary)
    thermal = axis.thermal
    return AxisConfig(
        calibration=base.calibration,
        white_noise_density=base.white_noise_density if noise is None else noise,
        bias_std=base.bias_std if bias is None else bias,
        bias_random_walk_density=base.bias_random_walk_density,
        turn_on_bias_std=base.turn_on_bias_std if startup is None else startup,
        scale_factor=base.scale_factor if scale is None else scale,
        bias_correlation_time=base.bias_correlation_time if correlation is None else correlation,
        nonlinear_factor=base.nonlinear_factor if nonlinear is None else nonlinear,
        measurement_range=base.measurement_range if limit is None else limit,
        misalignment_std=base.misalignment_std if alignment is None else alignment,
        quantization_step=base.quantization_step if step is None else step,
        misalignment_covariance=base.misalignment_covariance,
        noise_covariance=base.noise_covariance,
        apply_clipping=base.apply_clipping, output_scale=base.output_scale,
        flicker_bias_std=base.flicker_bias_std, flicker_components=base.flicker_components,
        flicker_min_correlation_time=base.flicker_min_correlation_time,
        flicker_max_correlation_time=base.flicker_max_correlation_time,
        reference_temperature_celsius=thermal.reference_temperature_celsius if thermal else base.reference_temperature_celsius,
        thermal_bias_coefficient=thermal.bias_coefficient if thermal else base.thermal_bias_coefficient,
        thermal_bias_quadratic_coefficient=(
            thermal.bias_quadratic_coefficient if thermal else base.thermal_bias_quadratic_coefficient
        ),
        thermal_noise_coefficient=thermal.noise_coefficient if thermal else base.thermal_noise_coefficient,
        thermal_scale_factor_coefficient=thermal.scale_factor_coefficient if thermal else base.thermal_scale_factor_coefficient,
    )
####


class Characterization(Specification):
    identity: str
    revision: str
    description: str
    provenance: ProfileMetadata
    baseline: ImuConfig
    accelerometer: AccelerometerCharacterization
    gyroscope: GyroscopeCharacterization
    shared_scale: bool = False
    shared_correlation: bool = False

    @model_validator(mode="after")
    def check_shared(self) -> Self:
        a, g = self.accelerometer, self.gyroscope
        if self.shared_scale and a.scale_factor != g.scale_factor:
            raise ValueError("shared scale requires identical estimates")
        ####
        if self.shared_correlation and a.bias_correlation_time != g.bias_correlation_time:
            raise ValueError("shared correlation requires identical estimates")
        ####
        for axis, base in ((a, self.baseline.accelerometer), (g, self.baseline.gyroscope)):
            if base.noise_covariance is not None and not isinstance(axis.white_noise_density.distribution, Unknown):
                raise ValueError("noise covariance supersedes scalar density")
            ####
            if axis.bias_std is not None and axis.bias_correlation_time is None and base.bias_correlation_time is None:
                raise ValueError("stationary bias requires a correlation time")
            ####
        ####
        if self.revision != self.provenance.revision:
            raise ValueError("revision must match characterization provenance")
        ####
        self.nominal()
        return self
    ####

    @property
    def supports_sampling(self) -> bool:
        return self.accelerometer.stochastic or self.gyroscope.stochastic
    ####

    def nominal(self) -> ImuConfig:
        return self.realize()
    ####

    def sample(self, seed: int, *, overrides: ImuOverrides | None = None) -> ImuConfig:
        return self.realize(seed=seed, overrides=overrides)
    ####

    def population(self, count: int, *, seed: int) -> tuple[ImuConfig, ...]:
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("count must be a positive integer")
        ####
        children = SeedSequence(seed).spawn(count)
        return tuple(self.sample(int(s.generate_state(1, dtype="uint64")[0])) for s in children)
    ####

    def realize(self, *, seed: int | None = None, overrides: ImuOverrides | None = None,
                boundary: int = 0) -> ImuConfig:
        """Draw once, then apply typed overrides. Shared controls consume one draw."""
        if boundary not in (-1, 0, 1) or (seed is not None and boundary):
            raise ValueError("choose either an exploration endpoint or a stochastic draw")
        ####
        if seed is not None and not self.supports_sampling:
            raise ValueError("characterization has no stochastic parameters")
        ####
        rng = default_rng(seed) if seed is not None else None
        values = overrides or ImuOverrides()
        x, y = values.accelerometer, values.gyroscope
        a, g = self.accelerometer, self.gyroscope
        # Keep paired channel draws in catalog order so overrides do not shift the seeded stream.
        accel_noise = _value(a.white_noise_density, x.white_noise_density, rng, boundary)
        gyro_noise = _value(g.white_noise_density, y.white_noise_density, rng, boundary)
        accel_bias = _value(a.bias_std, x.bias_std, rng, boundary)
        gyro_bias = _value(g.bias_std, y.bias_std, rng, boundary)
        accel_start = _value(a.turn_on_bias_std, x.turn_on_bias_std, rng, boundary)
        gyro_start = _value(g.turn_on_bias_std, y.turn_on_bias_std, rng, boundary)
        if self.shared_scale and x.scale_factor != y.scale_factor:
            raise ValueError("override shared scale on both axes with the same quantity")
        ####
        if self.shared_correlation and x.bias_correlation_time != y.bias_correlation_time:
            raise ValueError("override shared correlation on both axes with the same quantity")
        ####
        accel_scale = _value(a.scale_factor, x.scale_factor, rng, boundary)
        gyro_scale = accel_scale if self.shared_scale else _value(g.scale_factor, y.scale_factor, rng, boundary)
        accel_time = _value(a.bias_correlation_time, x.bias_correlation_time, rng, boundary)
        gyro_time = accel_time if self.shared_correlation else _value(g.bias_correlation_time, y.bias_correlation_time, rng, boundary)
        return ImuConfig(
            accelerometer=_apply(self.baseline.accelerometer, a, x, rng, boundary, accel_noise, accel_bias, accel_start, accel_scale, accel_time),
            gyroscope=_apply(self.baseline.gyroscope, g, y, rng, boundary, gyro_noise, gyro_bias, gyro_start, gyro_scale, gyro_time),
            output_scale_accelerometer=self.baseline.output_scale_accelerometer,
            output_scale_gyroscope=self.baseline.output_scale_gyroscope,
        )
    ####
####
