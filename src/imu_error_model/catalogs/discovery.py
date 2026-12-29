"""Product identities are independent of numerical sensor estimates."""

from enum import StrEnum

from pydantic import Field

from ..quantities import Evidence, Specification


__all__ = [
    "Company", "CompanyLink", "CompanyRole", "DeviceKind", "DeviceRelationship", "PartNumber",
    "Product", "RelationshipKind", "SensorTechnology",
]


class DeviceKind(StrEnum):
    HARDWARE = "hardware"
    SYSTEM_PROXY = "system_proxy"
    BIOLOGICAL = "biological"
    SYNTHETIC = "synthetic"
####


class SensorTechnology(StrEnum):
    GYRO_MEMS = "gyro_technology_mems_vibratory"
    GYRO_RING_LASER = "gyro_technology_rlg"
    ACCEL_MEMS = "accel_technology_mems"
    ACCEL_QUARTZ_RBA = "accel_technology_quartz_rba"
    ACCEL_QUARTZ_VBA = "accel_technology_quartz_vba"
    ACCEL_QUARTZ_QA = "accel_technology_quartz_qa"
####


class CompanyRole(StrEnum):
    PARENT = "parent"
    JOINT_VENTURE = "joint_venture"
####


class RelationshipKind(StrEnum):
    INTEGRATES = "integrates"
    USES_ESTIMATE = "uses_estimate"
####


class CompanyLink(Specification):
    role: CompanyRole
    company: str = Field(min_length=1)
    evidence: Evidence
####


class Company(Specification):
    name: str = Field(min_length=1)
    aliases: tuple[str, ...] = ()
    relationships: tuple[CompanyLink, ...] = ()
####


class PartNumber(Specification):
    issuer: str = Field(min_length=1)
    number: str = Field(min_length=1)
    variant: str | None = None
    evidence: Evidence
####


class DeviceRelationship(Specification):
    kind: RelationshipKind
    target: str = Field(min_length=1)
    evidence: Evidence
####


class Product(Specification):
    kind: DeviceKind = DeviceKind.HARDWARE
    manufacturer: str | None = None
    aliases: tuple[str, ...] = ()
    part_numbers: tuple[PartNumber, ...] = ()
    relationships: tuple[DeviceRelationship, ...] = ()
    technologies: tuple[SensorTechnology, ...] = ()
####


def normalized(value: str) -> str:
    """Ignore case and common catalog separators while preserving revision suffixes."""
    return "".join(c for c in value.casefold() if c not in "-_ /")
####
