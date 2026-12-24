"""A standalone trajectory implementation for the v1 measurement contract."""

from numpy import allclose, array, asarray, arctan2, eye, isfinite, ndarray, zeros
from numpy.linalg import det, eigh, norm

from imu_error_model import ImuOutput
from imu_error_model.testing import verify_imu_model


def rotation_log(rotation: ndarray) -> ndarray:
    """Principal rotation vector using the skew part and the invariant axis."""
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


class NoiselessModel:
    """Keep one truth state and emit unscaled, gravity-excluded increments."""

    def __init__(self) -> None:
        self.previous: tuple[float, ndarray, ndarray] | None = None
    ####

    def reset(self) -> None:
        self.previous = None
    ####

    def measure(
            self, timestamp: float, velocity_without_gravity: ndarray,
            orientation_world_from_body: ndarray, temperature_celsius: float | None = None,
    ) -> ImuOutput:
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
            start, initial_velocity, initial_orientation = self.previous
            if timestamp <= start:
                raise ValueError("timestamp must increase")
            ####
            result = ImuOutput(
                initial_orientation.T @ (velocity - initial_velocity),
                rotation_log(initial_orientation.T @ orientation),
                start, timestamp, temperature_celsius,
            )
        ####
        self.previous = timestamp, velocity.copy(), orientation.copy()
        return result
    ####
####


if __name__ == "__main__":
    verify_imu_model(NoiselessModel)
    print("Measurement contract v1 checks passed.")
####
