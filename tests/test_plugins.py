"""The same provider works as local data and as an installed extension."""

from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
from shutil import copytree
import sys

import numpy as np
import pytest
import yaml

from examples.catalog_explorer import coverage_matrix, entries
from examples.qualification.qualify_catalog import density
from imu_error_model import load_profile_document_stream
from imu_catalog import Catalog, Company, Device, Estimate, Unknown, catalog, load_noiseless_profile
from imu_error_model.plugins import installed_model_plugins, load_model_plugin, validate_model_plugin
from imu_catalog.plugins import ProfileProvider, installed_plugins, load_package, load_plugin, validate_catalog
from imu_error_model.testing import verify_imu_model

PACKAGE = Path(__file__).resolve().parents[1] / "examples/catalog_plugin/lab_imu"


def test_imports_keep_the_default_catalog_distinct_from_its_modules() -> None:
    import imu_catalog.catalogs.devices as devices
    from imu_catalog import catalog as default_index
    from imu_catalog.catalogs.specifications import packaged_manifest
    from imu_catalog.catalogs import specifications
    from imu_catalog import Device as original_device

    assert devices.catalog is default_index is catalog
    assert packaged_manifest is specifications.packaged_manifest
    assert original_device is Device is devices.Device
####


def test_optional_evidence_retains_configured_baseline(tmp_path: Path) -> None:
    root = copytree(PACKAGE, tmp_path / "data")
    manifest = root / "catalog.yaml"
    manifest.write_text(manifest.read_text().replace("        noise_evidence: assumed\n", ""))
    white = root / "white.yaml"
    white.write_text(white.read_text().replace("apply_clipping: false", "measurement_range: 25"))
    index = Catalog(load_package(root))
    validate_catalog(index, website=True)
    device = index["lab_demo"]
    configuration = device.resolve().config
    assert configuration.gyroscope.white_noise_density == 0.0001
    assert configuration.accelerometer.white_noise_density == 0.001
    assert configuration.accelerometer.measurement_range == configuration.gyroscope.measurement_range == 25
    model = device.default_characterization
    assert model.nominal() == configuration and not device.supports_sampling
    for channel in (model.accelerometer, model.gyroscope):
        for parameter in (channel.white_noise_density, channel.measurement_range):
            assert parameter is not None and isinstance(parameter.distribution, Unknown)
            assert parameter.nominal is None and parameter.evidence.kind == "unknown"
        ####
    ####
    assert device.offerings[0].noise_evidence == "unknown"
    assert entries(index=index)[0].document.gyroscope == configuration.gyroscope
####


def test_correlated_profile_preserves_covariance_in_offline_plots(tmp_path: Path) -> None:
    root = copytree(PACKAGE, tmp_path / "data")
    white = root / "white.yaml"
    source = yaml.safe_load(white.read_text())
    matrix = np.array([[1, -1, 0], [-1, 4, 1], [0, 1, 9]]) * 1e-8
    source["gyroscope"] = {"noise_covariance": matrix.tolist(), "apply_clipping": False}
    white.write_text(yaml.safe_dump(source))
    index = Catalog(load_package(root))
    validate_catalog(index, website=True)
    row = entries(index=index, samples=2048)[0]
    np.testing.assert_allclose(density(row.document.gyroscope), [1e-4, 2e-4, 3e-4])
    np.testing.assert_array_equal(row.covariance["gyroscope"], matrix)
    np.testing.assert_array_equal(row.document.gyroscope.noise_covariance, matrix)
    assert row.native_y and row.preview_y
    np.testing.assert_allclose(row.preview_y, np.rad2deg(1e-4) / np.sqrt(row.preview_x))
####


