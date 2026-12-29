from numpy import testing

from examples.allan_variance import collect_profile_rates
from imu_catalog import catalog


def test_allan_metadata_uses_recorded_axis_density() -> None:
    profile = catalog["ICM-42688-P"].resolve()
    *_, parameters = collect_profile_rates(profile, .01, 42)
    density = parameters["accelerometer"]["white_noise_density"]
    assert density is not None
    testing.assert_allclose(density, 65e-6 * 9.80665)
####
