"""A standalone trajectory implementation for the v1 measurement contract."""

from dataclasses import dataclass

from numpy import allclose, array, asarray, arctan2, eye, isfinite, ndarray, zeros
from numpy.linalg import det, eigh, norm

from imu_error_model import ImuOutput


def rotation_log(rotation: ndarray) -> ndarray:
    """Map a proper (3, 3) rotation matrix to its (3,) principal rotation vector in radians."""
    skew = rotation - rotation.T
    vector = array([skew[2, 1], skew[0, 2], skew[1, 0]]) / 2
    sine = norm(vector)
    cosine = (rotation.trace() - 1) / 2
    if sine < 1e-8 and cosine > 0:
        return vector
    ####
    angle = arctan2(sine, cosine)
    if sine < 1e-8:
        # A half turn has no skew part. Either sign is valid at exactly pi.
        axis = eigh(rotation + rotation.T)[1][:, -1]
        return axis * (-angle if axis @ vector < 0 else angle)
    ####
    return vector * (angle / sine)
####


@dataclass(frozen=True)
class TruthSample:
    """Truth state at the start of the interval.

    `timestamp` is in seconds. `velocity` is a gravity-excluded world vector
    of shape (3,) in m/s. `orientation` is a proper (3, 3) rotation matrix
    that maps body vectors into world coordinates.
    """

    timestamp: float
    velocity: ndarray
    orientation: ndarray
####


class NoiselessModel:
    """Keep one truth state and emit unscaled, gravity-excluded increments."""

    def __init__(self) -> None:
        self.previous: TruthSample | None = None
    ####

    def reset(self) -> None:
        self.previous = None
    ####

    def measure(
            self, timestamp: float, velocity_without_gravity: ndarray,
            orientation_world_from_body: ndarray, temperature_celsius: float | None = None,
    ) -> ImuOutput:
        """Sample one (3,) world velocity and one (3, 3) body-to-world rotation.

        Return `delta_v` (m/s) and `delta_theta` (rad) as (3,) vectors in
        the initial body frame of this interval. The first call returns zeros.
        """
        velocity = asarray(velocity_without_gravity, dtype=float)
        orientation = asarray(orientation_world_from_body, dtype=float)
        if not isfinite(timestamp) or (temperature_celsius is not None and not isfinite(temperature_celsius)):
            raise ValueError("time and supplied temperature must be finite")
        ####
        if velocity.shape != (3,) or not isfinite(velocity).all():
            raise ValueError("expected a finite world velocity vector")
        ####
        if orientation.shape != (3, 3) or not allclose(orientation.T @ orientation, eye(3)) or det(orientation) <= 0:
            raise ValueError("expected a proper world-from-body rotation")
        ####
        if self.previous is None:
            result = ImuOutput(zeros(3), zeros(3), timestamp, timestamp, temperature_celsius)
        else:
            start = self.previous.timestamp
            if timestamp <= start:
                raise ValueError("timestamp must increase")
            ####
            result = ImuOutput(
                self.previous.orientation.T @ (velocity - self.previous.velocity),
                rotation_log(self.previous.orientation.T @ orientation),
                start, timestamp, temperature_celsius,
            )
        ####
        self.previous = TruthSample(timestamp, velocity.copy(), orientation.copy())
        return result
    ####
####
