"""The same provider works as local data and as an installed extension."""

from dataclasses import replace
from io import StringIO
from pathlib import Path
from shutil import copytree
import sys

import numpy as np
import pytest
import yaml

from examples.catalog_explorer import coverage_matrix, entries
from examples.qualification.qualify_catalog import density
from imu_error_model import (
    Catalog, Company, Device, Estimate, Unknown, catalog, load_noiseless_profile, load_profile_document_stream,
)
from imu_error_model.plugins import (
    ProfileProvider, installed_model_plugins, installed_plugins, load_model_plugin, load_package, load_plugin,
    validate_catalog, validate_model_plugin,
)
from imu_error_model.testing import verify_imu_model

PACKAGE = Path(__file__).resolve().parents[1] / "examples/catalog_plugin/lab_imu"


def test_imports_keep_the_default_catalog_distinct_from_its_modules() -> None:
    import imu_error_model.catalogs.devices as devices
    from imu_error_model import catalog as default_index
    from imu_error_model.catalog import packaged_manifest
    from imu_error_model.catalogs import specifications
    from imu_error_model.devices import Device as original_device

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
    with pytest.raises(TypeError, match="models.v1"):
        ProfileProvider([replace(device, factory=lambda config, rng: device.factory(config, rng))])
    ####
####


def test_installed_plugin_is_opt_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    info = tmp_path / "imu_lab-1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: imu-lab\nVersion: 1\n")
    (info / "entry_points.txt").write_text(
        "[imu_error_model.providers.v1]\nfixture_lab = lab_imu:provider\nbroken_lab = lab_imu:Path\n"
        "[imu_error_model.models.v1]\nfixture_lab = lab_imu.noiseless:NoiselessModel\n"
        "fixture_wrong = lab_imu:provider\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.syspath_prepend(str(PACKAGE.parent))
    monkeypatch.delitem(sys.modules, "lab_imu", raising=False)
    monkeypatch.delitem(sys.modules, "lab_imu.noiseless", raising=False)
    assert "fixture_lab" in installed_plugins()
    assert "fixture_lab" in installed_model_plugins()
    assert "fixture_wrong" not in installed_plugins()
    assert "lab_imu" not in sys.modules
    extended = catalog.with_plugins("fixture_lab")
    assert extended["lab_demo"].offerings == catalog.with_package(PACKAGE)["lab_demo"].offerings
    assert "lab_imu.noiseless" not in sys.modules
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


def test_model_dispatch_and_protocol_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("one", "two"):
        info = tmp_path / f"{name}-1.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Name: {name}\nVersion: 1\n")
        (info / "entry_points.txt").write_text(
            "[imu_error_model.models.v1]\nduplicate_lab = model_fixture:seeded\n"
            f"fixture_{name} = model_fixture:{'seeded' if name == 'one' else 'Invalid'}\n"
        )
    ####
    (tmp_path / "model_fixture.py").write_text(
        "from lab_imu.noiseless import NoiselessModel\n"
        "from imu_error_model import ImuOutput\n"
        "from numpy import zeros\n"
        "def seeded(*, rng):\n"
        "    model = NoiselessModel()\n"
        "    model.rng = rng\n"
        "    return model\n"
        "class Invalid(NoiselessModel):\n"
        "    def measure(self, **kw):\n"
        "        return ImuOutput(zeros(2), zeros(3), 0, 0, None)\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.syspath_prepend(str(PACKAGE.parent))
    monkeypatch.delitem(sys.modules, "model_fixture", raising=False)
    with pytest.raises(ValueError, match="found 2"):
        load_model_plugin("duplicate_lab")
    ####
    assert "model_fixture" not in sys.modules
    rng = np.random.default_rng(42)
    assert getattr(load_model_plugin("fixture_one", rng=rng), "rng") is rng
    with pytest.raises(ValueError, match="three-component"):
        validate_model_plugin("fixture_two")
    ####
####


def test_custom_factory_cannot_inherit_standard_predictions() -> None:
    class OtherBackend:
        def devices(self):
            demo = catalog.with_package(PACKAGE)["lab_demo"]
            yield replace(demo, factory=lambda config, rng: demo.factory(config, rng))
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
    manifest.write_text(manifest.read_text().replace("white.yaml", "tmp.yaml")
                        .replace("diffusion.yaml", "white.yaml").replace("tmp.yaml", "diffusion.yaml"))
    index = Catalog(load_package(root))
    rows = entries(index=index)
    packed = pack_device(device_records(rows, index)[0])
    base, other = (row["document"]["gyroscope"] for row in packed["profiles"])
    assert base["bias_random_walk_density"] == 1e-6
    assert (base | other)["bias_random_walk_density"] == 0
    gyro = [r for r in audit(index) if r.channel == "gyro"]
    assert len(gyro) == 2
    assert gyro[0].terms["rate_random_walk"] == "assumed"
    assert gyro[1].terms["rate_random_walk"] == "disabled · zero"
####
