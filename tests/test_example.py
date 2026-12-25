from numpy import ones, testing

from examples.allan_variance import allan_deviation, cluster_sizes_for_scale, collect_profile_rates
from examples.dead_reckoning import run_case
from imu_error_model import LoadedProfile, catalog


def test_dead_reckoning_example_runs_one_profile(hg9900_profile: LoadedProfile) -> None:
    result = run_case(hg9900_profile, duration=.02, seed=0)
    assert result["model_name"] == "HG9900"
    assert result["final_position_error_m"] >= 0
####

def test_allan_metadata_uses_recorded_axis_density() -> None:
    profile = catalog["ICM-42688-P"].resolve()
    *_, parameters = collect_profile_rates(profile, .01, 42)
    density = parameters["accelerometer"]["white_noise_density"]
    assert density is not None
    testing.assert_allclose(density, 65e-6 * 9.80665)
####


def test_allan_deviation_white_noise_returns_expected_shape() -> None:
    tau, deviation = allan_deviation(ones(32), .01)
    assert tau.shape == deviation.shape
    testing.assert_allclose(deviation, 0)
####

def test_allan_cluster_scale_is_configurable() -> None:
    clusters = cluster_sizes_for_scale(.01, 100, .1, 10, 12)
    assert clusters[0] >= 10
    assert clusters[-1] <= 100 // 4 / .01
    assert len(clusters) <= 12
####


def test_global_encoding_preserves_allan_inputs(hg9900_profile: LoadedProfile) -> None:
    config = hg9900_profile.config.model_copy(update={"output_scale_accelerometer": 4.0, "output_scale_gyroscope": 8.0})
    encoded = hg9900_profile.model_copy(update={"config": config})
    _, accel, gyro, _, _ = collect_profile_rates(hg9900_profile, 0.1, 42)
    _, scaled_accel, scaled_gyro, _, _ = collect_profile_rates(encoded, 0.1, 42)
    assert accel.size > 0
    testing.assert_allclose(scaled_accel, accel)
    testing.assert_allclose(scaled_gyro, gyro)
####
