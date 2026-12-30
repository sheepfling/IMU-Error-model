"""Lazy discovery of device estimates and optional sensitivity envelopes."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from math import degrees, sqrt
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Protocol, runtime_checkable

from numpy.random import Generator, PCG64, SeedSequence
from pydantic import Field
from pydantic.dataclasses import dataclass as validated_dataclass

from .specifications import PerformanceCondition, PublishedPerformance, DeviceSpec, FamilyEnvelope, characterize, packaged_manifest, realize_scenario
from ..characterizations import Characterization, ImuOverrides
from ..quantities import (
    AccelerationNoiseUnit, AccelerationUnit, AngularRateNoiseUnit, AngularRateUnit, DurationUnit, EngineeringUnit,
    EvidenceKind, FractionUnit, ParameterEstimate, Specification,
)
from ..measurement import Measurement, StationaryResult, stationary_study
from imu_error_model.plugins import load_model_plugin
from imu_error_model.config import AxisConfig, ImuConfig, ProfileDocument, ProfileMetadata, ProfileSource, SourceRole
from .discovery import (
    Company, CompanyDirectory, CompanyLink, DeviceKind, Product, SensorTechnology, normalized,
)
from .presentation import DevicePresentation, packaged_presentations
from ..example_profiles import list_example_profiles, load_example_profile
from imu_error_model.interfaces import ImuFactoryProtocol, ImuModelProtocol
from imu_error_model.model import ImuModel
from imu_error_model.profiles import LoadedProfile, profile_from_document

__all__ = [
    "ModelOperations", "AllanPrediction", "EmpiricalStudy",
    "CompanyProviderProtocol", "Manufacturer", "DeviceIdentity", "HardwareSpecification", "OperatingMode", "Capabilities", "ImuFamily",
    "Catalog", "ProfileOffering", "Device", "Estimate", "Parameter", "catalog", "ImuProfileProviderProtocol",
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
               seed: int | None = None, overrides: ImuOverrides | None = None, **values: float) -> ImuModelProtocol: ...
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


@validated_dataclass(config=Specification.model_config)
class Parameter:
    """A displayed quantity with explicit evidence and optional slider bounds."""

    description: str
    unit: str
    default: float | None
    evidence: EvidenceKind
    minimum: float | None = None
    maximum: float | None = None
    distribution: Literal["fixed", "uniform", "triangular", "gaussian", "unknown"] | None = None
    scale: Literal["linear", "log"] | None = None
    sources: tuple[ProfileSource, ...] = field(default=(), repr=False)
    dependencies: tuple[str, ...] = ()

    @classmethod
    def from_estimate(cls, parameter: ParameterEstimate | None, label: str, unit: EngineeringUnit,
                      *, dependencies: tuple[str, ...] = ()) -> Parameter:
        """Convert a typed scalar to common comparison units and preserve its provenance."""
        if parameter is None:
            return cls(label, unit.value, None, EvidenceKind.UNSPECIFIED)
        ####
        if type(parameter.unit) is not type(unit):
            raise ValueError("incompatible display unit")
        ####
        multiplier = parameter.unit.si_factor / unit.si_factor
        bounds = parameter.exploration
        value = parameter.nominal
        return cls(
            description=parameter.description or label, unit=unit.value,
            default=None if value is None else value * multiplier,
            evidence=parameter.evidence.kind, sources=parameter.evidence.sources,
            minimum=bounds.minimum * multiplier if bounds else None,
            maximum=bounds.maximum * multiplier if bounds else None,
            distribution=parameter.distribution.kind, scale="linear" if bounds else None, dependencies=dependencies,
        )
    ####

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
    controls: FamilyEnvelope | None = None
    range_evidence: EvidenceKind = EvidenceKind.ESTIMATE
    rate_evidence: EvidenceKind = EvidenceKind.ESTIMATE
    noise_evidence: EvidenceKind = EvidenceKind.ESTIMATE
    unknown_bandwidth: bool = False
    characterization: Characterization = field(init=False, repr=False)
    supplied: Characterization | None = field(default=None, repr=False)
    published: PublishedPerformance | None = field(default=None, repr=False)

    @classmethod
    def from_characterization(cls, profile: LoadedProfile, characterization: Characterization) -> Estimate:
        """Publish independent typed estimates using an existing profile for timing and origin."""
        if profile.model_name != characterization.identity:
            raise ValueError("characterization identity must match the device")
        ####
        resolved = LoadedProfile(
            model_name=profile.model_name, sample_period_s=profile.sample_period_s,
            source_path=profile.source_path, metadata=characterization.provenance, config=characterization.nominal(),
        )
        return cls(resolved, characterization.description, supplied=characterization)
    ####


    @property
    def specification(self) -> DeviceSpec:
        return DeviceSpec(description=self.description, range_evidence=self.range_evidence,
                          rate_evidence=self.rate_evidence, noise_evidence=self.noise_evidence,
                          unknown_bandwidth=self.unknown_bandwidth)
    ####

    def __post_init__(self) -> None:
        if self.supplied and self.controls:
            raise ValueError("provide either a characterization or a family envelope")
        ####
        model = self.supplied or characterize(self.profile, self.controls, self.specification)
        if self.supplied and (model.nominal() != self.profile.config or model.identity != self.profile.model_name):
            raise ValueError("supplied characterization must match the resolved profile")
        ####
        object.__setattr__(self, "characterization", model)
    ####

    def describe(self) -> dict[str, Parameter]:
        """Project physical fields into a UI index using common comparison units."""
        result = {
            "output_rate": Parameter("Output frequency", "Hz", 1 / self.profile.sample_period_s, self.rate_evidence,
                                     sources=self.profile.metadata.sources),
        }
        if self.unknown_bandwidth:
            result["bandwidth"] = Parameter("Internal bandwidth", "Hz", None, EvidenceKind.UNKNOWN)
        ####
        for key, axis, title, limit, noise, startup, bias in (
            ("accel", self.characterization.accelerometer, "Accelerometer", AccelerationUnit.G,
             AccelerationNoiseUnit.UG_ROOT_HZ, AccelerationUnit.MG, AccelerationUnit.UG),
            ("gyro", self.characterization.gyroscope, "Gyroscope", AngularRateUnit.DEG_PER_SEC,
             AngularRateNoiseUnit.DEG_PER_SEC_ROOT_HZ, AngularRateUnit.DEG_PER_SEC, AngularRateUnit.DEG_PER_HOUR),
        ):
            result[key + "_range"] = Parameter.from_estimate(axis.measurement_range, title + " range", limit)
            result[key + "_noise"] = Parameter.from_estimate(axis.white_noise_density, title + " noise", noise)
            if axis.turn_on_bias_std is not None:
                result[key + "_start"] = Parameter.from_estimate(axis.turn_on_bias_std, title + " startup σ", startup)
            ####
            if axis.bias_std is not None:
                result[key + "_bias"] = Parameter.from_estimate(axis.bias_std, title + " in-run bias σ", bias)
            ####
            if axis.bias_correlation_time is not None:
                name = "correlation" if self.characterization.shared_correlation else key + "_correlation"
                result[name] = Parameter.from_estimate(axis.bias_correlation_time, title + " bias correlation time",
                                                       DurationUnit.SECOND)
            ####
            if axis.scale_factor is not None:
                name = "scale" if self.characterization.shared_scale else key + "_scale"
                result[name] = Parameter.from_estimate(axis.scale_factor, title + " scale error", FractionUnit.PPM)
            ####
            result[key + "_nonlinearity"] = Parameter.from_estimate(
                axis.nonlinear_factor, title + " full-scale gain error", FractionUnit.PERCENT,
                dependencies=(key + "_range",),
            )
        ####
        return result
    ####
####


class DeviceIdentity(Product):
    """Resolved product roles alongside the profile's original vendor label."""

    name: str
    model_name: str = Field(pattern=r"\S")
    vendor: str = Field(pattern=r"\S")
    family: str = Field(pattern=r"\S")
