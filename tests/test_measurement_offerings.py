"""Exercise the same independent example from discovery through the offline data boundary."""

from dataclasses import replace
from importlib import import_module
from importlib.metadata import EntryPoint, EntryPoints
from pathlib import Path
import sys
import tomllib

import numpy as np
import pytest

from examples.catalog_explorer import measurement_records
from imu_catalog import (
    Catalog, Device, DeviceIdentity, DeviceKind, Measurement, ModelOperations, catalog, stationary_study,
)
from imu_catalog.plugins import ProfileProvider, validate_catalog
from imu_error_model import ImuFactoryProviderProtocol, ImuModel, ImuOutput, ImuRegistry
from imu_error_model.plugins import discovery, installed_model_plugins
from imu_error_model.testing import verify_imu_model


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> Catalog:
    """Isolate discovery even when the demo wheels have already been installed."""
    source = Path(__file__).resolve().parents[1] / "examples/independent_plugin"
    declarations = tomllib.loads((source / "pyproject.toml").read_text())["project"]["entry-points"]
    entries = EntryPoints(EntryPoint(name=name, value=value, group=group)
                          for group, items in declarations.items() for name, value in items.items())
    monkeypatch.setattr(discovery, "entry_points", entries.select)
    monkeypatch.syspath_prepend(str(source))
    for module in ("bench_model", "bench_provider"):
        monkeypatch.delitem(sys.modules, module, raising=False)
    ####
    return Catalog().with_plugins("bench")
####


def test_listing_does_not_execute_or_infer_a_configuration(bench: Catalog) -> None:
    device = bench.find(model="Bench reference")
    assert device.identity.company is None
    assert bench.search(tag="independent") == (device,)
    assert bench.family(device.identity.family).devices == (device.identity,)
    assert device.name not in catalog and not bench.configured_offerings()
    row, = bench.offerings()
    assert row.output_hz is row.gyro_noise_deg_s_sqrt_hz is row.white_noise_only is None
    assert not bench.offerings(white_noise_only=False)
    assert not device.parameters and not device.characterizations
    assert device.capabilities.empirical and not device.capabilities.analytical
    assert device.operations().configuration is device.operations().profile_export is None
    assert not device.supports_sampling
    assert measurement_records(bench, 0)[0].result is None
    assert "bench" in installed_model_plugins() and "bench_model" not in sys.modules
    with pytest.raises(ValueError):
        device.resolve()
    ####
    with pytest.raises(ValueError):
        device.create(seed=123)
    ####
    with pytest.raises(ValueError):
        device.create("optimistic")
    ####
    with pytest.raises(ValueError):
        replace(device, estimates=catalog["ideal"].estimates)
    ####
####


def test_independent_measurement_and_replay(bench: Catalog) -> None:
    validate_catalog(bench, website=True)
    device = bench["bench_imu"]
    assert device.create() is not device.create()
    cls = import_module("bench_model").BenchModel
    verify_imu_model(lambda: cls(noisy=False))
    record, = measurement_records(bench, 512)
    trial = device.operations().empirical
    result = record.result
    assert trial and result and record.measurement.study
    assert result == trial(samples=512, seed=record.measurement.study.seed)
    assert result != trial(samples=512, seed=record.measurement.study.seed + 1)
    sizes = np.rint(np.asarray(result.tau_s) / result.sample_period_s).astype(int)
    np.testing.assert_array_equal(result.pairs, 512 - 2 * sizes + 1)
    assert sizes[0] == 1 and sizes[-1] == 512 // 10
    model = cls(rng=np.random.Generator(np.random.PCG64(record.measurement.study.seed)))
    raw = [model.measure(j * result.sample_period_s, np.zeros(3), np.eye(3)) for j in range(513)]
    for measured, rates in ((result.angular_rate_rad_s, [s.angular_rate for s in raw[1:]]),
                            (result.acceleration_m_s2, [s.acceleration for s in raw[1:]])):
        expected = np.sqrt(np.mean(np.diff(rates, axis=0) ** 2, axis=0) / 2)
        np.testing.assert_allclose(measured[0], expected)
    ####
