"""Behavioral checks for third-party implementations of measurement contract v1."""

from collections.abc import Callable
from functools import cache
from importlib.resources import files
from typing import TypeAlias

from numpy import array, eye, ndarray, testing, zeros
from pydantic import BaseModel, ConfigDict, TypeAdapter

from .interfaces import ImuModelProtocol
from .signals import ImuOutput

__all__ = ["verify_imu_model"]


_Vector: TypeAlias = tuple[float, float, float]


class _MeasurementCase(BaseModel):
    """One truth sample and its expected SI increments in the starting body frame."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    start_time: float
    end_time: float
    velocity_without_gravity: _Vector
    orientation_world_from_body: tuple[_Vector, _Vector, _Vector]
    temperature_celsius: float | None
    delta_v: _Vector
    delta_theta: _Vector
####


@cache
def _cases() -> tuple[_MeasurementCase, ...]:
    """Read the ordered, immutable sequence of v1 reference samples."""
    source = files("imu_error_model").joinpath("measurement_v1.json")
    return TypeAdapter(tuple[_MeasurementCase, ...]).validate_json(source.read_bytes())
####


def verify_imu_model(factory: Callable[[], ImuModelProtocol]) -> None:
    """Check a fresh noiseless, SI-output model. Raise on the first mismatch."""
    model = factory()
    vectors = _cases()
    for row in vectors:
        result = model.measure(
            timestamp=row.end_time,
            velocity_without_gravity=array(row.velocity_without_gravity),
            orientation_world_from_body=array(row.orientation_world_from_body),
            temperature_celsius=row.temperature_celsius,
        )
        if not isinstance(result, ImuOutput):
            raise AssertionError("measure must return ImuOutput")
        ####
        testing.assert_equal(result.start_time, row.start_time, err_msg="start_time")
        testing.assert_equal(result.end_time, row.end_time, err_msg="end_time")
        testing.assert_equal(result.temperature_celsius, row.temperature_celsius, err_msg="temperature_celsius")
        for key, value, expected in (
            ("delta_v", result.delta_v, row.delta_v), ("delta_theta", result.delta_theta, row.delta_theta),
        ):
            if not isinstance(value, ndarray) or value.shape != (3,):
                raise AssertionError(f"{key} must be a three-element NumPy vector")
            ####
            testing.assert_allclose(value, expected, atol=1e-9, rtol=1e-7, err_msg=key)
        ####
    ####
    for invalid_time in (vectors[-1].end_time, 0.0):
        testing.assert_raises(ValueError, model.measure, invalid_time, zeros(3), eye(3))
    ####
    model.reset()
    baseline = model.measure(1.0, zeros(3), eye(3))
    testing.assert_equal((baseline.start_time, baseline.end_time), (1.0, 1.0), err_msg="reset baseline")
    testing.assert_array_equal(baseline.delta_v, zeros(3))
    testing.assert_array_equal(baseline.delta_theta, zeros(3))
####
