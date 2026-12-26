"""Installable example using the same files as the data-only workflow."""

from pathlib import Path

from imu_error_model import ImuProfileProviderProtocol
from imu_error_model.plugins import load_package


def provider() -> ImuProfileProviderProtocol:
    return load_package(Path(__file__).parent)
####
