"""One entry point advertising a family of synthetic noise configurations."""

from collections.abc import Mapping
from functools import partial

from imu_error_model import AxisConfig, ImuConfig, ImuFactoryProtocol, ImuModel


def provider() -> Mapping[str, ImuFactoryProtocol]:
    """Map model names to constructors with a fixed gyro density in rad/s/√Hz."""
    return {
        name: partial(ImuModel, ImuConfig(gyroscope=AxisConfig(white_noise_density=density)))
        for name, density in (("lab_quiet", 1e-5), ("lab_noisy", 1e-3))
    }
####
