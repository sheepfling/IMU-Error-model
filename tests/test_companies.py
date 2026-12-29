"""Commercial identity is independent of simulation inputs and part-number ownership."""

from dataclasses import replace

import pytest
from pydantic import ValidationError

from imu_error_model import (
    Catalog, Company, CompanyLink, CompanyRole, Device, DeviceKind, Estimate, Evidence,
    EvidenceKind, PartNumber, Product, load_example_profile, load_noiseless_profile,
)
from imu_error_model.plugins import CatalogPackage, ProfileProvider, validate_catalog


def instrument(product: Product, name: str = "demo") -> Device:
    """Use a deterministic fixture to exercise discovery without any hardware claims."""
    return Device(name, {"nominal": Estimate(load_noiseless_profile(), "Discovery fixture")}, product=product)
####


def test_brand_manufacturer_and_part_issuer_are_independent() -> None:
    seller = Company(name="Example Systems", aliases=("ES",))
    factory = Company(name="Example Instruments", aliases=("EI",))
    issuer = Company(name="Parts Co")
    part = PartNumber(issuer=issuer.name, number="A-15", evidence=Evidence(kind=EvidenceKind.ASSUMED))
    unknown = instrument(Product(company=seller.name, part_numbers=(part,)))
    known = instrument(Product(company=seller.name, manufacturer=factory.name), "other")
    index = Catalog(ProfileProvider([unknown, known], companies=[seller, factory, issuer]))
    validate_catalog(index, website=True)

    assert index.company("e-s") == seller
    assert index.search(company="ES") == (unknown, known)
    assert index.find(company="es", part_number="A15", issuer="parts_co") is unknown
    assert index.offerings(company="ES", manufacturer="EI") == known.offerings
    assert index.search(company="Parts Co") == ()
    assert index.search(manufacturer="ES") == ()
    assert index.manufacturers() == (factory.name,)
    assert unknown.identity.manufacturer is None
    assert unknown.identity.vendor == unknown.resolve().metadata.vendor
    assert index.manufacturer("EI").devices == (known.identity,)
    with pytest.raises(KeyError):
        index.company("missing")
    ####
####


@pytest.mark.parametrize("kind", [DeviceKind.HARDWARE, DeviceKind.SYSTEM_PROXY])
def test_commercial_identity_requires_a_company(kind: DeviceKind) -> None:
    with pytest.raises(ValidationError):
        Product(kind=kind)
    ####
    with pytest.raises(ValidationError):
        Product(kind=kind, company="  ")
    ####
    device = instrument(Product(kind=kind, company="Undeclared"))
    with pytest.raises(ValueError):
        Catalog(ProfileProvider([device]))[device.name]
    ####
####


def test_vendor_text_does_not_register_a_company() -> None:
    profile = load_example_profile("ADIS16470")
    device = Device("bare", {"nominal": Estimate(profile, "Bare profile")})
    with pytest.raises(ValueError):
        validate_catalog(Catalog(ProfileProvider([device])))
    ####
####


@pytest.mark.parametrize("kind", [DeviceKind.BIOLOGICAL, DeviceKind.SYNTHETIC])
def test_reference_profiles_need_no_commercial_identity(kind: DeviceKind) -> None:
    device = instrument(Product(kind=kind))
    index = Catalog(ProfileProvider([device]))
    validate_catalog(index, website=True)
    assert index.companies() == ()
    assert index[device.name].identity.company is None
####


@pytest.mark.parametrize("product", [
    {"company": "ES"},
    {"company": "Example Systems", "manufacturer": "Unregistered"},
    {"company": "Example Systems", "part_numbers": [
        {"issuer": "ES", "number": "001", "evidence": {"kind": "assumed"}},
    ]},
])
def test_manifest_rejects_noncanonical_references_before_file_access(product: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CatalogPackage.model_validate({
            "schema_version": 1,
            "companies": [{"name": "Example Systems", "aliases": ["ES"]}],
            "devices": [{"name": "test", "product": product, "profiles": {
                "nominal": {"path": "test.yaml", "description": "Fixture"},
            }}],
        })
    ####
####


def test_company_relationships_need_sources_and_named_targets() -> None:
    with pytest.raises(ValidationError):
        CompanyLink(role=CompanyRole.PARENT, company="Parent", evidence=Evidence(kind=EvidenceKind.ASSUMED))
    ####
    source = load_noiseless_profile().metadata.sources
    link = CompanyLink(role=CompanyRole.PARENT, company="Parent", evidence=Evidence(kind=EvidenceKind.ASSUMED, sources=source))
    child = Company(name="Child", relationships=(link,))
    device = instrument(Product(manufacturer=child.name))
    provider = ProfileProvider([device], companies=[child])
    with pytest.raises(ValueError):
        Catalog(provider).companies()
    ####
    with pytest.raises(ValueError):
        Catalog(ProfileProvider([device], companies=[Company(name="Parent", relationships=(link,))])).companies()
    ####
    index = Catalog(ProfileProvider([device], companies=[child, Company(name="Parent")]))
    assert index.company("Child").relationships == (link,)
    assert index.search(company="Parent") == ()
####


def test_multiple_providers_share_canonical_company_independent_of_order() -> None:
    declared = Company(name="Shared", aliases=("SH",))
    first = instrument(Product(manufacturer=declared.name))
    second = replace(first, name="second")
    full = ProfileProvider([first], companies=[declared])
    minimal = ProfileProvider([second], companies=[Company(name="Shared")])
    for index in (Catalog(full, minimal), Catalog(minimal, full)):
        assert index.companies() == (declared.name,)
        assert index.company("sh") == declared
        assert {d.name for d in index.search(company="SH")} == {first.name, second.name}
    ####
    conflict = ProfileProvider([second], companies=[Company(name="Shared", aliases=("Other",))])
    with pytest.raises(ValueError):
        Catalog(full, conflict).devices()
    ####
####
