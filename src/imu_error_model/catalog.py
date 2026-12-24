"""Profile discovery and bounded, per-device sensitivity studies."""

import json
from collections.abc import Mapping
from importlib.resources import files
from typing import Literal

from numpy.random import default_rng
from pydantic import BaseModel, ConfigDict

from .config import ImuConfig
from .example_profiles import list_example_profiles, load_example_profile
from .profiles import LoadedProfile


__all__ = ["ScenarioParameter", "profile_families", "scenario_parameters", "profile_scenario"]


class ScenarioParameter(BaseModel):
    """Low, nominal and high values in display units for a single control."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    field: str
    unit: str
    si_factor: float
    anchors: tuple[float, float, float]
####


def profile_families() -> dict[str, tuple[str, ...]]:
    """Group directly loadable, category-qualified names by metadata family."""
    groups: dict[str, list[str]] = {}
    for name in list_example_profiles(None):
        family = load_example_profile(name).metadata.family
        groups.setdefault(family, []).append(name)
    ####
    return {family: tuple(groups[family]) for family in sorted(groups)}
####


def scenario_parameters(family: str) -> dict[str, ScenarioParameter]:
    """Return only documented controls. Families without an envelope return an empty mapping."""
    resource = files("imu_error_model.data.example_profiles").joinpath("catalog.json")
    controls = json.loads(resource.read_text(encoding="utf-8"))["envelopes"].get(family, {})
    return {key: ScenarioParameter.model_validate(spec) for key, spec in controls.items()}
####


def profile_scenario(
        name: str,
        *,
        preset: Literal["optimistic", "nominal", "pessimistic", "sample"] = "nominal",
        seed: int | None = None,
        values: Mapping[str, float] | None = None,
) -> LoadedProfile:
    """Realize one device before simulation, with optional overrides in display units.

    Sample uses independent triangular draws with nominal modes. A shared
    control applies the same draw to both channels. Use a separate simulator RNG.
    """
    profile = load_example_profile(name)
    controls = scenario_parameters(profile.metadata.family)
    if not controls:
        raise ValueError(f"no sensitivity envelope for {profile.metadata.family}")
    ####
    overrides = {} if values is None else values
    unknown = set(overrides).difference(controls)
    if unknown:
        raise ValueError(f"unknown scenario controls: {sorted(unknown)}")
    ####
    if (preset == "sample") != (seed is not None):
        raise ValueError("provide a seed exactly when preset='sample'")
    ####
    rng = default_rng(seed) if seed is not None else None
    index = ("optimistic", "nominal", "pessimistic", "sample").index(preset)
    channels = profile.config.model_dump()
    for key, spec in controls.items():
        low, mode, high = spec.anchors
        draw = rng.triangular(low, mode, high) if rng is not None else spec.anchors[index]
        value = overrides.get(key, draw)
        if not low <= value <= high:
            raise ValueError(f"{key} must be between {low} and {high} {spec.unit}")
        ####
        channel, field = spec.field.split(".")
        for target in (("accelerometer", "gyroscope") if channel == "both" else (channel,)):
            channels[target][field] = value * spec.si_factor
        ####
    ####
    label = f"{preset}-{seed}" if seed is not None else preset
    if overrides:
        label += "-custom"
    ####
    metadata = profile.metadata.model_dump()
    metadata["revision"] += f"-scenario-{label}"
    return LoadedProfile(
        model_name=profile.model_name, source_path=profile.source_path, sample_period_s=profile.sample_period_s,
        metadata=profile.metadata.model_validate(metadata), config=ImuConfig.model_validate(channels),
    )
####
