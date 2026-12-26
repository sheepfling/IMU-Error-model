"""Product identities are independent of numerical sensor estimates."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from ..quantities import Evidence, EvidenceKind, Specification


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


class Directory(Specification):
    companies: tuple[Company, ...] = ()
    products: dict[str, Product] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        names = {company.name for company in self.companies}
        aliases: dict[str, str] = {}
        if len(names) != len(self.companies):
            raise ValueError("duplicate company")
        ####
        for company in self.companies:
            for alias in (company.name, *company.aliases):
                key = normalized(alias)
                if not key or aliases.setdefault(key, company.name) != company.name:
                    raise ValueError(f"ambiguous or empty company alias {alias!r}")
                ####
            ####
            for link in company.relationships:
                if link.company not in names or link.company == company.name:
                    raise ValueError(f"invalid company link: {link.company}")
                ####
                if not link.evidence.sources:
                    raise ValueError("company relationships require sources")
                ####
            ####
        ####
        for name, product in self.products.items():
            if product.manufacturer is not None and product.manufacturer not in names:
                raise ValueError(f"unknown manufacturer for {name}")
            ####
            for part in product.part_numbers:
                if part.issuer not in names or not normalized(part.number) or not part.evidence.sources:
                    raise ValueError(f"invalid or unsourced part number for {name}")
                ####
            ####
            for relation in product.relationships:
                if relation.target == name or relation.target not in self.products:
                    raise ValueError(f"invalid relationship target for {name}")
                ####
                if relation.kind == RelationshipKind.USES_ESTIMATE:
                    if relation.evidence.kind != EvidenceKind.PROXY or not relation.evidence.rationale:
                        raise ValueError("estimate reuse requires a proxy rationale")
                    ####
                elif not relation.evidence.sources:
                    raise ValueError("hardware relationships require sources")
                ####
            ####
        ####
        return self
    ####
####
