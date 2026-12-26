"""Measure short-term white-noise Allan deviation for the ADIS research profiles."""

import numpy as np

from imu_error_model.analysis import allan_deviation
from imu_error_model import Device, catalog


def check_walks(device: Device, seed: int, count: int = 8192, *, profile: str = "nominal") -> float:
    """Return the largest relative error across six axes and three averaging times."""
    spec = device.estimates[profile].published or device.published
    if spec is None or "white_noise_only" not in device.resolve(profile).metadata.tags:
        raise ValueError("expected a white-noise-only profile with published walk coefficients")
    ####
    dt = device.resolve(profile).sample_period_s
    model = device.create(profile, rng=np.random.default_rng(seed))
    velocity, rotation = np.zeros(3), np.eye(3)
    model.measure(0, velocity, rotation)
    samples = np.empty((count, 6))
    for i in range(count):
        output = model.measure((i + 1) * dt, velocity, rotation)
        samples[i, :3] = output.acceleration
        samples[i, 3:] = np.rad2deg(output.angular_rate)
    ####
    errors = []
    for axis, walk in zip(samples.T, spec.vrw_m_s_sqrt_h + spec.arw_deg_sqrt_h, strict=True):
        tau, deviation = allan_deviation(axis, dt, np.array([1, 4, 16]))
        errors.append(float(np.max(np.abs(60 * deviation * np.sqrt(tau) / walk - 1))))
    ####
    return max(errors)
####


if __name__ == "__main__":
    for index, device in enumerate(catalog.search(manufacturer="ADI", tag="white_noise_only")):
        print(f"{device.name:16} {check_walks(device, seed=192 + index):6.2%}")
    ####
####
