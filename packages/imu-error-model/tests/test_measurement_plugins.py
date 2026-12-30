"""Exercise discovery, construction and validation of measurement factories."""

from pathlib import Path
import sys

import numpy as np
import pytest

from imu_error_model import ImuFactoryProtocol, ImuModel
from imu_error_model.plugins import load_model_factory, load_model_plugin, models, validate_model_plugin
from imu_error_model.testing import verify_imu_model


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
        "from lab_model import NoiselessModel\n"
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
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "examples/model_plugin"))
    monkeypatch.delitem(sys.modules, "model_fixture", raising=False)
    with pytest.raises(ValueError, match="found 2"):
        load_model_plugin("duplicate_lab")
    ####
    assert "model_fixture" not in sys.modules
    rng = np.random.default_rng(42)
    create: ImuFactoryProtocol = load_model_factory("fixture_one", rng=rng)
    first, second = create(), create()
    assert first is not second
    assert getattr(first, "rng") is getattr(second, "rng") is rng
    assert getattr(load_model_plugin("fixture_one", rng=rng), "rng") is rng
    with pytest.raises(ValueError, match="three-component"):
        validate_model_plugin("fixture_two")
    ####
####


def test_factory_resolves_once_and_constructs_on_demand(monkeypatch: pytest.MonkeyPatch) -> None:
    resolutions = 0
    instances: list[ImuModel] = []

    def build() -> ImuModel:
        instances.append(ImuModel())
        return instances[-1]
    ####

    def resolve(group: str, name: str) -> ImuFactoryProtocol:
        nonlocal resolutions
        resolutions += 1
        return build
    ####

    monkeypatch.setattr(models, "resolve", resolve)
    create = load_model_factory("ideal")
    assert not instances
    verify_imu_model(create)
    assert create() is not instances[0]
    assert resolutions == 1
    with pytest.raises(TypeError):
        load_model_plugin("ideal", rng=np.random.default_rng(7))
    ####
####


def test_factory_checks_every_result(monkeypatch: pytest.MonkeyPatch) -> None:
    products = iter((ImuModel(), ImuModel, object()))
    monkeypatch.setattr(models, "resolve", lambda group, name: lambda: next(products))
    create = load_model_factory("inconsistent")
    assert isinstance(create(), ImuModel)
    with pytest.raises(TypeError):
        create()
    ####
    with pytest.raises(TypeError):
        create()
    ####
####


def test_measurement_validation_rejects_shared_state(monkeypatch: pytest.MonkeyPatch) -> None:
    shared = ImuModel()
    monkeypatch.setattr(models, "resolve", lambda group, name: lambda: shared)
    with pytest.raises(ValueError):
        validate_model_plugin("shared")
    ####
####
