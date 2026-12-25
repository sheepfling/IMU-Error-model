"""Explicit, versioned providers for local files and trusted installed packages."""

from __future__ import annotations

import json
import re
from importlib.metadata import entry_points
from pathlib import Path
from typing import Literal

import yaml
from yaml.nodes import MappingNode
from pydantic import Field

from .catalog import PublishedPerformance
from .devices import Catalog, Device, Estimate, ImuProfileProviderProtocol, catalog
from .discovery import Company, Product
from .model import ImuModel
from .config import ProfileDocument
from .presentation import DevicePresentation
from .profiles import _loaded_profile_from_document
from .quantities import EvidenceKind, Specification

__all__ = ["CatalogPackage", "installed_plugins", "load_package", "load_plugin", "validate_catalog"]

GROUP = "imu_error_model.providers.v1"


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
        document = ProfileDocument.model_validate(read_mapping(file))
        if document.schema_version != 1:
            raise ValueError(f"Unsupported profile schema in {file}")
        ####
        return Estimate(_loaded_profile_from_document(document, file), self.description, range_evidence=self.range_evidence,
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

    schema_version: Literal[1]
    companies: tuple[Company, ...] = ()
    devices: tuple[DeviceEntry, ...] = Field(min_length=1)
####


class PackageProvider:
    def __init__(self, manifest: CatalogPackage, root: Path) -> None:
        self.companies = manifest.companies
        self._devices = tuple(entry.load(root) for entry in manifest.devices)
    ####

    def devices(self) -> tuple[Device, ...]:
        return self._devices
    ####
####


class ManifestLoader(yaml.SafeLoader):
    """Prevent silent replacement of a profile or evidence field."""

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict:
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError(f"Duplicate mapping key near line {node.start_mark.line + 1}")
        ####
        return mapping
    ####
####


def unique_mapping(items: list[tuple[str, object]]) -> dict[str, object]:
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


def load_package(path: str | Path) -> ImuProfileProviderProtocol:
    """Load data only. A directory must contain catalog.yaml."""
    file = Path(path)
    file = (file / "catalog.yaml" if file.is_dir() else file).resolve()
    try:
        manifest = CatalogPackage.model_validate(read_mapping(file))
        provider = PackageProvider(manifest, file.parent)
        validate_catalog(Catalog(provider), relationships=False)
        return provider
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise ValueError(f"{file}: {exc}") from exc
    ####
####


def installed_plugins() -> tuple[str, ...]:
    """List installed v1 entry point names without importing their modules."""
    return tuple(sorted(ep.name for ep in entry_points(group=GROUP)))
####


def load_plugin(name: str) -> ImuProfileProviderProtocol:
    """Execute one explicitly selected, trusted, zero-argument provider factory."""
    matches = list(entry_points(group=GROUP, name=name))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {GROUP} entry named {name!r}, found {len(matches)}")
    ####
    provider = matches[0].load()()
    if not isinstance(provider, ImuProfileProviderProtocol) or not callable(provider.devices):
        raise TypeError(f"Plugin {name!r} must provide devices()")
    ####
    return provider
####


def validate_catalog(index: Catalog, *, website: bool = False, relationships: bool = True) -> None:
    """Exercise discovery, identity, configuration resolution and seeded replay."""
    index.companies()
    owners: dict[str, str] = {}
    for device in index.values():
        device.presentation.check_profiles(device.name, device.profiles)
        identity = device.identity
        maker = identity.manufacturer or identity.vendor
        if website and owners.setdefault(identity.family.casefold(), maker) != maker:
            raise ValueError(f"{device.name}: family identifier {identity.family!r} belongs to another manufacturer")
        ####
        if website and device.factory is not ImuModel:
            raise ValueError(f"{device.name}: offline charts require the standard ImuModel factory")
        ####
        for relation in identity.relationships:
            if relationships and relation.target not in index:
                raise ValueError(f"{device.name}: missing related device {relation.target}")
            ####
        ####
        for row in device.offerings:
            key = f"{device.name}/{row.profile}"
            if website and not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", part)
                                   for part in (device.name, row.profile)):
                raise ValueError(f"{key}: invalid website identifier")
            ####
            seed = 117 if row.requires_seed else None
            profile = device.resolve(row.profile, seed=seed)
            meta = profile.metadata
            if (profile.model_name, meta.vendor, meta.family) != (identity.model_name, identity.vendor, identity.family):
                raise ValueError(f"{key}: inconsistent model, vendor or family")
            ####
            if seed is not None and device.resolve(row.profile, seed=seed).config != profile.config:
                raise ValueError(f"{key}: seeded configuration is not reproducible")
            ####
            config = profile.config
            if website and (config.output_scale_accelerometer != 1 or config.output_scale_gyroscope != 1):
                raise ValueError(f"{key}: output multipliers cannot be exported in profile v1")
            ####
            if website:
                document = ProfileDocument(model_name=profile.model_name, sample_period_s=profile.sample_period_s,
                                           metadata=meta, accelerometer=config.accelerometer, gyroscope=config.gyroscope)
                decoded = ProfileDocument.model_validate_json(document.model_dump_json())
                if _loaded_profile_from_document(decoded, profile.source_path).config != config:
                    raise ValueError(f"{key}: profile export changed the configuration")
                ####
            ####
            device.describe(row.profile)
        ####
    ####
####

def main() -> None:
    """Inspect installed names without importing plugins, or validate a selected set."""
    from argparse import ArgumentParser

    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List entry point names without executing plugins")
    commands.add_parser("schema", help="Print the package manifest JSON Schema")
    check = commands.add_parser("validate", help="Validate installed plugins and local packages")
    check.add_argument("names", nargs="*", help="Trusted provider names")
    check.add_argument("--include", type=Path, action="append", default=[])
    check.add_argument("--website", action="store_true", help="Also require offline chart and export support")
    args = parser.parse_args()
    if args.command == "list":
        for name in installed_plugins():
            print(name)
        ####
    elif args.command == "schema":
        print(json.dumps(CatalogPackage.model_json_schema(), indent=2))
    else:
        try:
            selected = catalog
            for path in args.include:
                selected = selected.with_package(path)
            ####
            selected = selected.with_plugins(*args.names)
            validate_catalog(selected, website=args.website)
            print(f"Validated {len(selected)} devices and references, {len(selected.offerings())} profiles")
        except (TypeError, ValueError, ImportError) as error:
            parser.error(str(error))
        ####
    ####
####


if __name__ == "__main__":
    main()
####
