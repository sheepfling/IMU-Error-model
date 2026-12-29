"""Conservative comparison strata from catalog identity, independent of model coefficients."""

from dataclasses import dataclass

from ..catalogs import Catalog, catalog
from ..catalogs.discovery import DeviceKind, SensorTechnology

# Packaging affects transferability. An assembly and a candidate component are
# different instruments even when their current simulations have identical inputs.
_PACKAGING = {
    "inertial module": {
        "adis1647x",
        "adis165xx",
        "hg1120",
        "hg1125",
        "hg1700",
        "hg1930",
        "hg4930",
        "hg5700",
        "hg9900",
        "mti_600",
        "sbg_pulse",
    },
    "sensor chip": {"bmi08x", "icm42688p", "tdk_mems"},
    "embedded LiDAR IMU": {"ouster_os", "livox_lidar", "realsense_lidar"},
    "phone": {"iphone"},
    "machine control": {
        "trimble_earthworks",
        "cat_3338538",
        "cat_4336936",
        "cat_5630598",
        "cat_5967347",
        "cat_6700535",
    },
}
_TECHNOLOGY = {
    SensorTechnology.GYRO_MEMS: "Vibratory MEMS",
    SensorTechnology.GYRO_RING_LASER: "Ring laser",
    SensorTechnology.ACCEL_MEMS: "MEMS",
    SensorTechnology.ACCEL_QUARTZ_RBA: "Quartz RBA",
    SensorTechnology.ACCEL_QUARTZ_VBA: "Quartz VBA",
    SensorTechnology.ACCEL_QUARTZ_QA: "Quartz QA",
}


@dataclass(frozen=True)
class InstrumentClass:
    """Catalog grouping for comparison. The grade describes a catalog entry, not a certification."""

    family: str
    packaging: str
    grade: str | None
    gyro: str | None
    accel: str | None
####


def instrument_class(device: str, *, index: Catalog = catalog) -> InstrumentClass:
    """Classify one physical identity. A missing technology or grade stays unknown."""
    item = index[device]
    identity = item.identity
    if identity.kind != DeviceKind.HARDWARE:
        raise ValueError("Only physical hardware has an instrument class")
    ####
    packaging = "unclassified"
    if item.name in catalog and catalog[item.name] == item:
        packaging = next((p for p, families in _PACKAGING.items() if identity.family in families), packaging)
    ####
    grade = item.resolve().metadata.grade

    def sensor(prefix: str) -> str | None:
        values = [t for t in identity.technologies if t.value.startswith(prefix)]
        return _TECHNOLOGY.get(values[0]) if len(values) == 1 else None
    ####

    return InstrumentClass(
        identity.family, packaging, None if grade == "unspecified" else grade, sensor("gyro_"), sensor("accel_")
    )
####
