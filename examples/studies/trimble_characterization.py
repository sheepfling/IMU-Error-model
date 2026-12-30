"""Reproducible level, Z-up stationary study of the Trimble sensitivity scenarios."""

from numpy import array, eye, sqrt, zeros
from numpy.random import default_rng

from imu_error_model.analysis import allan_deviation
from imu_error_model import ImuModel, LoadedProfile
from imu_catalog import profile_families, profile_scenario


def characterize(profile: LoadedProfile, seed: int = 42) -> None:
    """Report single-run X-axis measurements in SI rate units."""
    model = ImuModel(profile.config, rng=default_rng(seed))
    dt = profile.sample_period_s
    orientation = eye(3)
    model.measure(0, zeros(3), orientation)
    samples: list[tuple[float, float]] = []
    for index in range(1, round(600 / dt) + 1):
        t = index * dt
        sample = model.measure(t, array([0.0, 0.0, 9.80665 * t]), orientation).to_si(profile.config)
        samples.append((sample.acceleration[0], sample.angular_rate[0]))
    ####
    for channel, rates in zip(("accelerometer", "gyroscope"), array(samples).T):
        density = getattr(profile.config, channel).white_noise_density
        _, deviation = allan_deviation(rates, dt, array([1, round(1 / dt), round(10 / dt)]))
        print(profile.model_name, profile.metadata.revision, channel, density / sqrt(dt), rates.mean(), *deviation)
    ####
####


if __name__ == "__main__":
    print("model revision channel white_sigma mean adev_dt adev_1s adev_10s")
    for name in profile_families()["trimble_earthworks"]:
        characterize(profile_scenario(name))
    ####
    characterize(profile_scenario("trimble_gs520", preset="optimistic"))
    characterize(profile_scenario("trimble_gs520", preset="pessimistic"))
####
