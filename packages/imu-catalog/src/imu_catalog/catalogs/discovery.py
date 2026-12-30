"""Product identities are independent of numerical sensor estimates."""

from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Self

from pydantic import ConfigDict, Field, ValidationInfo, field_validator, model_validator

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


# Canonical names double as stable references in data packages. Aliases
# are only for reader queries, never stored in place of a reference.
CompanyName = Annotated[str, Field(pattern=r"[^\s_/-]")]


class CompanyLink(Specification):
    role: CompanyRole
    company: CompanyName
    evidence: Evidence

    @model_validator(mode="after")
    def require_source(self) -> Self:
        if not self.evidence.sources:
            raise ValueError("company relationships require sources")
        ####
        return self
    ####
####


class Company(Specification):
    name: CompanyName
    aliases: tuple[CompanyName, ...] = ()
    relationships: tuple[CompanyLink, ...] = ()
####


class PartNumber(Specification):
    issuer: CompanyName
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
    """A commercial offering belongs to a company even if its OEM is unknown."""

    model_config = ConfigDict(json_schema_extra={
        "anyOf": [
            {"required": ["kind"], "properties": {"kind": {"enum": ["synthetic", "biological"]}}},
            {"required": ["company"], "properties": {"company": {"type": "string"}}},
            {"required": ["manufacturer"], "properties": {"manufacturer": {"type": "string"}}},
        ],
    })

    kind: DeviceKind = DeviceKind.HARDWARE
    manufacturer: CompanyName | None = Field(default=None, description="Canonical name of the known manufacturer.")
    company: CompanyName | None = Field(default=None, description="Company offering the product. Defaults to its manufacturer.")
    aliases: tuple[str, ...] = ()
    part_numbers: tuple[PartNumber, ...] = ()
    relationships: tuple[DeviceRelationship, ...] = ()
    technologies: tuple[SensorTechnology, ...] = ()

    @field_validator("company")
    @classmethod
    def resolve_company(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Only a declared manufacturer can supply the default company."""
        company = value if value is not None else info.data.get("manufacturer")
        if company is None and info.data.get("kind") in (DeviceKind.HARDWARE, DeviceKind.SYSTEM_PROXY):
            raise ValueError("hardware and system proxies require a company or manufacturer")
        ####
        return company
    ####
####


def normalized(value: str) -> str:
    """Ignore case and common catalog separators while preserving revision suffixes."""
    return "".join(c for c in value.casefold() if c not in "-_ /")
####


class CompanyDirectory:
    """Resolve search aliases and check canonical references across selected providers."""

    def __init__(self, records: Iterable[Company]) -> None:
        # An extension can repeat a name-only declaration without copying
        # another provider's aliases or source-backed corporate history.
        companies: dict[str, Company] = {}
        for record in records:
            if not isinstance(record, Company):
                raise TypeError("Expected Company records")
            ####
            prior = companies.get(record.name)
            if prior is not None and (prior.aliases or prior.relationships):
                if (record.aliases or record.relationships) and prior != record:
                    raise ValueError(f"conflicting company records for {record.name!r}")
                ####
                continue
            ####
            companies[record.name] = record
        ####

        self.names = tuple(sorted(companies))
        self._lookup: dict[str, Company] = {}
        for company in companies.values():
            for alias in (company.name, *company.aliases):
                if self._lookup.setdefault(normalized(alias), company) != company:
                    raise ValueError(f"ambiguous company alias {alias!r}")
                ####
            ####
            for link in company.relationships:
                if link.company == company.name or link.company not in companies:
                    raise ValueError(f"{company.name}: invalid related company {link.company!r}")
                ####
            ####
        ####
    ####

    def resolve(self, name: str) -> Company:
        """Return the canonical record for a name or search alias."""
        try:
            return self._lookup[normalized(name)]
        except KeyError:
            raise KeyError(name) from None
        ####
    ####

    def check_product(self, name: str, product: Product) -> None:
        """All commercial roles point to explicit records, even when the roles differ."""
        for role, reference in (("company", product.company), ("manufacturer", product.manufacturer)):
            if reference is not None and reference not in self.names:
                raise ValueError(f"{name}: {role} must use a declared canonical name, got {reference!r}")
            ####
        ####
        for part in product.part_numbers:
            if part.issuer not in self.names:
                raise ValueError(f"{name}: issuer must use a declared canonical name, got {part.issuer!r}")
            ####
        ####
    ####
####


class Directory(Specification):
    companies: tuple[Company, ...] = ()
    products: dict[str, Product] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        directory = CompanyDirectory(self.companies)
        if len(directory.names) != len(self.companies):
            raise ValueError("duplicate company")
        ####
        for name, product in self.products.items():
            directory.check_product(name, product)
            for part in product.part_numbers:
                if not normalized(part.number) or not part.evidence.sources:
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