####


class ProfileOffering(Specification):
    """One selectable profile. Stochastic values describe the nominal inputs before drawing."""

    device: str
    profile: str
    description: str
    revision: str
    active: bool
    requires_seed: bool
    white_noise_only: bool | None
    condition: PerformanceCondition | None
    output_hz: float | None
    accel_noise_ug_sqrt_hz: tuple[float, float, float] | None
    gyro_noise_deg_s_sqrt_hz: tuple[float, float, float] | None
    noise_evidence: EvidenceKind
    sources: tuple[ProfileSource, ...]
    caveats: tuple[str, ...]
####


def _amplitudes(axis: AxisConfig, scale: float) -> tuple[float, float, float]:
    matrix = axis.noise_covariance
    if matrix is None:
        value = axis.white_noise_density * scale
        return value, value, value
    ####
    x, y, z = (sqrt(max(0., matrix[i][i])) * scale for i in range(3))
    return x, y, z
####


class OperatingMode(Specification):
    name: str
    sample_period_s: float
    accel_clipping: bool
    gyro_clipping: bool
####


class HardwareSpecification(Specification):
    accelerometer_range: Parameter
    gyroscope_range: Parameter
    output_rate: Parameter
    bandwidth: Parameter | None = None
####


class Capabilities(Specification):
    profiles: tuple[str, ...]
    sampling: bool
    adjustable: tuple[str, ...]
    configuration: bool = True
    analytical: bool = True
    empirical: bool = True
    profile_export: bool = True
