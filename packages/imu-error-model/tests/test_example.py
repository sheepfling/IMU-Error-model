from numpy import ones, testing

from examples.allan_variance import ProfileRates, allan_deviation, cluster_sizes_for_scale, collect_profile_rates
from examples.dead_reckoning import run_case
from imu_error_model import LoadedProfile


def test_dead_reckoning_example_runs_one_profile(hg9900_profile: LoadedProfile) -> None:
    result = run_case(hg9900_profile, duration=.02, seed=0)
    assert result["model_name"] == "HG9900"
    assert result["final_position_error_m"] >= 0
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

def test_stationary_rates_keep_named_and_positional_access(hg9900_profile: LoadedProfile) -> None:
    dt = hg9900_profile.sample_period_s
    rates = collect_profile_rates(hg9900_profile, duration=8 * dt, seed=42)
    assert isinstance(rates, ProfileRates)
    identity, acceleration, angular_rate, period, parameters = rates
    assert identity is rates.identity and identity["model_name"] == hg9900_profile.model_name
    assert acceleration is rates.acceleration and angular_rate is rates.angular_rate
    assert acceleration.shape == angular_rate.shape == (8,)
    assert period == rates.sample_period_s == dt
    assert parameters is rates.parameters
    assert set(parameters) == {"accelerometer", "gyroscope"}
####
