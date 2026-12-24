"""Lazy discovery of device estimates and optional sensitivity envelopes."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from importlib.resources import files
from math import degrees, isclose
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from numpy.random import Generator, SeedSequence

from .catalog import ScenarioParameter, realize_scenario, scenario_parameters
from .config import ImuConfig, ProfileSource
from .example_profiles import list_example_profiles, load_example_profile
from .interfaces import ImuModelProtocol
from .model import ImuModel
from .profiles import LoadedProfile

__all__ = [
    "Catalog", "Device", "Estimate", "Parameter", "catalog", "ImuProfileProviderProtocol",
    "ImuModelDescriptorProtocol", "ImuParameterDescriptorProtocol", "ImuModelFactoryProtocol", "ImuPopulationProtocol",
]


@runtime_checkable
class ImuParameterDescriptorProtocol(Protocol):
    @property
    def unit(self) -> str: ...
    @property
    def default(self) -> float | None: ...
    @property
    def adjustable(self) -> bool: ...
    @property
    def evidence(self) -> str: ...
####


@runtime_checkable
class ImuModelDescriptorProtocol(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def parameters(self) -> Mapping[str, ImuParameterDescriptorProtocol]: ...
    def list_profiles(self) -> tuple[str, ...]: ...
####


@runtime_checkable
class ImuModelFactoryProtocol(Protocol):
    def create(self, profile: str = "nominal", *, rng: Generator | None = None,
               seed: int | None = None, **values: float) -> ImuModelProtocol: ...
####


@runtime_checkable
class ImuPopulationProtocol(Protocol):
    @property
    def supports_sampling(self) -> bool: ...

    def sample(self, count: int, *, seed: int) -> tuple[LoadedProfile, ...]: ...
####


@runtime_checkable
class ImuProfileProviderProtocol(Protocol):
    def devices(self) -> Iterable[Device]: ...
####


@dataclass(frozen=True)
class Parameter:
    """A displayed quantity with explicit evidence and optional slider bounds."""

    description: str
    unit: str
    default: float | None
    evidence: str
    minimum: float | None = None
    maximum: float | None = None
    distribution: str | None = None
    scale: str | None = None
    sources: tuple[ProfileSource, ...] = field(default=(), repr=False)
    dependencies: tuple[str, ...] = ()

    @property
    def adjustable(self) -> bool:
        return self.minimum is not None
    ####
####


@dataclass(frozen=True)
class Estimate:
    """A named calibration with its own provenance and optional sensitivity controls."""

    profile: LoadedProfile
    description: str
    controls: Mapping[str, ScenarioParameter] = field(default_factory=dict)
    range_evidence: str = "estimate"
    rate_evidence: str = "estimate"
    noise_evidence: str = "estimate"
    unknown_bandwidth: bool = False

    def __post_init__(self) -> None:
        covered: set[tuple[str, str]] = set()
        for key, spec in self.controls.items():
            if key in ("profile", "seed", "rng", "self"):
                raise ValueError(f"reserved control name: {key}")
            ####
            channel, target = spec.field.split(".")
            for axis in (("accelerometer", "gyroscope") if channel == "both" else (channel,)):
                if (axis, target) in covered:
                    raise ValueError(f"duplicate control for {axis}.{target}")
                ####
                covered.add((axis, target))
                base = getattr(getattr(self.profile.config, axis), target)
                if not isinstance(base, float) or not isclose(base, spec.anchors[1] * spec.si_factor):
                    raise ValueError(f"{key} nominal must match {axis}.{target}")
                ####
            ####
        ####
        if self.controls:
            for boundary in ("optimistic", "pessimistic"):
                realize_scenario(self.profile, self.controls, boundary, None, None)
            ####
        ####
        object.__setattr__(self, "controls", MappingProxyType(dict(self.controls)))
    ####

    def describe(self, config: ImuConfig | None = None) -> dict[str, Parameter]:
        """Describe scalar model settings, optionally using a realized configuration."""
        config = self.profile.config if config is None else config
        result = {
            "output_rate": Parameter("Output frequency", "Hz", 1 / self.profile.sample_period_s, self.rate_evidence),
        }
        if self.unknown_bandwidth:
            result["bandwidth"] = Parameter("Internal bandwidth", "Hz", None, "unknown")
        ####
        for key, axis, title, unit, convert in (
                ("accel", config.accelerometer, "Accelerometer", "g", lambda x: x / 9.80665),
                ("gyro", config.gyroscope, "Gyroscope", "°/s", degrees),
        ):
            if isinstance(axis.turn_on_bias_std, float):
                result[key + "_start"] = Parameter(
                    title + " startup σ", "mg" if key == "accel" else "°/s",
                    convert(axis.turn_on_bias_std) * (1000 if key == "accel" else 1), "estimate",
                )
            ####
            if isinstance(axis.bias_std, float) and axis.bias_correlation_time is not None:
                result[key + "_bias"] = Parameter(
                    title + " in-run bias σ", "µg" if key == "accel" else "°/h",
                    convert(axis.bias_std) * (1e6 if key == "accel" else 3600), "estimate",
                )
            ####
            if "correlation" not in self.controls and axis.bias_correlation_time is not None:
                result[key + "_correlation"] = Parameter(
                    title + " bias correlation time", "s", axis.bias_correlation_time, "estimate",
                )
            ####
            if "scale" not in self.controls and isinstance(axis.scale_factor, float):
                result[key + "_scale"] = Parameter(title + " scale error", "ppm", axis.scale_factor * 1e6, "estimate")
            ####
            result[key + "_nonlinearity"] = Parameter(
                title + " full-scale gain error", "%", axis.nonlinear_factor * 100, "estimate",
                dependencies=(key + "_range",) if axis.nonlinear_factor else (),
            )
            limit = axis.measurement_range
            result[key + "_range"] = Parameter(
                title + " range", unit, None if limit is None else convert(limit),
                "unspecified" if limit is None else self.range_evidence,
            )
            if axis.noise_covariance is None:
                result[key + "_noise"] = Parameter(
                    title + " noise", "µg/√Hz" if key == "accel" else "°/s/√Hz",
                    convert(axis.white_noise_density) * (1e6 if key == "accel" else 1), self.noise_evidence,
                )
            ####
        ####
        for key, spec in self.controls.items():
            low, mode, high = spec.anchors
            result[key] = Parameter(spec.description or key, spec.unit, mode, spec.evidence,
                                    low, high, spec.distribution, spec.scale)
        ####
        return {key: replace(p, sources=self.profile.metadata.sources)
                if p.evidence in ("published", "reported", "derived", "proxy") else p for key, p in result.items()}
    ####
####


@dataclass(frozen=True)
class Device:
    """Provider-owned named estimates. The nominal estimate is always the default."""

    name: str
    estimates: Mapping[str, Estimate]
    factory: Callable[[ImuConfig, Generator | None], ImuModelProtocol] = ImuModel

    def __post_init__(self) -> None:
        if not self.name or "nominal" not in self.estimates:
            raise ValueError("a device requires a name and nominal estimate")
        ####
        if set(self.estimates).intersection({"optimistic", "pessimistic", "stochastic"}):
            raise ValueError("scenario names are reserved")
        ####
        object.__setattr__(self, "estimates", MappingProxyType(dict(self.estimates)))
    ####

    def __repr__(self) -> str:
        return f"Device({self.name!r}, profiles={self.profiles!r})"
    ####

    @property
    def profiles(self) -> tuple[str, ...]:
        return self.list_profiles()
    ####

    @property
    def parameters(self) -> dict[str, Parameter]:
        return self.describe()
    ####

    @property
    def supports_sampling(self) -> bool:
        return bool(self.estimates["nominal"].controls)
    ####

    def list_profiles(self) -> tuple[str, ...]:
        presets = ("optimistic", "pessimistic", "stochastic") if self.supports_sampling else ()
        return (*self.estimates, *presets)
    ####

    def sources(self, profile: str = "nominal") -> tuple[ProfileSource, ...]:
        return self._estimate(profile).profile.metadata.sources
    ####

    def _estimate(self, profile: str) -> Estimate:
        if profile not in self.profiles:
            raise ValueError(f"{self.name} has no profile {profile!r}. Choose from {self.profiles}")
        ####
        return self.estimates.get(profile, self.estimates["nominal"])
    ####

    def describe(self, profile: str = "nominal") -> dict[str, Parameter]:
        """Return display values and bounds. Stochastic defaults represent modal inputs."""
        estimate = self._estimate(profile)
        config = self.resolve(profile).config if profile != "stochastic" else estimate.profile.config
        result = estimate.describe(config)
        if profile in ("optimistic", "pessimistic"):
            for key, control in estimate.controls.items():
                result[key] = replace(result[key], default=control.anchors[0 if profile == "optimistic" else 2])
            ####
        ####
        for key, channel, description, unit, coefficient in (
                ("arw", config.gyroscope, "Angle random walk", "°/√h", degrees(60.0)),
                ("vrw", config.accelerometer, "Velocity random walk", "m/s/√h", 60.0),
        ):
            if channel.noise_covariance is None:
                dependency = "gyro_noise" if key == "arw" else "accel_noise"
                result[key] = Parameter(description, unit, channel.white_noise_density * coefficient,
                                        "derived", dependencies=(dependency,))
            ####
        ####
        return result
    ####

    def with_estimate(self, name: str, estimate: Estimate) -> Device:
        """Extend this device locally without replacing its default or changing the catalog."""
        if not name.strip() or name in self.profiles:
            raise ValueError(f"invalid or duplicate estimate name: {name!r}")
        ####
        return replace(self, estimates={**self.estimates, name: estimate})
    ####

    def compare_profiles(self, *names: str) -> dict[str, dict[str, Parameter]]:
        """Compare deterministic presets by default. Stochastic descriptors report modes."""
        selected = names or tuple(p for p in self.profiles if p != "stochastic")
        return {name: self.describe(name) for name in selected}
    ####

    def resolve(self, profile: str = "nominal", *, seed: int | None = None, **values: float) -> LoadedProfile:
        """Return the realized configuration before any sensor noise is drawn."""
        estimate = self._estimate(profile)
        if profile in self.estimates and not values and seed is None:
            return estimate.profile
        ####
        if profile == "stochastic":
            preset = "sample"
        elif profile in self.estimates:
            preset = "nominal"
        else:
            preset = profile
        ####
        return realize_scenario(estimate.profile, estimate.controls, preset, seed, values)
    ####

    def create(self, profile: str = "nominal", *, rng: Generator | None = None,
               seed: int | None = None, **values: float) -> ImuModelProtocol:
        """Use seed for device parameters and rng for the measurement process."""
        return self.factory(self.resolve(profile, seed=seed, **values).config, rng)
    ####

    def sample(self, count: int, *, seed: int) -> tuple[LoadedProfile, ...]:
        """Return replayable device realizations with independent child seeds."""
        if not self.supports_sampling:
            raise ValueError(f"{self.name} has no sensitivity envelope")
        ####
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("count must be a positive integer")
        ####
        children = SeedSequence(seed).spawn(count)
        return tuple(self.resolve("stochastic", seed=int(child.generate_state(1, dtype="uint64")[0]))
                     for child in children)
    ####
####


class PackagedProfiles:
    def devices(self) -> Iterator[Device]:
        resource = files("imu_error_model.data.example_profiles").joinpath("catalog.json")
        details = json.loads(resource.read_text(encoding="utf-8"))["devices"]
        for path in list_example_profiles(None):
            profile = load_example_profile(path)
            name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            spec = details.get(name, {})
            base = Estimate(
                profile, spec.get("description", profile.model_name), scenario_parameters(profile.metadata.family),
                spec.get("range_evidence", "estimate"), spec.get("rate_evidence", "estimate"),
                spec.get("noise_evidence", "estimate"), spec.get("unknown_bandwidth", False),
            )
            estimates = {"nominal": base}
            for label, variant in spec.get("alternatives", {}).items():
                data = profile.model_dump()
                for key, value in variant["fields"].items():
                    channel, field_name = key.split(".")
                    data["config"][channel][field_name] = value
                ####
                data["metadata"]["revision"] += "-" + label
                data["metadata"]["active"] = False
                estimates[label] = Estimate(LoadedProfile.model_validate(data), variant["description"],
                                            noise_evidence="assumed")
            ####
            yield Device(name, estimates)
        ####
    ####
####


class Catalog(Mapping[str, Device]):
    """An isolated index of providers, loaded on first use."""

    def __init__(self, *providers: ImuProfileProviderProtocol) -> None:
        self._providers = providers
    ####

    @cached_property
    def _index(self) -> dict[str, Device]:
        devices: dict[str, Device] = {}
        for provider in self._providers:
            for device in provider.devices():
                if device.name.casefold() in devices:
                    raise ValueError(f"duplicate device name: {device.name}")
                ####
                devices[device.name.casefold()] = device
            ####
        ####
        return devices
    ####

    def __getitem__(self, key: str) -> Device:
        return self._index[key.casefold()]
    ####

    def __iter__(self) -> Iterator[str]:
        return (device.name for device in self._index.values())
    ####

    def __len__(self) -> int:
        return len(self._index)
    ####

    def with_provider(self, provider: ImuProfileProviderProtocol) -> Catalog:
        """Add an explicit provider without modifying the shared catalog."""
        return Catalog(*self._providers, provider)
    ####

    def families(self) -> tuple[str, ...]:
        return tuple(sorted({d.resolve().metadata.family for d in self.values()}))
    ####

    def search(self, *, vendor: str = "", family: str = "", grade: str = "",
               active: bool | None = None, tag: str = "") -> tuple[Device, ...]:
        matches: list[Device] = []
        for device in self.values():
            meta = device.resolve().metadata
            if (vendor.casefold() in meta.vendor.casefold()
                    and (not family or family.casefold() == meta.family.casefold())
                    and (not grade or grade.casefold() == meta.grade.casefold())
                    and (active is None or active == meta.active)
                    and (not tag or tag in meta.tags)):
                matches.append(device)
            ####
        ####
        return tuple(matches)
    ####

    def compare(self, *names: str) -> dict[str, dict[str, Parameter]]:
        return {name: self[name].describe() for name in names}
    ####
####


catalog = Catalog(PackagedProfiles())