def test_package_isolation_and_offline_exports() -> None:
    extended = catalog.with_package(PACKAGE)
    validate_catalog(extended, website=True)
    assert "lab_demo" not in catalog
    demo = extended.find(model="Lab teaching example")
    assert demo.profiles == ("nominal", "diffusion")
    assert demo.resolve().config.gyroscope.bias_random_walk_density == 0
    assert demo.resolve("diffusion").config.gyroscope.bias_random_walk_density == 1e-6
    with pytest.raises(ValueError, match="duplicate device"):
        validate_catalog(extended.with_package(PACKAGE))
    ####
    rows = entries(index=Catalog(load_package(PACKAGE)))
    assert len(rows) == 2
    for row in rows:
        assert row.citations[0].source == row.offering.sources[0]
        assert row.offering.noise_evidence == "assumed"
        assert row.horizon["basis"] == "extension" and not row.horizon["figure_ranges_s"]
        loaded = load_profile_document_stream(StringIO(row.document.model_dump_json()))
        assert loaded.config == demo.resolve(row.offering.profile).config
    ####
####


def test_package_hardware_discovery(tmp_path: Path) -> None:
    root = copytree(PACKAGE, tmp_path / "data")
    manifest = root / "catalog.yaml"
    # Use a temporary, explicitly illustrative hardware identity for discovery.
    text = manifest.read_text().replace("devices:", "companies: [{name: Test lab, aliases: [TL]}]\ndevices:")
    text = text.replace("kind: synthetic", """kind: hardware
      manufacturer: Test lab
      part_numbers:
        - issuer: Test lab
          number: TEST-001
          evidence: {kind: assumed}""")
    manifest.write_text(text)
    extended = catalog.with_package(manifest)
    validate_catalog(extended, website=True)
    assert extended.find(manufacturer="TL", part_number="TEST-001").name == "lab_demo"
    assert extended.family("teaching").devices[0].name == "lab_demo"
    review = coverage_matrix(entries(index=extended))["lab_demo"]
    assert review["gyro"]["terms"]["white"] == "assumed"
    assert review["accel"]["review"] is None
####


@pytest.mark.parametrize(("before", "after", "reason"), [
    ("schema_version: 1", "schema_version: 2", "schema_version"),
    ("nominal:", "different:", "nominal"),
    ("diffusion:", "nominal:", "Duplicate"),
    ("diffusion:", "stochastic:", "reserved"),
    ("white.yaml", "../outside.yaml", "inside"),
    ("noise_evidence: assumed", "noise_evidence: fabricated", "noise_evidence"),
])
def test_reject_invalid_packages(tmp_path: Path, before: str, after: str, reason: str) -> None:
    root = copytree(PACKAGE, tmp_path / "data")
    manifest = root / "catalog.yaml"
    (tmp_path / "outside.yaml").write_bytes((root / "white.yaml").read_bytes())
    manifest.write_text(manifest.read_text().replace(before, after))
    with pytest.raises(ValueError, match=reason):
        load_package(root)
    ####
####


def test_reject_inconsistent_profile(tmp_path: Path) -> None:
    root = copytree(PACKAGE, tmp_path / "data")
    profile = root / "diffusion.yaml"
    profile.write_text(profile.read_text().replace("Teaching IMU", "Another device"))
    with pytest.raises(ValueError, match="inconsistent"):
        load_package(root)
    ####
####


def test_standard_provider_accepts_loaded_objects() -> None:
    profile = load_noiseless_profile()
    device = Device("lab_reference", {"nominal": Estimate(profile, "Zero-error reference")})
    company = Company(name="Example manufacturer", aliases=("EM",))
    provider = ProfileProvider(iter([device]), companies=[company])
    index = Catalog(provider)
    validate_catalog(index, website=True)
    assert provider.devices() == (device,) and provider.companies == (company,)
    assert company.name in index.companies()
    assert index["lab_reference"].resolve().config == profile.config
    assert "lab_reference" not in catalog
    factory = device.factory
    assert factory is not None
    with pytest.raises(TypeError, match="models.v1"):
        ProfileProvider([replace(device, factory=lambda config, rng: factory(config, rng))])
    ####
