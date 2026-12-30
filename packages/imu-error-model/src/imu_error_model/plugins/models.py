"""Factories for structural measurement models without a standard configuration."""

from typing import Final

from numpy import eye, isfinite, ndarray, zeros
from numpy.random import Generator

from ..interfaces import ImuFactoryProtocol, ImuModelProtocol
from ..signals import ImuOutput
from .discovery import names, resolve

__all__ = ["installed_model_plugins", "load_model_factory", "load_model_plugin", "validate_model_plugin"]

GROUP: Final = "imu_error_model.models.v1"


def installed_model_plugins() -> tuple[str, ...]:
    """List installed measurement factories without executing their code."""
    return names(GROUP)
####


def load_model_factory(name: str, *, rng: Generator | None = None) -> ImuFactoryProtocol:
    """Resolve once, then construct and check a model on each call.

    Without a generator the entry point receives no arguments. An explicit
    generator is passed by reference on every call, so its stream advances.
    """
    factory = resolve(GROUP, name)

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