####


class ImuFamily(Specification):
    name: str
    devices: tuple[DeviceIdentity, ...]
    envelope: FamilyEnvelope | None = None
    characterizations: tuple[Characterization, ...] = ()
    capabilities: tuple[Capabilities, ...] = ()
####


class Manufacturer(Specification):
    """Direct products and separately attributed OEM part references."""

    name: str
    aliases: tuple[str, ...]
    relationships: tuple[CompanyLink, ...]
    families: tuple[ImuFamily, ...] = ()
    oem_devices: tuple[DeviceIdentity, ...] = ()

    @property
    def devices(self) -> tuple[DeviceIdentity, ...]:
        return tuple(device for family in self.families for device in family.devices)
    ####

    def family(self, name: str) -> ImuFamily:
        for family in self.families:
            if family.name.casefold() == name.casefold():
                return family
            ####
        ####
        raise KeyError(name)
    ####
####


class AllanPrediction(Protocol):
    """Independent additive Allan deviation in rad/s or m/s² at averaging times in seconds."""

    def __call__(self, sensor: str, axis: str, times: tuple[float, ...]) -> tuple[float, ...]: ...
####


class EmpiricalStudy(Protocol):
    """One stationary realization. The seed controls sensor noise, independently of population sampling."""

    def __call__(self, *, samples: int, seed: int) -> StationaryResult: ...
####


@dataclass(frozen=True)
class ModelOperations:
    """Optional operations bound to one selection. Missing capabilities are explicit."""

    configuration: LoadedProfile | None = None
    analytical: AllanPrediction | None = None
    empirical: EmpiricalStudy | None = None
    profile_export: Callable[[], ProfileDocument] | None = None
    population: ImuPopulationProtocol | None = None
####


def _export(profile: LoadedProfile) -> ProfileDocument:
    """Check that the exported profile preserves the selected configuration."""
    config = profile.config
    document = ProfileDocument(model_name=profile.model_name, sample_period_s=profile.sample_period_s,
                               metadata=profile.metadata, accelerometer=config.accelerometer, gyroscope=config.gyroscope)
    decoded = ProfileDocument.model_validate_json(document.model_dump_json())
    if profile_from_document(decoded, profile.source_path).config != config:
        raise ValueError("Profile export changed the configuration")
    ####
    return document
####


