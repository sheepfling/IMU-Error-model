"""One extension can advertise multiple independent measurement factories."""

from collections.abc import Callable
from importlib.metadata import EntryPoint, EntryPoints
from pathlib import Path
import sys

import numpy as np
import pytest

from imu_error_model import ImuFactoryProviderProtocol, ImuModel, ImuRegistry
from imu_error_model.plugins import (
    discovery, installed_model_providers, load_model_factory, load_model_plugin, validate_model_plugin,
)


def test_local_provider_snapshot() -> None:
    constructed = []

    def create() -> ImuModel:
        model = ImuModel()
        constructed.append(model)
        return model
    ####

    members: dict[str, Callable[[], ImuModel]] = {"other": ImuModel, "first": create}

    def family() -> dict[str, Callable[[], ImuModel]]:
        return members
    ####

    provider: ImuFactoryProviderProtocol = family
    registry = ImuRegistry(provider)
    members.clear()
    assert registry.names() == ("first", "other")
    factory = registry.factory("first")
    assert not constructed
    assert factory() is not factory()
    assert len(constructed) == 2
    with pytest.raises(KeyError):
        registry.factory("missing")
    ####
####


def test_installed_provider_discovery_and_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "family_fixture.py").write_text(
        "from imu_error_model import ImuModel\n"
        "def provider():\n"
        "    return {'model_a': ImuModel, 'model_b': ImuModel}\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "family_fixture", raising=False)
    points = EntryPoints((
        EntryPoint("family", "family_fixture:provider", "imu_error_model.providers.v1"),
        EntryPoint("single", "imu_error_model:ImuModel", "imu_error_model.models.v1"),
    ))
    monkeypatch.setattr(discovery, "entry_points", points.select)
    assert installed_model_providers() == ("family",)
    assert "family_fixture" not in sys.modules
    registry = ImuRegistry.from_plugins()
    assert registry.names() == ("model_a", "model_b", "single")
    assert isinstance(registry.factory("single")(), ImuModel)
    rng = np.random.default_rng(10)
    create = registry.factory("model_a", rng=rng)
    first, second = create(), create()
    assert isinstance(first, ImuModel) and isinstance(second, ImuModel)
    assert first is not second and first.rng is second.rng is rng
    unrelated = EntryPoint("unrelated", "missing_module:provider", "imu_error_model.providers.v1")
    monkeypatch.setattr(discovery, "entry_points", EntryPoints((*points, unrelated)).select)
    assert ImuRegistry.from_plugins("family").names() == ("model_a", "model_b")
    validate_model_plugin("family:model_a")
    assert isinstance(load_model_plugin("family:model_b"), ImuModel)
    with pytest.raises(ValueError):
        load_model_factory("family:missing")
    ####
####


def test_duplicate_names_are_ambiguous(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        ImuRegistry(lambda: {"same": ImuModel}, lambda: {"same": ImuModel})
    ####
    from imu_error_model.plugins import models

    monkeypatch.setattr(models, "installed_model_plugins", lambda: ("same",))
    monkeypatch.setattr(models, "installed_model_providers", lambda: ("family",))
    monkeypatch.setattr(models, "resolve", lambda group, name: lambda: {"same": ImuModel})
    with pytest.raises(ValueError):
        ImuRegistry.from_plugins()
    ####
    with pytest.raises(ValueError):
        ImuRegistry.from_plugins("family", "family")
    ####
    monkeypatch.setattr(models, "installed_model_plugins", lambda: ("same", "same"))
    with pytest.raises(ValueError):
        ImuRegistry.from_plugins()
    ####
####


@pytest.mark.parametrize("invalid", [None, [ImuModel], {"bad:name": ImuModel}, {1: ImuModel}, {"bad": 42}])
def test_invalid_provider_contract(invalid: object, monkeypatch: pytest.MonkeyPatch) -> None:
    from imu_error_model.plugins import models

    monkeypatch.setattr(models, "resolve", lambda group, name: lambda: invalid)
    with pytest.raises((TypeError, ValueError)):
        ImuRegistry.from_plugins("family")
    ####
####
