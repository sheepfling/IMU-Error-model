"""Exercise both entry point groups and the data-only adapter without hardware research."""

from dataclasses import replace
import json
from pathlib import Path
from shutil import copytree
import sys

import numpy as np
import pytest
import yaml

from imu_error_model import (
    Catalog, Company, Device, DeviceKind, Estimate, EvidenceKind, ImuModel, Product, Unknown, catalog,
    list_example_profiles, load_example_profile, load_noiseless_profile,
)
from imu_error_model.plugins import (
    CatalogPackage, ProfileProvider, installed_model_plugins, installed_plugins, load_model_plugin,
    load_package, load_plugin, validate_catalog, validate_model_plugin,
)
from imu_error_model.testing import verify_imu_model

PACKAGE = Path(__file__).resolve().parents[1] / "examples/catalog_plugin/lab_imu"


@pytest.fixture
def package(tmp_path: Path) -> Path:
    """A writable copy of the example, isolated from plugin discovery."""
    return copytree(PACKAGE, tmp_path / "data", ignore=lambda _, files: set(files) & {"__pycache__"})
####


def test_example_profiles_are_preserved() -> None:
    """Existing packaged resources need no v2 manifest, provider or profile migration."""
    names = list_example_profiles(None)
    assert names
    for name in names:
        profile = load_example_profile(name)
        companies: tuple[Company, ...] = ()
        product = None
        if profile.metadata.family == "iphone_like":
            companies = (Company(name="Apple"),)
            product = Product(kind=DeviceKind.SYSTEM_PROXY, company=companies[0].name)
        elif "synthetic" not in profile.metadata.tags and profile.metadata.grade != "biological":
            companies = (Company(name=profile.metadata.vendor),)
            product = Product(company=companies[0].name)
        ####
        device = Device(Path(name).stem, {"nominal": Estimate(profile, "Packaged example")}, product=product)
        index = Catalog(ProfileProvider([device], companies=companies))
        validate_catalog(index, website=True)
        assert device.resolve() == profile
        assert device.default_characterization.nominal() == profile.config
        model = device.create()
        assert isinstance(model, ImuModel) and model.config == profile.config
        assert device.sources() == profile.metadata.sources
    ####
####


def test_isolated_composition_and_seeded_measurements() -> None:
    extended = catalog.with_package(PACKAGE)
    validate_catalog(extended, website=True)
    assert "lab_demo" not in catalog
    demo = extended.find(model="Lab teaching example")
    assert extended["LAB_demo"] is demo
    assert demo.identity.kind is DeviceKind.SYNTHETIC
    assert demo in extended.debug_devices()
    assert demo.profiles == ("nominal", "diffusion")
    assert extended.offerings(model=demo.name, white_noise_only=True) == (demo.offerings[0],)
    assert demo.resolve().config.gyroscope.bias_std == 0
    walk = demo.resolve("diffusion")
    assert np.all(np.asarray(walk.config.gyroscope.bias_std) > 0)
    assert walk.config.gyroscope.bias_correlation_time is None
    assert all(row.noise_evidence is EvidenceKind.ASSUMED for row in demo.offerings)
    model = demo.create("diffusion", rng=np.random.default_rng(76))
    reference = ImuModel(walk.config, np.random.default_rng(76))
    for t in (0.0, 0.01, 0.02):
        a = model.measure(t, np.zeros(3), np.eye(3))
        b = reference.measure(t, np.zeros(3), np.eye(3))
        np.testing.assert_array_equal(a.delta_theta, b.delta_theta)
        np.testing.assert_array_equal(a.delta_v, b.delta_v)
    ####
    with pytest.raises(ValueError):
        validate_catalog(extended.with_package(PACKAGE))
    ####
####


def test_json_manifest_and_covariance(package: Path) -> None:
    manifest = yaml.safe_load((package / "catalog.yaml").read_text())
    white = yaml.safe_load((package / "white.yaml").read_text())
    matrix = np.array([[1, -1, 0], [-1, 4, 1], [0, 1, 9]]) * 1e-8
    white["gyroscope"] = {"noise_covariance": matrix.tolist(), "apply_clipping": False}
    (package / "white.json").write_text(json.dumps(white))
    entry = manifest["devices"][0]["profiles"]["nominal"]
    entry["path"] = "white.json"
    del entry["noise_evidence"]
    path = package / "catalog.json"
    path.write_text(json.dumps(manifest))
    device = catalog.with_package(path)["lab_demo"]
    assert isinstance(device.default_characterization.accelerometer.white_noise_density.distribution, Unknown)
    config = device.resolve().config
    assert config.accelerometer.white_noise_density == white["accelerometer"]["white_noise_density"]
    np.testing.assert_array_equal(device.default_characterization.nominal().gyroscope.noise_covariance, matrix)
    densities = np.rad2deg(np.sqrt(matrix.diagonal()))
    np.testing.assert_allclose(device.offerings[0].gyro_noise_deg_s_sqrt_hz, densities)
    for axis, density in zip("xyz", densities, strict=True):
        assert device.describe()["arw_" + axis].default == pytest.approx(density * 60)
    ####
####


