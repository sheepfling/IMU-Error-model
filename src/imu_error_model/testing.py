"""Behavioral checks for third-party implementations of measurement contract v1."""

import json
from collections.abc import Callable
from importlib.resources import files

from numpy import array, eye, ndarray, testing, zeros

from .interfaces import ImuModelProtocol
from .signals import ImuOutput

__all__ = ["verify_imu_model"]


def verify_imu_model(factory: Callable[[], ImuModelProtocol]) -> None:
    """Check a fresh noiseless, SI-output model. Raise on the first mismatch."""
    model = factory()
    vectors = json.loads(files("imu_error_model").joinpath("measurement_v1.json").read_text(encoding="utf-8"))
    for row in vectors:
        result = model.measure(
            timestamp=row["end_time"],
            velocity_without_gravity=array(row["velocity_without_gravity"], dtype=float),
            orientation_world_from_body=array(row["orientation_world_from_body"], dtype=float),
            temperature_celsius=row["temperature_celsius"],
        )
        if not isinstance(result, ImuOutput):
            raise AssertionError("measure must return ImuOutput")
        ####
        for key in ("start_time", "end_time", "temperature_celsius"):
            testing.assert_equal(getattr(result, key), row[key], err_msg=key)
        ####
        for key in ("delta_v", "delta_theta"):
            value = getattr(result, key)
            if not isinstance(value, ndarray) or value.shape != (3,):
                raise AssertionError(f"{key} must be a three-element NumPy vector")
            ####
            testing.assert_allclose(value, row[key], atol=1e-9, rtol=1e-7, err_msg=key)
        ####
    ####
    for invalid_time in (vectors[-1]["end_time"], 0.0):
        testing.assert_raises(ValueError, model.measure, invalid_time, zeros(3), eye(3))
    ####
    model.reset()
    baseline = model.measure(1.0, zeros(3), eye(3))
    testing.assert_equal((baseline.start_time, baseline.end_time), (1.0, 1.0), err_msg="reset baseline")
    testing.assert_array_equal(baseline.delta_v, zeros(3))
    testing.assert_array_equal(baseline.delta_theta, zeros(3))
####