####


def test_model_without_study_can_still_be_run(bench: Catalog) -> None:
    demo = bench["bench_imu"]
    assert demo.measurement
    identity = demo.identity
    device = Device.from_model(identity, demo.measurement.model_copy(update={"study": None}))
    assert device.operations() == ModelOperations()
    assert device.create() is not None
    assert measurement_records(Catalog(ProfileProvider([device])), 512)[0].result is None
####


def test_configured_services_share_the_same_selection() -> None:
    device = catalog["cat_3338538"]
    selected = device.operations("stochastic", seed=11)
    assert selected.population is device
    assert selected.configuration is not None
    assert selected.configuration == device.resolve("stochastic", seed=11)
    assert selected.profile_export and selected.analytical and selected.empirical
    assert selected.profile_export().gyroscope == selected.configuration.config.gyroscope
    assert selected.analytical("gyro", "X", (1.0,))[0] > 0
    assert selected.empirical(samples=32, seed=7) == selected.empirical(samples=32, seed=7)
####


def test_invalid_measurement_data_is_rejected() -> None:
    class BadModel:
        def reset(self) -> None:
            pass
        ####

        def measure(self, timestamp, velocity_without_gravity, orientation_world_from_body,
                    temperature_celsius=None) -> ImuOutput:
            return ImuOutput(np.zeros(3), np.full(3, np.nan), 0., timestamp, temperature_celsius)
        ####
    ####

    with pytest.raises(ValueError):
        stationary_study(BadModel, samples=64, sample_period_s=0.01)
    ####
    with pytest.raises(ValueError):
        stationary_study(BadModel, samples=9, sample_period_s=0.01)
    ####
####


def test_catalog_provides_each_nominal_factory() -> None:
    provider: ImuFactoryProviderProtocol = catalog.factories
    registry = ImuRegistry(provider)
    assert registry.names() == tuple(sorted(catalog))
    for name in registry.names():
        factory = registry.factory(name)
        first, second = factory(), factory()
        assert first is not second
        assert isinstance(first, ImuModel) and first.config == catalog[name].resolve().config
    ####
####


def test_catalog_references_multiple_members_of_one_entry_point(monkeypatch: pytest.MonkeyPatch) -> None:
    source = Path(__file__).resolve().parents[1] / "examples/model_plugin"
    group = "imu_error_model.providers.v1"
    entries = tomllib.loads((source / "pyproject.toml").read_text())["project"]["entry-points"][group]
    points = EntryPoints(EntryPoint(name=k, value=v, group=group) for k, v in entries.items())
    monkeypatch.setattr(discovery, "entry_points", points.select)
    monkeypatch.syspath_prepend(str(source))
    monkeypatch.delitem(sys.modules, "lab_family", raising=False)
    devices = []
    for member in ("lab_quiet", "lab_noisy"):
        identity = DeviceIdentity(name=member, model_name=member, vendor="Lab",
                                  family="Synthetic", kind=DeviceKind.SYNTHETIC)
        reference = Measurement(plugin=f"lab_family:{member}", revision="1", description="Test fixture")
        devices.append(Device.from_model(identity, reference))
    ####
    index = Catalog(ProfileProvider(devices))
    registry = ImuRegistry(index.factories)
    assert registry.names() == ("lab_noisy", "lab_quiet")
    assert "lab_family" not in sys.modules
    validate_catalog(index, website=True)
    rng = np.random.default_rng(17)
    quiet = registry.factory("lab_quiet", rng=rng)()
    noisy = index["lab_noisy"].create()
    assert isinstance(quiet, ImuModel) and isinstance(noisy, ImuModel)
    assert quiet.rng is rng
    assert quiet.config.gyroscope.white_noise_density < noisy.config.gyroscope.white_noise_density
####


@pytest.mark.parametrize("name", ["bad:", ":missing", "provider:one:two"])
def test_measurement_rejects_malformed_provider_names(name: str) -> None:
    with pytest.raises(ValueError):
        Measurement(plugin=name, revision="1", description="Test fixture")
    ####
####
