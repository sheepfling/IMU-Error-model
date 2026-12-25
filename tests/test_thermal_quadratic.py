"""Thermal bias parity across stateful, stateless and serialized configurations."""

import numpy as np
import pytest

from imu_error_model import (
    AxisConfig,
    Characterization,
    ImuConfig,
    ImuModel,
    LinearThermalModel,
    ThermalParameters,
    catalog,
    characterize_imu_error_process,
)


@pytest.mark.parametrize("temperature", [None, 10.0, 20.0, 30.0])
def test_bias_mean_and_covariance(temperature: float | None) -> None:
    coeff = (0.001, -0.002, 0.0)
    axis = AxisConfig(
        reference_temperature_celsius=20,
        thermal_bias_coefficient=0.01,
        thermal_bias_quadratic_coefficient=coeff,
        white_noise_density=0.2,
        thermal_noise_coefficient=0.01,
    )
    config = ImuConfig(gyroscope=axis)
    dt = 0.1
    delta = 0 if temperature is None else temperature - 20
    expected = 0.01 * delta + np.array(coeff) * delta**2
    stats = characterize_imu_error_process(config, dt=dt, temperature_celsius=temperature).gyroscope
    np.testing.assert_allclose(stats.deterministic_rate_offset, expected)
    np.testing.assert_allclose(stats.deterministic_increment_mean, expected * dt)
    np.testing.assert_allclose(stats.interval_rate_covariance, np.eye(3) * 0.2**2 * (1 + 0.01 * delta) ** 2 / dt)
    quiet = axis.model_copy(update={"white_noise_density": 0.0})
    model = ImuModel(ImuConfig(gyroscope=quiet))
    model.measure(0, np.zeros(3), np.eye(3))
    sample = model.measure(dt, np.zeros(3), np.eye(3), temperature_celsius=temperature)
    np.testing.assert_allclose(sample.delta_theta, expected * dt)
####




def test_old_documents_and_thermal_characterization() -> None:
    legacy = AxisConfig.model_validate({"thermal_bias_coefficient": 0.003})
    np.testing.assert_array_equal(LinearThermalModel(legacy).evaluate(13).bias_offset, np.full(3, 0.003 * (-12)))
    record = catalog["ADIS16470"].default_characterization
    assert record.gyroscope.thermal is not None
    thermal = ThermalParameters.from_axis(
        AxisConfig(thermal_bias_quadratic_coefficient=-0.003), record.gyroscope.thermal.evidence
    )
    payload = record.model_dump()
    payload["gyroscope"]["thermal"] = thermal.model_dump()
    assert Characterization.model_validate(payload).nominal().gyroscope.thermal_bias_quadratic_coefficient == -0.003
    del payload["gyroscope"]["thermal"]["bias_quadratic_coefficient"]
    assert Characterization.model_validate(payload).nominal().gyroscope.thermal_bias_quadratic_coefficient == 0
####




@pytest.mark.parametrize("bad", [np.nan, np.inf, (0.1, -np.inf, 0.0), (0.0, 0.2)])
def test_invalid_quadratic_coefficients(bad) -> None:
    with pytest.raises(ValueError):
        AxisConfig.model_validate({"thermal_bias_quadratic_coefficient": bad})
    ####
####
