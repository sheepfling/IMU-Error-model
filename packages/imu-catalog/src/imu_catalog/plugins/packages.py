"""Versioned data-only manifests. This adapter does not import providers."""

from __future__ import annotations

from collections.abc import Hashable
import json
from pathlib import Path
from typing import Annotated, Self

import yaml
from pydantic import Field, model_validator
from yaml.nodes import MappingNode

from ..catalogs import Catalog, Company, Device, DevicePresentation, Estimate, Product, PublishedPerformance
from ..catalogs.discovery import CompanyDirectory
from imu_error_model.config import ProfileDocument
from imu_error_model.profiles import profile_from_document
from ..quantities import EvidenceKind, Specification
from .profiles import ProfileProvider, validate_catalog

__all__ = ["CatalogPackage", "load_package"]


Version = Annotated[int, Field(strict=True, ge=1, le=1)]


class _PackageProfile(ProfileDocument):
    """A provider may only advertise a profile version this reader understands."""

    schema_version: Version = 1
####


class ProfileEntry(Specification):
    path: str = Field(min_length=1)
    description: str = Field(min_length=1)
    range_evidence: EvidenceKind = EvidenceKind.UNKNOWN
    rate_evidence: EvidenceKind = EvidenceKind.ASSUMED
    noise_evidence: EvidenceKind = EvidenceKind.UNKNOWN

    published: PublishedPerformance | None = None

    def load(self, root: Path) -> Estimate:
        file = (root / self.path).resolve()
        if Path(self.path).is_absolute() or not file.is_relative_to(root) or not file.is_file():
            raise ValueError(f"Expected a profile file inside {root}: {self.path!r}")
        ####
        if file.suffix.lower() not in (".yaml", ".yml", ".json"):
            raise ValueError(f"Expected a YAML or JSON profile: {file}")
        ####
        try:
            document = _PackageProfile.model_validate(read_mapping(file))
        except ValueError as exc:
            raise ValueError(f"Invalid profile {file}: {exc}") from exc
        ####
        return Estimate(profile_from_document(document, file), self.description, range_evidence=self.range_evidence,
                        rate_evidence=self.rate_evidence, noise_evidence=self.noise_evidence,
                        published=self.published, unknown_bandwidth=True)
    ####
####


class DeviceEntry(Specification):
    name: str = Field(min_length=1)
    product: Product
    presentation: DevicePresentation = Field(default_factory=DevicePresentation)
    profiles: dict[str, ProfileEntry]
    caveats: tuple[str, ...] = ()

    def load(self, root: Path) -> Device:
        if "nominal" not in self.profiles:
            raise ValueError(f"{self.name} requires a nominal profile")
        ####
        labels = dict.fromkeys(("nominal", *self.profiles))
        estimates = {key: self.profiles[key].load(root) for key in labels}
        return Device(self.name, estimates, product=self.product, caveats=self.caveats, presentation=self.presentation)
    ####
####


class CatalogPackage(Specification):
    """Version 1 manifest. Profile paths are relative to the manifest directory."""

    schema_version: Version
    companies: tuple[Company, ...] = ()
    devices: tuple[DeviceEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_companies(self) -> Self:
        """Check a self-contained manifest before following any profile paths."""
        directory = CompanyDirectory(self.companies)
        for device in self.devices:
            directory.check_product(device.name, device.product)
        ####
        return self
    ####
####


class ManifestLoader(yaml.SafeLoader):
    """Prevent silent replacement of a profile or evidence field."""

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Hashable, object]:
        """Preserve each unique YAML key and its decoded value at this mapping level."""
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError(f"Duplicate mapping key near line {node.start_mark.line + 1}")
        ####
        return mapping
    ####
####


def unique_mapping(items: list[tuple[str, object]]) -> dict[str, object]:
    """Map JSON member names to their original values, refusing duplicate names."""
    result = dict(items)
    if len(items) != len(result):
        raise ValueError("Duplicate JSON key")
    ####
    return result
####


def read_mapping(file: Path) -> object:
    try:
        text = file.read_text(encoding="utf-8")
        if file.suffix.lower() == ".json":
            return json.loads(text, object_pairs_hook=unique_mapping)
        ####
        return yaml.load(text, Loader=ManifestLoader)
    except (yaml.YAMLError, ValueError) as exc:
        raise ValueError(f"{file}: {exc}") from exc
    ####
####


def load_package(path: str | Path) -> ProfileProvider:
    """Load data only. A directory must contain catalog.yaml."""
    file = Path(path)
    file = (file / "catalog.yaml" if file.is_dir() else file).resolve()
    try:
        if file.suffix.lower() not in (".yaml", ".yml", ".json"):
            raise ValueError("Expected a YAML or JSON catalog manifest")
        ####
        manifest = CatalogPackage.model_validate(read_mapping(file))
        provider = ProfileProvider((entry.load(file.parent) for entry in manifest.devices), companies=manifest.companies)
        validate_catalog(Catalog(provider), relationships=False)
        return provider
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise ValueError(f"{file}: {exc}") from exc
    ####
####
