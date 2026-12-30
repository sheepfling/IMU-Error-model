"""Public discovery paths and cross-provider identifier collisions."""

from dataclasses import replace

import pytest
from pydantic import ValidationError

from imu_catalog import (
    Company, Device, DeviceKind, RelationshipKind, SensorTechnology, catalog,
)
from imu_catalog.catalogs.specifications import packaged_manifest
from imu_catalog.catalogs.discovery import Directory


def test_discover_all_products() -> None:
    assert catalog.manufacturers() == (
        "Analog Devices", "Apple", "Bosch", "Honeywell", "Intel", "Livox", "Ouster",
        "SBG Systems", "TDK InvenSense", "Trimble", "Xsens",
    )
    assert len(catalog.devices()) == 83
    for device in catalog.devices():
        identity = device.identity
        assert catalog.find(model=identity.model_name) is device
        if identity.manufacturer:
            family = catalog.manufacturer(identity.manufacturer).family(identity.family)
            assert identity in family.devices
            assert device.capabilities in family.capabilities
            assert all(c in family.characterizations for c in device.characterizations)
        else:
            assert identity.kind != DeviceKind.HARDWARE or identity.part_numbers
        ####
        for part in identity.part_numbers:
            assert part.evidence.sources
            assert catalog.find(part_number=part.number, issuer=part.issuer) is device
        ####
    ####
    assert catalog.search(kind=DeviceKind.SYSTEM_PROXY) == ()
    assert catalog.search(kind=DeviceKind.BIOLOGICAL) == (catalog["human"],)
    assert catalog.search(kind=DeviceKind.SYNTHETIC) == (catalog["ideal"],)
####


def test_filters_and_aliases() -> None:
    assert len(catalog.manufacturer("Honeywell Aerospace").family("HG1700").devices) == 5
    assert len(catalog.search(technology=SensorTechnology.GYRO_RING_LASER)) == 9
    assert SensorTechnology.ACCEL_MEMS in catalog.technologies()
    assert "industrial" in catalog.grades() and "excavator" in catalog.tags()
    assert catalog.find(model="HG1700-AG58") is catalog["hg1700ag58"]
    assert catalog.find(model="pulse 40", manufacturer="SBG") is catalog["sbg_pulse_40"]
    assert catalog.find(part_number="68905700 AA01") is catalog["hg5700aa01"]
    assert catalog.find(model="adis16470", manufacturer="ADI") is catalog["ADIS16470"]
    assert catalog.manufacturer("InvenSense").relationships[0].company == "TDK"
    assert "CTCT" in catalog.companies()
    with pytest.raises(KeyError):
        catalog.find(model="HG1700")
    ####
####


def test_oem_identifiers_and_proxy_evidence() -> None:
    sensor = catalog.find(part_number="4704959", issuer="Cat")
    assert sensor is catalog.find(part_number="95520-10", issuer="Trimble")
    assert sensor.identity in catalog.manufacturer("Caterpillar").oem_devices
    assert not catalog.search(manufacturer="Cat")
    with pytest.raises(KeyError):
        catalog.find(part_number="95520-10", issuer="Cat")
    ####
    controller = catalog.find(part_number="554-8938").identity
    assert controller.part_numbers[0].variant == "EC520-W"
    assert {link.kind for link in controller.relationships} == set(RelationshipKind)
    assert all(link.target == sensor.name for link in controller.relationships)
    proxy, = catalog.find(model="GS510").identity.relationships
    assert proxy.kind == RelationshipKind.USES_ESTIMATE and proxy.evidence.rationale
####


def test_extension_collisions() -> None:
    class Provider:
        companies = (Company(name="Example", aliases=("EX",)),)

        def devices(self) -> tuple[Device, ...]:
            return (replace(catalog["trimble_gs520"], name="other"),)
        ####
    ####

    extended = catalog.with_provider(Provider())
    assert extended.manufacturer("EX").name == "Example"
    with pytest.raises(ValueError, match="ambiguous identifier"):
        extended.find(part_number="4704959")
    ####
    assert catalog.find(part_number="4704959").name == "trimble_gs520"
####


def test_directory_rejects_ambiguous_aliases_and_missing_sources() -> None:
    with pytest.raises(ValidationError, match="ambiguous"):
        Directory(companies=(Company(name="A-B"), Company(name="Example", aliases=("ab",))))
    ####
    data = packaged_manifest().directory.model_dump(mode="json")
    data["products"]["trimble_gs520"]["part_numbers"][0]["evidence"]["sources"] = []
    with pytest.raises(ValidationError, match="unsourced"):
        Directory.model_validate(data)
    ####
####


def test_commercial_companies_and_caterpillar_issuers() -> None:
    for device in catalog.search(kind=DeviceKind.HARDWARE):
        name = device.identity.company
        assert name is not None
        assert catalog.company(name).name == name
        assert device in catalog.search(company=name)
    ####
    assemblies = catalog.search(company="Cat")
    assert assemblies == catalog.search(vendor="Caterpillar")
    assert assemblies and all(d.identity.manufacturer is None for d in assemblies)
    assert catalog["trimble_gs520"] in catalog.search(issuer="Cat")
    assert catalog["trimble_gs520"] not in assemblies
    assert catalog["ideal"].identity.company is None
    assert catalog["human"].identity.company is None
####
