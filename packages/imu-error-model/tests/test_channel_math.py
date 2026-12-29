import pytest
from numpy import array, cos, deg2rad, eye, sin, sqrt, testing, zeros
from numpy.random import default_rng

from examples.allan_variance import allan_deviation
from imu_error_model import AxisConfig, ImuConfig, ImuModel, load_example_profile


@pytest.mark.parametrize("hz", [20, 2000])
def test_adis_isolated_nonlinearity(hz: int) -> None:
    profile = load_example_profile("ADIS16470").config

    def isolate(axis: AxisConfig) -> AxisConfig:
        return AxisConfig(
            nonlinear_factor=axis.nonlinear_factor,
            measurement_range=axis.measurement_range,
            apply_clipping=False,
        )
    ####

    model = ImuModel(ImuConfig(accelerometer=isolate(profile.accelerometer), gyroscope=isolate(profile.gyroscope)))
    spin = deg2rad([0.0, 0.0, -1000.0])
    angle = spin[2] / hz
    rotation = array([[cos(angle), -sin(angle), 0], [sin(angle), cos(angle), 0], [0, 0, 1]])
    model.measure(0, zeros(3), eye(3))
    out = model.measure(1 / hz, array([0, 0, 9.81 / hz]), rotation)
    testing.assert_allclose(out.acceleration, [0, 0, 9.81 * (1 + 0.015 * (9.81 / 392.266) ** 2)])
    testing.assert_allclose(out.angular_rate, spin * (1 + 0.0025 / 4))
####

def test_radial_gain_and_output_encoding() -> None:
    axis = AxisConfig(measurement_range=5, nonlinear_factor=0.02, scale_factor=0.1, output_scale=8)
    model = ImuModel(ImuConfig(accelerometer=axis, output_scale_accelerometer=3))
    force = array([3, -4, 0])
    model.measure(0, zeros(3), eye(3))
    out = model.measure(0.25, force * 0.25, eye(3))
    testing.assert_allclose(out.delta_v, force * 1.1 * 1.02 * 0.25 * 8 * 3)
####

def test_clipping_precedes_quantization_and_integration() -> None:
    model = ImuModel(ImuConfig(accelerometer=AxisConfig(measurement_range=1.1, quantization_step=0.4)))
    model.measure(0, zeros(3), eye(3))
    out = model.measure(0.5, array([1, -1, 0.05]), eye(3))
    testing.assert_allclose(out.delta_v, [0.6, -0.6, 0])
####

@pytest.mark.parametrize("hz", [20, 2000])
def test_adis_white_noise_allan_level(hz: int) -> None:
    profile = load_example_profile("ADIS16470").config
    densities = [profile.accelerometer.white_noise_density, profile.gyroscope.white_noise_density]
    model = ImuModel(ImuConfig(
        accelerometer=AxisConfig(white_noise_density=densities[0]),
        gyroscope=AxisConfig(white_noise_density=densities[1]),
    ), rng=default_rng(42))
    samples: list[tuple[float, float]] = []
    model.measure(0, zeros(3), eye(3))
    for i in range(4096):
        out = model.measure((i + 1) / hz, zeros(3), eye(3))
        samples.append((out.acceleration[0], out.angular_rate[0]))
    ####
    for series, density in zip(array(samples).T, densities):
        tau, deviation = allan_deviation(series, 1 / hz, array([1, 8]))
        testing.assert_allclose(deviation, density / sqrt(tau), rtol=0.1)
    ####
####
