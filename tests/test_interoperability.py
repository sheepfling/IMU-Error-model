from importlib.resources import files

import pytest
from numpy import array, eye, testing, zeros

from examples.noiseless_model import NoiselessModel
from imu_error_model import AxisConfig, ImuConfig, ImuModel, ImuOutput
from imu_error_model.testing import verify_imu_model


def test_measurement_contract() -> None:
    assert files("imu_error_model").joinpath("py.typed").is_file()
    verify_imu_model(ImuModel)
    verify_imu_model(NoiselessModel)
####


def test_si_decoding_preserves_raw_sample_and_metadata() -> None:
    config = ImuConfig(
        accelerometer=AxisConfig(output_scale=8), output_scale_accelerometer=3,
        gyroscope=AxisConfig(output_scale=2), output_scale_gyroscope=5,
    )
    raw = ImuOutput(array([24, -48, 0]), array([0, 10, -20]), 4, 4.5, 22)
    si = raw.to_si(config)
    testing.assert_array_equal(si.delta_v, [1, -2, 0])
    testing.assert_array_equal(si.delta_theta, [0, 1, -2])
    testing.assert_array_equal(si.acceleration, [2, -4, 0])
    testing.assert_array_equal(si.angular_rate, [0, 2, -4])
    testing.assert_array_equal(raw.delta_v, [24, -48, 0])
    testing.assert_array_equal(raw.delta_theta, [0, 10, -20])
    assert (si.start_time, si.end_time, si.temperature_celsius) == (4, 4.5, 22)
####


@pytest.mark.parametrize("model_type", [NoiselessModel, ImuModel])
def test_stationary_specific_force(model_type: type[NoiselessModel] | type[ImuModel]) -> None:
    model = model_type()
    config = ImuConfig()
    model.measure(0, zeros(3), eye(3))
    sample = model.measure(0.01, array([0, 0, 0.0980665]), eye(3)).to_si(config)
    testing.assert_allclose(sample.acceleration, [0, 0, 9.80665])
    testing.assert_array_equal(sample.angular_rate, zeros(3))
####