@dataclass(frozen=True)
class Device:
    """Named estimates or a single independently implemented measurement offering."""

    name: str
    estimates: Mapping[str, Estimate]
    factory: Callable[[ImuConfig, Generator | None], ImuModelProtocol] | None = ImuModel
    product: Product | None = None
    published: PublishedPerformance | None = None
    caveats: tuple[str, ...] = ()
    presentation: DevicePresentation = field(default_factory=DevicePresentation)

    measurement: Measurement | None = None

    @classmethod
    def from_model(cls, identity: DeviceIdentity, measurement: Measurement, *, caveats: tuple[str, ...] = ()) -> Device:
        """Advertise a measurement entry point without constructing it or inventing estimates."""
        return cls(identity.name, {}, factory=None, product=identity, measurement=measurement, caveats=caveats)
    ####

    def __post_init__(self) -> None:
        if self.measurement is not None:
            if (not isinstance(self.measurement, Measurement) or not isinstance(self.product, DeviceIdentity)
                    or not self.name.strip() or self.name != self.product.name or self.estimates
                    or self.factory is not None or self.published is not None):
                raise ValueError("A measurement registration needs a matching identity and no configured estimates")
            ####
        elif not self.name or "nominal" not in self.estimates or self.factory is None:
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

    @cached_property
    def identity(self) -> DeviceIdentity:
        if self.measurement is not None and isinstance(self.product, DeviceIdentity):
            return self.product
        ####
        base = self.resolve()
        product = self.product
        if product is None:
            if "synthetic" in base.metadata.tags:
                product = Product(kind=DeviceKind.SYNTHETIC)
            elif base.metadata.grade == "biological":
                product = Product(kind=DeviceKind.BIOLOGICAL)
            else:
                raise ValueError(f"{self.name}: supply a Product with a company or manufacturer")
            ####
        ####
        technologies = set(product.technologies)
        technologies.update(t for t in SensorTechnology if t.value in base.metadata.tags)
        return DeviceIdentity(
            name=self.name, model_name=base.model_name, vendor=base.metadata.vendor, family=base.metadata.family,
            company=product.company, manufacturer=product.manufacturer, kind=product.kind, aliases=product.aliases,
            part_numbers=product.part_numbers, relationships=product.relationships,
            technologies=tuple(sorted(technologies)),
        )
    ####

    @property
    def metadata(self) -> ProfileMetadata | Measurement:
        """Searchable registration metadata. Lookup never invokes a measurement plugin."""
        return self.measurement or self._configured().profile.metadata
    ####

    @property
    def hardware(self) -> HardwareSpecification:
        if self.measurement:
            raise ValueError(f"{self.name}: no standard hardware specification")
        ####
        params = self.parameters
        return HardwareSpecification(accelerometer_range=params["accel_range"], gyroscope_range=params["gyro_range"],
                                     output_rate=params["output_rate"], bandwidth=params.get("bandwidth"))
    ####

    @property
    def operating_modes(self) -> tuple[OperatingMode, ...]:
        if self.measurement:
            return ()
        ####
        p = self.resolve()
        return (OperatingMode(name="configured", sample_period_s=p.sample_period_s,
                              accel_clipping=p.config.accelerometer.apply_clipping,
                              gyro_clipping=p.config.gyroscope.apply_clipping),)
    ####

    @property
    def capabilities(self) -> Capabilities:
        operations = self.operations()
        return Capabilities(profiles=self.profiles, sampling=operations.population is not None,
                            adjustable=tuple(key for key, p in self.parameters.items() if p.adjustable),
                            configuration=operations.configuration is not None,
                            analytical=operations.analytical is not None, empirical=operations.empirical is not None,
                            profile_export=operations.profile_export is not None)
    ####

    @property
    def characterizations(self) -> tuple[Characterization, ...]:
        return tuple(estimate.characterization for estimate in self.estimates.values())
    ####

    @property
    def default_characterization(self) -> Characterization:
        return self._configured().characterization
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
        return self.measurement is None and self.default_characterization.supports_sampling
    ####

    def list_profiles(self) -> tuple[str, ...]:
        if self.measurement:
            return ("nominal",)
        ####
        envelope = self.estimates["nominal"].controls
        presets = ("optimistic", "pessimistic") if envelope and envelope.sliders() else ()
        draws = ("stochastic",) if self.supports_sampling else ()
        return (*self.estimates, *presets, *draws)
    ####

    @cached_property
    def offerings(self) -> tuple[ProfileOffering, ...]:
        """Enumerate named estimates and sensitivity presets without advancing any RNG."""
        if m := self.measurement:
            return (ProfileOffering(device=self.name, profile="nominal", description=m.description,
                                    revision=m.revision, active=m.active, requires_seed=False, condition=None,
                                    output_hz=None, white_noise_only=None, accel_noise_ug_sqrt_hz=None,
                                    gyro_noise_deg_s_sqrt_hz=None, noise_evidence=EvidenceKind.UNKNOWN,
                                    sources=m.sources, caveats=self.caveats),)
        ####
        rows = []
        for label in self.profiles:
            estimate = self._estimate(label)
            stochastic = label == "stochastic"
            resolved = estimate.profile if stochastic else self.resolve(label)
            meta = resolved.metadata
            original = estimate.published.original if estimate.published else None
            noise = estimate.characterization.accelerometer.white_noise_density
            evidence = noise.evidence.kind if noise and resolved.config.accelerometer.noise_covariance is None else estimate.noise_evidence
            description = estimate.description
            if label not in self.estimates:
                description = ("Seeded device parameter draw. " if stochastic else f"{label.title()} sensitivity preset. ") + description
            ####
            rows.append(ProfileOffering(
                device=self.name, profile=label, description=description, revision=meta.revision,
                active=meta.active and not stochastic, requires_seed=stochastic, white_noise_only="white_noise_only" in meta.tags,
                condition=original.condition if original else None, output_hz=1 / resolved.sample_period_s,
                accel_noise_ug_sqrt_hz=_amplitudes(resolved.config.accelerometer, 1e6 / 9.80665),
                gyro_noise_deg_s_sqrt_hz=_amplitudes(resolved.config.gyroscope, degrees(1.)),
                noise_evidence=evidence, sources=meta.sources, caveats=self.caveats,
            ))
        ####
        return tuple(rows)
    ####

    @property
    def documentation(self) -> tuple[ProfileSource, ...]:
        """Public documentation for this assembly, excluding borrowed proxy references."""
        return tuple(s for s in self.sources() if s.role != SourceRole.REFERENCE)
    ####

    def sources(self, profile: str = "nominal") -> tuple[ProfileSource, ...]:
        if self.measurement and profile == "nominal":
            return self.measurement.sources
        ####
        return self._estimate(profile).profile.metadata.sources
    ####

    def _configured(self) -> Estimate:
        if self.measurement:
            raise ValueError(f"{self.name}: independent implementation has no ImuConfig. Use create().")
        ####
        return self.estimates["nominal"]
    ####

    def _estimate(self, profile: str) -> Estimate:
        if profile not in self.profiles:
            raise ValueError(f"{self.name} has no profile {profile!r}. Choose from {self.profiles}")
        ####
        return self.estimates.get(profile, self._configured())
    ####

    def describe(self, profile: str = "nominal") -> dict[str, Parameter]:
        """Return display values and bounds. Stochastic defaults represent modal inputs."""
        if self.measurement and profile == "nominal":
            return {}
        ####
        estimate = self._estimate(profile)
        config = self.resolve(profile).config if profile != "stochastic" else estimate.profile.config
        result = estimate.describe()
        if profile in ("optimistic", "pessimistic"):
            for key, parameter in result.items():
                if parameter.adjustable:
                    value = parameter.minimum if profile == "optimistic" else parameter.maximum
                    result[key] = replace(parameter, default=value)
                ####
            ####
        ####
        for key, channel, description, unit, coefficient in (
                ("arw", config.gyroscope, "Angle random walk", "°/√h", degrees(60.0)),
                ("vrw", config.accelerometer, "Velocity random walk", "m/s/√h", 60.0),
        ):
            dependency = "gyro_noise" if key == "arw" else "accel_noise"
            if channel.noise_covariance is None:
                result[key] = Parameter(description, unit, channel.white_noise_density * coefficient,
                                        EvidenceKind.DERIVED, dependencies=(dependency,))
            else:
                noise = result[dependency]
                display = degrees(1.0) if key == "arw" else 1e6 / 9.80665
                for i, axis_name in enumerate("xyz"):
                    density = sqrt(max(0.0, channel.noise_covariance[i][i]))
                    component = f"{dependency}_{axis_name}"
                    result[component] = replace(
                        noise, description=f"{noise.description} ({axis_name})", default=density * display,
                        evidence=estimate.noise_evidence, distribution="fixed", sources=estimate.profile.metadata.sources,
                    )
                    result[f"{key}_{axis_name}"] = Parameter(
                        f"{description} ({axis_name})", unit, density * coefficient,
                        EvidenceKind.DERIVED, dependencies=(component,),
                    )
                ####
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

    def resolve(self, profile: str = "nominal", *, seed: int | None = None,
                overrides: ImuOverrides | None = None, **values: float) -> LoadedProfile:
        """Return the realized configuration before any sensor noise is drawn."""
        estimate = self._estimate(profile)
        if overrides is not None:
            if values:
                raise ValueError("choose typed overrides or display values")
            ####
            if (profile == "stochastic") != (seed is not None):
                raise ValueError("provide a seed exactly for a stochastic profile")
            ####
            boundary = -1 if profile == "optimistic" else 1 if profile == "pessimistic" else 0
            config = estimate.characterization.realize(seed=seed, overrides=overrides, boundary=boundary)
            base = estimate.profile
            metadata = base.metadata
            if seed is not None:
                metadata = metadata.model_copy(update={"revision": f"{metadata.revision}-scenario-sample-{seed}"})
            ####
            return LoadedProfile(model_name=base.model_name, sample_period_s=base.sample_period_s,
                                 source_path=base.source_path, metadata=metadata, config=config)
        ####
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
        return realize_scenario(estimate.profile, estimate.controls, preset, seed, values, estimate.specification,
                                model=estimate.characterization)
    ####

    def create(self, profile: str = "nominal", *, rng: Generator | None = None,
               seed: int | None = None, overrides: ImuOverrides | None = None, **values: float) -> ImuModelProtocol:
        """Use seed for device parameters and rng for the measurement process."""
        if self.measurement is not None:
            if profile != "nominal" or seed is not None or overrides is not None or values:
                raise ValueError(f"{self.name}: independent model accepts only nominal and an optional rng")
            ####
            return load_model_plugin(self.measurement.plugin, rng=rng)
        ####
        if self.factory is None:
            raise ValueError("Missing profile factory")
        ####
        return self.factory(self.resolve(profile, seed=seed, overrides=overrides, **values).config, rng)
    ####

    def operations(self, profile: str = "nominal", *, seed: int | None = None) -> ModelOperations:
        """Bind available services to a profile without constructing the measurement model."""
        if self.measurement:
            if profile != "nominal" or seed is not None:
                raise ValueError(f"{self.name}: independent implementation has no parameter draws")
            ####
            study = self.measurement.study
            if study is None:
                return ModelOperations()
            ####

            def trial(*, samples: int, seed: int) -> StationaryResult:
                return stationary_study(lambda: self.create(rng=Generator(PCG64(seed))),
                                        sample_period_s=study.sample_period_s, samples=samples)
            ####

            return ModelOperations(empirical=trial)
        ####
        selected = self.resolve(profile, seed=seed)
        population = self if self.supports_sampling else None
        if self.factory is not ImuModel:
            return ModelOperations(configuration=selected, population=population)
        ####
        config = selected.config

        def analytical(sensor: str, axis: str, times: tuple[float, ...]) -> tuple[float, ...]:
            from ..qualification.analytical import prediction

            return prediction(config, sensor, axis, times)
        ####

        def empirical(*, samples: int, seed: int) -> StationaryResult:
            return stationary_study(lambda: ImuModel(config, Generator(PCG64(seed))),
                                    sample_period_s=selected.sample_period_s, samples=samples,
                                    decode=lambda sample: sample.to_si(config))
        ####

        portable = config.output_scale_accelerometer == 1 and config.output_scale_gyroscope == 1
        return ModelOperations(configuration=selected, population=population, analytical=analytical, empirical=empirical,
                               profile_export=(lambda: _export(selected)) if portable else None)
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


