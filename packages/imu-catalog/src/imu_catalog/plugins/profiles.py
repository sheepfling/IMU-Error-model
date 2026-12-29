"""Standard-schema providers supply validated Python objects, independently of storage."""

from __future__ import annotations

from collections.abc import Iterable
import re

from ..catalogs import Catalog, Company, CompanyProviderProtocol, Device, Estimate, ImuProfileProviderProtocol
from imu_error_model.config import ProfileDocument
from imu_error_model.model import ImuModel
from imu_error_model.profiles import LoadedProfile, profile_from_document
from imu_error_model.plugins.discovery import names, resolve

__all__ = ["ProfileProvider", "installed_plugins", "load_plugin", "validate_catalog"]

GROUP = "imu_catalog.providers.v1"


class ProfileProvider:
    """A reusable snapshot of standard-model devices built from loaded estimates."""

    def __init__(self, devices: Iterable[Device], *, companies: Iterable[Company] = ()) -> None:
        self.companies = tuple(companies)
        self._devices = tuple(devices)
        if not self._devices:
            raise ValueError("A profile provider must supply at least one device")
        ####
        if not all(isinstance(company, Company) for company in self.companies):
            raise TypeError("Expected Company records")
        ####
        for device in self._devices:
            if not isinstance(device, Device):
                raise TypeError("A profile provider must supply Device objects")
            ####
            if device.factory is not ImuModel:
                raise TypeError(f"{device.name}: use imu_error_model.models.v1 for a custom implementation")
            ####
            for estimate in device.estimates.values():
                if not isinstance(estimate, Estimate) or not isinstance(estimate.profile, LoadedProfile):
                    raise TypeError(f"{device.name}: expected a validated LoadedProfile")
                ####
            ####
        ####
    ####

    def devices(self) -> tuple[Device, ...]:
        """Return the provider's devices in declaration order, including on repeated discovery."""
        return self._devices
    ####
####


def installed_plugins() -> tuple[str, ...]:
    """List standard profile providers without importing their modules."""
    return names(GROUP)
####


def load_plugin(name: str) -> ProfileProvider:
    """Execute a named standard-profile provider and retain its validated objects."""
    provider = resolve(GROUP, name)()
    if not isinstance(provider, ImuProfileProviderProtocol) or not callable(provider.devices):
        raise TypeError(f"Plugin {name!r} must provide devices()")
    ####
    if isinstance(provider, ProfileProvider):
        return provider
    ####
    companies = provider.companies if isinstance(provider, CompanyProviderProtocol) else ()
    return ProfileProvider(provider.devices(), companies=companies)
####


def validate_catalog(index: Catalog, *, website: bool = False, relationships: bool = True) -> None:
    """Exercise discovery, identity, configuration resolution and seeded replay."""
    index.companies()
    owners: dict[str, str] = {}
    for device in index.values():
        device.presentation.check_profiles(device.name, device.profiles)
        identity = device.identity
        owner = identity.company or identity.vendor
        if website and owners.setdefault(identity.family.casefold(), owner) != owner:
            raise ValueError(f"{device.name}: family identifier {identity.family!r} belongs to another company")
        ####
        if website and device.factory is not ImuModel:
            raise ValueError(f"{device.name}: offline charts require the standard ImuModel factory")
        ####
        for relation in identity.relationships:
            if relation.target.casefold() == device.name.casefold():
                raise ValueError(f"{device.name}: a device cannot refer to itself")
            ####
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
                if profile_from_document(decoded, profile.source_path).config != config:
                    raise ValueError(f"{key}: profile export changed the configuration")
                ####
            ####
            device.describe(row.profile)
        ####
    ####
####
