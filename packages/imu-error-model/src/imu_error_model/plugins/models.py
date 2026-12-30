"""Factories for structural measurement models without a standard configuration."""

from collections.abc import Callable, Mapping
import re
from typing import Final, Self

from numpy import eye, isfinite, ndarray, zeros
from numpy.random import Generator

from ..interfaces import ImuFactoryProtocol, ImuFactoryProviderProtocol, ImuModelProtocol
from ..signals import ImuOutput
from .discovery import names, resolve

__all__ = [
    "ImuRegistry", "installed_model_plugins", "installed_model_providers",
    "load_model_factory", "load_model_plugin", "validate_model_plugin",
]

GROUP: Final = "imu_error_model.models.v1"
PROVIDERS: Final = "imu_error_model.providers.v1"


def installed_model_plugins() -> tuple[str, ...]:
    """List standalone factory entry points without executing their code."""
    return names(GROUP)
####


def installed_model_providers() -> tuple[str, ...]:
    """List provider entry points without executing their code."""
    return names(PROVIDERS)
####


class ImuRegistry:
    """A snapshot of named factories. Building the index never calls a model factory."""

    def __init__(self, *providers: ImuFactoryProviderProtocol) -> None:
        """Use local providers only. No installed extensions are loaded here."""
        self._factories: dict[str, Callable[..., object]] = {}
        self._standalone: set[str] = set()
        for provider in providers:
            self._include(repr(provider), provider())
        ####
    ####

    def _include(self, source: str, factories: object) -> None:
        """Validate the provider boundary and copy names without retaining its mapping."""
        if not isinstance(factories, Mapping):
            raise TypeError(f"Provider {source!r} must return a mapping of names to factories")
        ####
        for name, factory in factories.items():
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
                raise ValueError(f"Provider {source!r} returned invalid factory name {name!r}")
            ####
            if name in self._factories or name in self._standalone:
                raise ValueError(f"Duplicate factory {name!r} from provider {source!r}")
            ####
            if not callable(factory):
                raise TypeError(f"Factory {name!r} from provider {source!r} must be callable")
            ####
            self._factories[name] = factory
        ####
    ####

    @classmethod
    def from_plugins(cls, *providers: str) -> Self:
        """Execute selected providers, or include all providers and standalone names by default.

        Only call this with trusted providers. Standalone entry points are
        imported on factory lookup. A duplicate name never shadows another.
        """
        registry = cls()
        if not providers:
            for name in installed_model_plugins():
                if name in registry._standalone:
                    raise ValueError(f"Duplicate standalone factory {name!r}")
                ####
                registry._standalone.add(name)
            ####
            providers = installed_model_providers()
        ####
        if len(set(providers)) != len(providers):
            raise ValueError("Duplicate model provider name")
        ####
        for name in providers:
            registry._include(name, resolve(PROVIDERS, name)())
        ####
        return registry
    ####

    def names(self) -> tuple[str, ...]:
        """List every advertised factory name in sorted order."""
        return tuple(sorted(self._standalone.union(self._factories)))
    ####

    def factory(self, name: str, *, rng: Generator | None = None) -> ImuFactoryProtocol:
        """Bind a generator, if supplied, and defer construction until called."""
        if name in self._standalone:
            return _bind(name, resolve(GROUP, name), rng)
        ####
        if name not in self._factories:
            raise KeyError(f"Unknown IMU factory {name!r}")
        ####
        return _bind(name, self._factories[name], rng)
    ####
####


def load_model_factory(name: str, *, rng: Generator | None = None) -> ImuFactoryProtocol:
    """Load a standalone name or a provider:member without running unrelated providers.

    Without a generator the factory receives no arguments. An explicit
    generator is passed by reference on every call, so its stream advances.
    """
    provider, separator, member = name.partition(":")
    if separator:
        registry = ImuRegistry.from_plugins(provider)
        try:
            return registry.factory(member, rng=rng)
        except KeyError as error:
            raise ValueError(f"Provider {provider!r} has no factory {member!r}") from error
        ####
    ####
    return _bind(name, resolve(GROUP, name), rng)
####


def _bind(name: str, factory: Callable[..., object], rng: Generator | None) -> ImuFactoryProtocol:
    """Check each constructed model, whether standalone or supplied by a provider."""
    def create() -> ImuModelProtocol:
        model = factory() if rng is None else factory(rng=rng)
        if (
            isinstance(model, type)
            or not isinstance(model, ImuModelProtocol)
            or not callable(model.measure)
            or not callable(model.reset)
        ):
            raise TypeError(f"Model plugin {name!r} must return an ImuModelProtocol instance")
        ####
        return model
    ####

    return create
####


def load_model_plugin(name: str, *, rng: Generator | None = None) -> ImuModelProtocol:
    """Construct one model from an installed measurement factory."""
    return load_model_factory(name, rng=rng)()
####


def validate_model_plugin(name: str) -> None:
    """Probe initialization, an interval and reset on a disposable instance, allowing noisy outputs."""
    factory = load_model_factory(name)
    model = factory()
    if model is factory():
        raise ValueError(f"{name}: the factory must return a fresh model for every caller")
    ####

    def check(start: float, end: float, temperature: float | None = None) -> None:
        result = model.measure(
            timestamp=end,
            velocity_without_gravity=zeros(3),
            orientation_world_from_body=eye(3),
            temperature_celsius=temperature,
        )
        if not isinstance(result, ImuOutput):
            raise TypeError(f"{name}: measure must return ImuOutput")
        ####
        if (result.start_time, result.end_time) != (start, end):
            raise ValueError(f"{name}: incorrect interval after initialization, measurement or reset")
        ####
        if result.temperature_celsius != temperature:
            raise ValueError(f"{name}: expected the temperature at the end of the interval")
        ####
        for increment in (result.delta_v, result.delta_theta):
            if not isinstance(increment, ndarray) or increment.shape != (3,) or not isfinite(increment).all():
                raise ValueError(f"{name}: expected finite three-component increments")
            ####
            if start == end and increment.any():
                raise ValueError(f"{name}: the initial measurement must have zero increments")
            ####
        ####
    ####

    check(0.0, 0.0)
    check(0.0, 1.0, 21.5)
    model.reset()
    check(0.5, 0.5)
####