@runtime_checkable
class CompanyProviderProtocol(Protocol):
    """Declare the companies referenced by commercial devices and part numbers."""

    @property
    def companies(self) -> tuple[Company, ...]: ...
####


class PackagedProfiles:
    @property
    def companies(self) -> tuple[Company, ...]:
        return packaged_manifest().directory.companies
    ####

    def devices(self) -> Iterator[Device]:
        manifest = packaged_manifest()
        presentation = packaged_presentations()
        unknown = presentation.keys() - manifest.directory.products.keys()
        if unknown:
            raise ValueError(f"Unknown presentation devices: {sorted(unknown)}")
        ####
        paths = list_example_profiles(None)
        if {Path(path).stem for path in paths} != set(manifest.directory.products):
            raise ValueError("product directory must cover all packaged profiles exactly")
        ####
        for path in paths:
            profile = load_example_profile(path)
            name = profile.source_path.stem
            spec = manifest.devices.get(name, DeviceSpec(description=profile.model_name))
            table = spec.reported
            published = table.normalized(table.nominal) if table else spec.published
            base = Estimate(
                profile, spec.description, manifest.envelope_for(profile.metadata.family),
                spec.range_evidence, spec.rate_evidence, spec.noise_evidence, spec.unknown_bandwidth, published=published,
            )
            estimates = {"nominal": base}
            for rate in spec.additional_rates_hz:
                if 1 / rate == profile.sample_period_s:
                    raise ValueError(f"{name} repeats the baseline rate")
                ####
                label = f"rate_{rate}_hz"
                meta = profile.metadata.model_copy(update={"revision": f"{profile.metadata.revision}-{rate}hz", "active": False})
                timed = profile.model_copy(update={"metadata": meta, "sample_period_s": 1 / rate})
                estimates[label] = replace(base, profile=timed, description=f"{rate} Hz. {spec.description}")
            ####
            for label, variant in spec.alternatives.items():
                estimates[label] = Estimate(variant.apply(profile, label), variant.description,
                                            range_evidence=spec.range_evidence, rate_evidence=spec.rate_evidence,
                                            noise_evidence=EvidenceKind.ASSUMED)
            ####
            if spec.study:
                study = spec.study
                label = study.label if study.kind == "bias_walk" else study.kind
                evidence = EvidenceKind.DERIVED if study.kind == "random_walk" else EvidenceKind.ASSUMED
                rate_evidence = spec.rate_evidence
                if study.kind == "bias_walk":
                    evidence = EvidenceKind.REPORTED if study.fit else spec.noise_evidence
                    if study.fit and study.fit.sample_rate_hz is not None:
                        rate_evidence = EvidenceKind.REPORTED
                    ####
                ####
                estimates[label] = Estimate(
                    study.apply(profile), study.description,
                    range_evidence=spec.range_evidence, rate_evidence=rate_evidence,
                    noise_evidence=evidence,
                    unknown_bandwidth=True,
                )
            ####
            if table and table.alternative:
                row = table.alternative
                other = table.normalized(row)
                label = row.condition.value
                if label in estimates:
                    raise ValueError(f"duplicate estimate {label} on {name}")
                ####
                estimates[label] = Estimate(
                    other.isolated_walk(profile), f"White noise from the {label} table.",
                    range_evidence=spec.range_evidence, rate_evidence=spec.rate_evidence,
                    noise_evidence=EvidenceKind.DERIVED, published=other,
                )
            ####
            reference = profile
            if spec.isolate_walk:
                if published is None:
                    raise ValueError(f"{name} needs published walk coefficients")
                ####
                reference = published.isolated_walk(profile)
                estimates["random_walk"] = Estimate(
                    reference, "Isolated white noise from published random walks.",
                    range_evidence=spec.range_evidence, rate_evidence=spec.rate_evidence,
                    noise_evidence=EvidenceKind.DERIVED,
                )
            ####
            if (published and published.gyro_density_deg_s_sqrt_hz and published.accel_density_ug_sqrt_hz
                    and "band_density" not in estimates):
                estimates["band_density"] = Estimate(
                    published.band_density(reference), "Direct density substitution. Spectral conventions may differ.",
                    range_evidence=spec.range_evidence, rate_evidence=spec.rate_evidence,
                    noise_evidence=EvidenceKind.ASSUMED,
                )
            ####
            yield Device(name, estimates, product=manifest.directory.products[name], published=published,
                         caveats=spec.caveats, presentation=presentation.get(name, DevicePresentation()))
        ####
    ####
