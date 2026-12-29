"""Installable example using the same files as the data-only workflow."""

from pathlib import Path

from imu_catalog import ImuProfileProviderProtocol
from imu_catalog.plugins import load_package


def provider() -> ImuProfileProviderProtocol:
    return load_package(Path(__file__).parent)
####