####


def test_installed_plugin_is_opt_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    info = tmp_path / "imu_lab-1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: imu-lab\nVersion: 1\n")
    (info / "entry_points.txt").write_text(
        "[imu_catalog.providers.v1]\nfixture_lab = lab_imu:provider\nbroken_lab = lab_imu:Path\n"
        "[imu_error_model.models.v1]\nfixture_lab = lab_model:NoiselessModel\n"
        "fixture_wrong = lab_imu:provider\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.syspath_prepend(str(PACKAGE.parent))
    monkeypatch.syspath_prepend(str(PACKAGE.parents[1] / "model_plugin"))
    monkeypatch.delitem(sys.modules, "lab_imu", raising=False)
    monkeypatch.delitem(sys.modules, "lab_model", raising=False)
    assert "fixture_lab" in installed_plugins()
    assert "fixture_lab" in installed_model_plugins()
    assert "fixture_wrong" not in installed_plugins()
    assert "lab_imu" not in sys.modules
    extended = catalog.with_plugins("fixture_lab")
    assert extended["lab_demo"].offerings == catalog.with_package(PACKAGE)["lab_demo"].offerings
    assert "lab_model" not in sys.modules
    first = load_model_plugin("fixture_lab")
    assert load_model_plugin("fixture_lab") is not first
    verify_imu_model(lambda: load_model_plugin("fixture_lab"))
    validate_model_plugin("fixture_lab")
    with pytest.raises(TypeError, match="ImuModelProtocol"):
        load_model_plugin("fixture_wrong")
    ####
    with pytest.raises(TypeError, match="rng"):
        load_model_plugin("fixture_lab", rng=np.random.default_rng(3))
    ####
    with pytest.raises(ValueError, match="found 0"):
        load_model_plugin("broken_lab")
    ####
    with pytest.raises(ValueError, match="found 0"):
        load_plugin("missing_example_provider")
    ####
    with pytest.raises(TypeError, match="devices"):
        load_plugin("broken_lab")
    ####
####


def test_custom_factory_cannot_inherit_standard_predictions() -> None:
    class OtherBackend:
        def devices(self):
            demo = catalog.with_package(PACKAGE)["lab_demo"]
            factory = demo.factory
            assert factory is not None
            yield replace(demo, factory=lambda config, rng: factory(config, rng))
        ####
    ####

    index = Catalog(OtherBackend())
    validate_catalog(index)
    with pytest.raises(ValueError, match="standard ImuModel"):
        entries(index=index)
    ####
####


def test_alternate_profile_clears_omitted_baseline_fields(tmp_path: Path) -> None:
    from examples.catalog_explorer import device_records, pack_device
    from research.allan.audit import audit

    root = copytree(PACKAGE, tmp_path / "data")
    manifest = root / "catalog.yaml"
    package = yaml.safe_load(manifest.read_text())
    profiles = package["devices"][0]["profiles"]
    profiles["nominal"], profiles["diffusion"] = profiles["diffusion"], profiles["nominal"]
    manifest.write_text(yaml.safe_dump(package, sort_keys=False))
    index = Catalog(load_package(root))
    rows = entries(index=index)
    device, = device_records(rows, index)
    packed = json.loads(json.dumps(pack_device(device), allow_nan=False))
    by_profile = {row["offering"]["profile"]: row["document"]["gyroscope"] for row in packed["profiles"]}
    base, other = by_profile["nominal"], by_profile["diffusion"]
    assert base["bias_random_walk_density"] == index["lab_demo"].resolve().config.gyroscope.bias_random_walk_density
    assert base["bias_random_walk_density"] > 0
    assert (base | other)["bias_random_walk_density"] == 0
    gyro = {r.profile: r.terms["rate_random_walk"] for r in audit(index) if r.channel == "gyro"}
    assert gyro == {"nominal": "assumed", "diffusion": "disabled · zero"}
####