####


@dataclass(frozen=True)
class _CatalogIndex:
    """Case-folded device names and the company directory checked against them."""

    devices: dict[str, Device]
    companies: CompanyDirectory
####


class Catalog(Mapping[str, Device]):
    """An isolated index of providers, loaded on first use."""

    def __init__(self, *providers: ImuProfileProviderProtocol) -> None:
        self._providers = providers
    ####

    @cached_property
    def _index(self) -> _CatalogIndex:
        companies = CompanyDirectory(
            company for provider in self._providers if isinstance(provider, CompanyProviderProtocol)
            for company in provider.companies
        )
        devices: dict[str, Device] = {}
        for provider in self._providers:
            for device in provider.devices():
                if not isinstance(device, Device):
                    raise TypeError("A profile provider must supply Device objects")
                ####
                if device.name.casefold() in devices:
                    raise ValueError(f"duplicate device name: {device.name}")
                ####
                companies.check_product(device.name, device.identity)
                devices[device.name.casefold()] = device
            ####
        ####
        return _CatalogIndex(devices, companies)
    ####

    def __getitem__(self, key: str) -> Device:
        return self._index.devices[key.casefold()]
    ####

    def __iter__(self) -> Iterator[str]:
        return (device.name for device in self._index.devices.values())
    ####

    def __len__(self) -> int:
        return len(self._index.devices)
    ####

    def with_provider(self, provider: ImuProfileProviderProtocol) -> Catalog:
        """Add an explicit provider without modifying the shared catalog."""
        return Catalog(*self._providers, provider)
    ####

    def with_package(self, path: str | Path) -> Catalog:
        """Add a versioned data-only catalog package."""
        from ..plugins import load_package

        return self.with_provider(load_package(path))
    ####

    def with_plugins(self, *names: str) -> Catalog:
        """Load only explicitly named trusted providers, in request order."""
        from ..plugins import load_plugin

        if len(names) != len(set(names)):
            raise ValueError("Select a provider only once")
        ####
        return Catalog(*self._providers, *(load_plugin(name) for name in names))
    ####

    def devices(self) -> tuple[Device, ...]:
        return tuple(self.values())
    ####

    def factories(self) -> Mapping[str, ImuFactoryProtocol]:
        """Advertise one nominal factory per device, keyed by its canonical name.

        Pass this bound method to ImuRegistry or register it as a provider.
        Profile selection and parameter sampling remain available through Device.
        """
        return {device.name: device.create for device in self.devices()}
    ####

    def debug_devices(self) -> tuple[Device, ...]:
        """Return synthetic, biological and system references outside hardware discovery."""
        return tuple(d for d in self.values() if d.identity.kind != DeviceKind.HARDWARE)
    ####

    def families(self) -> tuple[str, ...]:
        return tuple(sorted({d.identity.family for d in self.values()}))
    ####

    @staticmethod
    def _family(members: tuple[Device, ...]) -> ImuFamily:
        controls = [None if d.measurement else d.estimates["nominal"].controls for d in members]
        shared = controls[0] if all(c == controls[0] for c in controls) else None
        return ImuFamily(
            name=members[0].identity.family, devices=tuple(d.identity for d in members), envelope=shared,
            characterizations=tuple(c for d in members for c in d.characterizations),
            capabilities=tuple(d.capabilities for d in members),
        )
    ####

    def family(self, name: str) -> ImuFamily:
        members = self.search(family=name)
        if not name or not members:
            raise KeyError(name)
        ####
        return self._family(members)
    ####

    def grades(self) -> tuple[str, ...]:
        return tuple(sorted({d.metadata.grade for d in self.values() if d.metadata.grade}))
    ####

    def tags(self) -> tuple[str, ...]:
        return tuple(sorted({tag for d in self.values() for tag in d.metadata.tags}))
    ####

    def technologies(self) -> tuple[SensorTechnology, ...]:
        return tuple(sorted({t for d in self.values() for t in d.identity.technologies}))
    ####

    def manufacturers(self) -> tuple[str, ...]:
        """Known manufacturers only. An offering company need not manufacture the device."""
        return tuple(sorted({d.identity.manufacturer for d in self.values() if d.identity.manufacturer}))
    ####

    def companies(self) -> tuple[str, ...]:
        """All canonical names, including issuers, parents and joint ventures."""
        return self._index.companies.names
    ####

    def company(self, name: str) -> Company:
        """Look up a company by canonical name or alias, irrespective of its roles."""
        return self._index.companies.resolve(name)
    ####

    def manufacturer(self, name: str) -> Manufacturer:
        company = self.company(name)
        direct = self.search(manufacturer=company.name)
        families = tuple(self._family(tuple(d for d in direct if d.identity.family == family))
                         for family in sorted({d.identity.family for d in direct}))
        oem = tuple(d.identity for d in self.search(issuer=company.name)
                    if d.identity.manufacturer != company.name)
        return Manufacturer(name=company.name, aliases=company.aliases, relationships=company.relationships,
                            families=families, oem_devices=oem)
    ####

    def find(self, *, model: str | None = None, part_number: str | None = None,
             issuer: str | None = None, manufacturer: str | None = None,
             company: str | None = None) -> Device:
        """Resolve one exact identifier. Require disambiguation on collisions."""
        if not (model or part_number) or (issuer is not None and not part_number):
            raise ValueError("provide a model or part number, and use issuer only with a part number")
        ####
        matches = self.search(model=model, part_number=part_number, issuer=issuer, manufacturer=manufacturer, company=company)
        if not matches:
            raise KeyError((model, part_number, issuer, manufacturer, company))
        ####
        if len(matches) > 1:
            raise ValueError(f"ambiguous identifier: {[d.name for d in matches]}")
        ####
        return next(iter(matches))
    ####

    def search(self, *, vendor: str = "", family: str = "", grade: str = "",
               active: bool | None = None, tag: str = "", manufacturer: str | None = None,
               technology: SensorTechnology | None = None, kind: DeviceKind | None = None,
               model: str | None = None, part_number: str | None = None,
               issuer: str | None = None, company: str | None = None) -> tuple[Device, ...]:
        """Filter by offering company, manufacturer and issuer independently. Vendor is a text search."""
        seller = self.company(company).name if company is not None else None
        maker = self.company(manufacturer).name if manufacturer is not None else None
        owner = self.company(issuer).name if issuer is not None else None
        matches: list[Device] = []
        for device in self.values():
            identity = device.identity
            meta = device.metadata
            if seller is not None and identity.company != seller:
                continue
            ####
            if maker is not None and identity.manufacturer != maker:
                continue
            ####
            if kind is not None and kind != identity.kind:
                continue
            ####
            if technology is not None and technology not in identity.technologies:
                continue
            ####
            if model is not None and not any(normalized(model) == normalized(key) for key in
                                             (identity.name, identity.model_name, *identity.aliases)):
                continue
            ####
            if part_number is not None or owner is not None:
                if not any((owner is None or p.issuer == owner) and
                           (part_number is None or normalized(p.number) == normalized(part_number))
                           for p in identity.part_numbers):
                    continue
                ####
            ####
            if (vendor.casefold() in identity.vendor.casefold()
                    and (not family or family.casefold() == identity.family.casefold())
                    and (not grade or grade.casefold() == meta.grade.casefold())
                    and (active is None or active == meta.active)
                    and (not tag or tag in meta.tags)):
                matches.append(device)
            ####
        ####
        return tuple(matches)
    ####

    def offerings(self, *, company: str | None = None, manufacturer: str | None = None, family: str = "", model: str | None = None,
                  part_number: str | None = None, issuer: str | None = None,
                  kind: DeviceKind | None = None, profile: str | None = None, active: bool | None = None,
                  condition: PerformanceCondition | None = None, white_noise_only: bool | None = None,
                  requires_seed: bool | None = None) -> tuple[ProfileOffering, ...]:
        """Filter the actual offers, including inactive estimates on active devices."""
        devices = self.search(company=company, manufacturer=manufacturer, family=family, model=model, kind=kind,
                              part_number=part_number, issuer=issuer)
        return tuple(row for device in devices for row in device.offerings
                     if (profile is None or row.profile == profile)
                     and (active is None or row.active == active)
                     and (condition is None or row.condition == condition)
                     and (white_noise_only is None or row.white_noise_only is white_noise_only)
                     and (requires_seed is None or row.requires_seed == requires_seed))
    ####

    def configured_offerings(self) -> tuple[ProfileOffering, ...]:
        """Only profiles with standard configurations, for configuration-based analyses."""
        return tuple(row for row in self.offerings() if self[row.device].measurement is None)
    ####

    def compare(self, *names: str) -> dict[str, dict[str, Parameter]]:
        return {name: self[name].describe() for name in names}
    ####
####


catalog = Catalog(PackagedProfiles())
