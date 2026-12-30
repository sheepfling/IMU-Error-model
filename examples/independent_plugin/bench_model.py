"""Independent example with illustrative SI noise amplitudes and no catalog imports."""

import numpy as np
from numpy.random import Generator, default_rng

from imu_error_model import ImuOutput
from imu_error_model.kinematics import rotation_vector_from_matrix, validate_orientation


class BenchModel:
    def __init__(self, *, rng: Generator | None = None, noisy: bool = True) -> None:
        self.rng = rng if rng is not None else default_rng()
        self.noisy = noisy
        self.previous: tuple[float, np.ndarray, np.ndarray] | None = None
    ####

    def reset(self) -> None:
        self.previous = None
    ####

    def measure(self, timestamp: float, velocity_without_gravity: np.ndarray,
                orientation_world_from_body: np.ndarray, temperature_celsius: float | None = None) -> ImuOutput:
        velocity = np.asarray(velocity_without_gravity, dtype=float)
        rotation = validate_orientation(orientation_world_from_body)
        if velocity.shape != (3,) or not np.isfinite(velocity).all() or not np.isfinite(timestamp):
            raise ValueError("Expected finite time and three velocity components")
        ####
        start = timestamp
        dv, angle = np.zeros(3), np.zeros(3)
        if self.previous is not None:
            start, last_velocity, last_rotation = self.previous
            if timestamp <= start:
                raise ValueError("Expected increasing timestamps")
            ####
            dv = last_rotation.T @ (velocity - last_velocity)
            angle = rotation_vector_from_matrix(last_rotation.T @ rotation)
            if self.noisy:
                # White rate noise integrated over the actual interval.
                scale = np.sqrt(timestamp - start)
                dv += self.rng.normal(size=3) * 0.002 * scale
                angle += self.rng.normal(size=3) * 0.0001 * scale
            ####
        ####
        self.previous = (timestamp, velocity.copy(), rotation.copy())
        return ImuOutput(dv, angle, start, timestamp, temperature_celsius)
    ####
####