def test_company_aliases_and_ambiguous_parts(package: Path) -> None:
    path = package / "catalog.yaml"
    manifest = yaml.safe_load(path.read_text())
    manifest["companies"] = [{"name": "Test lab", "aliases": ["TL"]}]
    manifest["devices"][0]["product"] = {
        "kind": "hardware", "manufacturer": "Test lab",
        "part_numbers": [{"issuer": "Test lab", "number": "TEST-001", "evidence": {"kind": "assumed"}}],
        "technologies": ["gyro_technology_mems_vibratory"],
    }
    path.write_text(yaml.safe_dump(manifest))
    index = catalog.with_package(path)
    validate_catalog(index, website=True)
    device = index.find(manufacturer="TL", part_number="test 001", issuer="TL")
    assert device.identity.company == device.identity.manufacturer == index.company("TL").name
    assert device.identity in index.manufacturer("Test lab").family("teaching").devices
    assert index.family("teaching").devices == (device.identity,)
    assert index.search(technology=index.technologies()[0]) == (device,)
    assert index.offerings(family="TEACHING", profile="diffusion") == (device.offerings[1],)
    assert index.offerings(active=True, model=device.name) == ()
    other = replace(device, name="other")
    with pytest.raises(ValueError):
        index.with_provider(ProfileProvider([other])).find(part_number="TEST001")
    ####
    with pytest.raises(ValueError):
        index.with_provider(ProfileProvider([other], companies=[Company(name="TL")])).companies()
    ####
    with pytest.raises(KeyError):
        index.find(part_number="missing")
    ####
####


@pytest.mark.parametrize("version", [True, "1", 2, None])
def test_unknown_version_rejected_before_reading_profiles(version: object) -> None:
    manifest = yaml.safe_load((PACKAGE / "catalog.yaml").read_text())
    manifest["schema_version"] = version
    with pytest.raises(ValueError):
        CatalogPackage.model_validate(manifest)
    ####
####


@pytest.mark.parametrize("fault", ["no_nominal", "reserved", "evidence", "foreign", "identity", "version", "bad_label"])
def test_invalid_package(package: Path, fault: str) -> None:
    path = package / "catalog.yaml"
    manifest = yaml.safe_load(path.read_text())
    device = manifest["devices"][0]
    profiles = device["profiles"]
    if fault == "no_nominal":
        del profiles["nominal"]
    elif fault == "reserved":
        profiles["stochastic"] = profiles.pop("diffusion")
    elif fault == "evidence":
        profiles["nominal"]["noise_evidence"] = "fabricated"
    elif fault == "foreign":
        outside = package.parent / "outside.yaml"
        outside.write_bytes((package / "white.yaml").read_bytes())
        profiles["nominal"]["path"] = "../outside.yaml"
    elif fault == "bad_label":
        device["presentation"] = {"profile_labels": {"missing": "Name"}}
    else:
        source = package / "diffusion.yaml"
        values = yaml.safe_load(source.read_text())
        if fault == "identity":
            values["model_name"] = "Another device"
        else:
            values["schema_version"] = 2
        ####
        source.write_text(yaml.safe_dump(values))
    ####
    path.write_text(yaml.safe_dump(manifest))
    with pytest.raises(ValueError):
        load_package(path)
    ####
####


@pytest.mark.parametrize("suffix", ["yaml", "json"])
def test_duplicate_keys_in_valid_manifest(package: Path, suffix: str) -> None:
    source = (package / "catalog.yaml").read_text()
    if suffix == "json":
        content = '{"schema_version":1,' + json.dumps(yaml.safe_load(source))[1:]
    else:
        content = "schema_version: 1\n" + source
    ####
    path = package / f"catalog.{suffix}"
    path.write_text(content)
    with pytest.raises(ValueError):
        load_package(path)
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


def test_cli_schema_and_data_only_validation(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from imu_error_model.plugins.__main__ import main

    monkeypatch.setattr(sys, "argv", ["plugins", "schema"])
    main()
    assert json.loads(capsys.readouterr().out) == CatalogPackage.model_json_schema()
    monkeypatch.setattr(sys, "argv", ["plugins", "validate", "--include", str(PACKAGE), "--website"])
    main()
    assert capsys.readouterr().out
    for argv in (["validate"], ["validate", "--model", "custom", "--website"],
                 ["validate", "--include", str(PACKAGE), "--include", str(PACKAGE)]):
        monkeypatch.setattr(sys, "argv", ["plugins", *argv])
        with pytest.raises(SystemExit) as error:
            main()
        ####
        assert error.value.code != 0 and capsys.readouterr().err
    ####
####


def test_cli_selects_one_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from imu_error_model.plugins.__main__ import main

    dist = tmp_path / "lab_cli-1.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Name: lab-cli\nVersion: 1\n")
    (dist / "entry_points.txt").write_text(
        "[imu_error_model.providers.v1]\ncli_profile = lab_imu:provider\n"
        "[imu_error_model.models.v1]\ncli_model = lab_imu.noiseless:NoiselessModel\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.syspath_prepend(str(PACKAGE.parent))
    for flags, expected, excluded in (([], "cli_profile", "cli_model"), (["--models"], "cli_model", "cli_profile")):
        monkeypatch.setattr(sys, "argv", ["plugins", "list", *flags])
        main()
        names = capsys.readouterr().out.splitlines()
        assert expected in names and excluded not in names
    ####
    for args in (["cli_profile"], ["--model", "cli_model"]):
        monkeypatch.setattr(sys, "argv", ["plugins", "validate", *args])
        main()
        assert capsys.readouterr().out
    ####
####


def test_measurement_validation_rejects_shared_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from imu_error_model.plugins import models

    shared = ImuModel()
    monkeypatch.setattr(models, "resolve", lambda group, name: lambda: shared)
    with pytest.raises(ValueError):
        validate_model_plugin("shared")
    ####
####
