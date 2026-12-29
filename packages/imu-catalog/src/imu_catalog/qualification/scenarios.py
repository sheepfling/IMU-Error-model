"""Explicit sensitivity cases for longer runs. These are outside the catalog defaults."""

from datetime import date
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
from math import isfinite, log10, sqrt
from statistics import fmean
from typing import Literal, Self, TypeAlias

import numpy as np
from pydantic import HttpUrl, NonNegativeFloat, PositiveFloat, TypeAdapter, model_validator

from ..catalogs import Catalog, catalog
from imu_error_model.config import AxisConfig, ImuConfig, ProfileDocument, ProfileMetadata, ProfileSource
from .comparison import LOG_TOLERANCE
from .ledger import Digest, Record, Sensor, load_ledger

__all__ = [
    "RunComparison", "RunScenario", "ScenarioKind", "ShortNoiseCase", "StressCase", "StressTrace",
    "XYZ", "run_scenario", "short_noise_case", "stress_case",
]

XYZ: TypeAlias = tuple[float, float, float]
ScenarioKind: TypeAlias = Literal[
    "family", "class", "persistence", "experimental", "grade", "component", "reported", "axis_fit",
    "stress", "replay", "window_fit", "walk_stress", "slow_walk", "figure_stress", "shape_stress",
    "class_stress", "drift_stress", "family_stress", "correlation_stress",
]


class RunComparison(Record):
    """One-sigma accumulated additive error by axis, in radians and m/s."""

    seconds: PositiveFloat
    gyro_rad: XYZ
    accel_m_s: XYZ
    scenario_gyro_rad: XYZ
    scenario_accel_m_s: XYZ

    def with_projection(self, *, gyro_rad: XYZ, accel_m_s: XYZ) -> Self:
        """Retain the control and native time while changing the alternative's XYZ spreads."""
        return type(self)(
            seconds=self.seconds,
            gyro_rad=self.gyro_rad,
            accel_m_s=self.accel_m_s,
            scenario_gyro_rad=gyro_rad,
            scenario_accel_m_s=accel_m_s,
        )
    ####
####


class RunScenario(Record):
    """One explicit alternative. Times are simulation examples, never validity limits."""

    device: str
    profile: str
    base_sha256: Digest
    kind: ScenarioKind
    changes_white_input: bool = False
    basis_profile: str | None = None
    label: str
    source: str
    warning: str
    document: ProfileDocument
    examples: tuple[RunComparison, ...]
    physical_run_limit_s: None = None
    allan_window_s: tuple[PositiveFloat, PositiveFloat] | None = None

    @property
    def config(self) -> ImuConfig:
        """Runnable sensitivity configuration. Retain the parent case for provenance and limits."""
        return self.document.config
    ####

    def comparison_at(self, duration_s: float) -> RunComparison | None:
        """Return an existing comparison on the same native sample grid, without interpolation."""
        if not isfinite(duration_s) or duration_s <= 0:
            raise ValueError("Expected a finite positive duration")
        ####
        dt = self.document.sample_period_s
        if duration_s < dt or duration_s > self.examples[-1].seconds + dt:
            return None
        ####
        count = round(duration_s / dt)
        return next((row for row in self.examples if round(row.seconds / dt) == count), None)
    ####

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if self.document.metadata.active or "unqualified_run" not in self.document.metadata.tags:
            raise ValueError("A sensitivity case cannot be a hardware baseline")
        ####
        if self.kind == "window_fit":
            if self.allan_window_s != (0.1, 7200.) or not self.changes_white_input:
                raise ValueError("Expected bounded figure comparison with separate white inputs")
            ####
            if any(x.seconds > 7200 for x in self.examples):
                raise ValueError("No longer projections for the bounded comparison")
            ####
        elif self.allan_window_s is not None:
            raise ValueError("Unexpected figure window")
        ####
        if not self.warning or not self.examples:
            raise ValueError("Missing run limitations or comparison")
        ####
        return self
    ####
####


class StressTrace(Record):
    """One retrospective stress fit. Sample endpoints never imply continuous support."""

    sensor: Sensor
    axis: Literal["X", "Y", "Z"]
    source_sha256: Digest
    url: str
    # Only slow terms are encoded, with W for no addition.
    model: Literal["W", "F", "R", "FR", "FG"]
    white_si: PositiveFloat
    first_s: PositiveFloat
    last_s: PositiveFloat
    white_samples_s: tuple[PositiveFloat, ...]
    slow_samples_s: tuple[PositiveFloat, ...]
    peak_decades: NonNegativeFloat
    tail_rms_decades: NonNegativeFloat

    @model_validator(mode="after")
    def check_samples(self) -> Self:
        grid = self.white_samples_s + self.slow_samples_s
        if (not self.white_samples_s or not self.slow_samples_s
                or self.white_samples_s[-1] > 1 or self.slow_samples_s[0] <= 1
                or grid != tuple(sorted(set(grid))) or (grid[0], grid[-1]) != (self.first_s, self.last_s)):
            raise ValueError("Invalid stress calibration samples")
        ####
        return self
    ####
####


class StressCase(RunScenario):
    """A deliberately separate extrapolation. No evidence interval transfers to another IMU."""

    donor_device: str | None
    traces: tuple[StressTrace, ...]

    @model_validator(mode="after")
    def check_transfer(self) -> Self:
        if (self.kind not in ("figure_stress", "shape_stress", "class_stress", "drift_stress", "family_stress", "correlation_stress")
                or "stress_only" not in self.document.metadata.tags or self.allan_window_s is not None):
            raise ValueError("Expected a separate stress case")
        ####
        if self.kind == "figure_stress":
            if len(self.traces) != 6 or len({(r.sensor, r.axis) for r in self.traces}) != 6:
                raise ValueError("Expect six retrospective channel fits")
            ####
        elif self.traces:
            raise ValueError("A transfer cannot claim a device figure fit")
        ####
        if self.kind == "family_stress":
            gyro, accel = self.document.gyroscope, self.document.accelerometer
            if (self.profile != "nominal" or self.device not in catalog or catalog[self.device].identity.family != "hg1700"
                    or gyro.bias_correlation_time is not None or accel.bias_correlation_time is not None
                    or gyro.bias_std or accel.bias_std or gyro.flicker_bias_std or accel.flicker_bias_std
                    or gyro.bias_random_walk_density or not accel.bias_random_walk_density):
                raise ValueError("Expected the separate HG1700 acceleration walk hypothesis")
            ####
        ####
        if self.kind == "correlation_stress":
            if (self.device, self.profile) != ("hg9900", "nominal"):
                raise ValueError("The correlation comparison applies only to the HG9900 baseline")
            ####
            original = catalog[self.device].resolve()
            for name in ("gyroscope", "accelerometer"):
                previous = getattr(original.config, name)
                expected = previous.model_copy(update={"bias_correlation_time": 100.})
                if previous.bias_correlation_time != 3600. or expected != getattr(self.document, name):
                    raise ValueError("Only the two HG9900 correlation times may change")
                ####
            ####
        ####
        if self.changes_white_input != (self.kind == "figure_stress"):
            raise ValueError("Only a separate figure reproduction can replace white inputs")
        ####
        if bool(self.donor_device) != (self.kind in ("shape_stress", "class_stress")):
            raise ValueError("Identify the exact source of a shape transfer")
        ####
        if [round(e.seconds) for e in self.examples] != [1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400]:
            raise ValueError("Missing sensitivity projection")
        ####
        return self
    ####
####


@lru_cache(maxsize=2)
def _cases(stress: bool) -> dict[str, RunScenario]:
    """Map exact catalog keys to inactive alternatives of the requested type."""
    name = "stress_cases.json" if stress else "run_scenarios.json"
    raw = files("imu_catalog.qualification").joinpath(name).read_bytes()
    if sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != load_ledger().inputs[name]:
        raise ValueError(f"Stale scenario file {name}")
    ####
    if stress:
        return {key: value for key, value in TypeAdapter(dict[str, StressCase]).validate_json(raw).items()}
    ####
    return TypeAdapter(dict[str, RunScenario]).validate_json(raw)
####


def _alternative(device: str, profile: str, index: Catalog, stress: bool) -> RunScenario | None:
    selected = index[device]
    if profile not in selected.profiles:
        raise ValueError(f"Unknown profile {device}/{profile}")
    ####
    if selected.name not in catalog or selected != catalog[selected.name]:
        return None
    ####
    case = _cases(stress).get(f"{selected.name}/{profile}")
    if case:
        base = selected.resolve(profile)
        if (case.device, case.profile) != (selected.name, profile) or (
            base.sample_period_s != case.document.sample_period_s
            or sha256(base.config.model_dump_json().encode()).hexdigest() != case.base_sha256
        ):
            raise ValueError(f"Stale run scenario for {selected.name}/{profile}")
        ####
    ####
    return case
####


def run_scenario(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> RunScenario | None:
    """Return the reviewed comparison or None. No stress fallback is automatic.

    Use the document explicitly. No source interval, hardware qualification
    or confidence bound transfers to a scenario. The normal resolver never calls this.
    """
    return _alternative(device, profile, index, False)
####


def stress_case(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> StressCase | None:
    """Return an additional unqualified extrapolation, independent of the review decision.

    Compare the case against the selected profile. It may change white
    noise, use a different recording or apply a donor's relative shape.
    No case changes strict horizon checks, even inside a figure's span.
    """
    case = _alternative(device, profile, index, True)
    return case if isinstance(case, StressCase) else None
####


class ShortNoiseCase(Record):
    """An isolated effective white input for sampled short-time figure readings."""

    device: str
    source: str
    source_sha256: Digest
    condition: str
    document: ProfileDocument
    warning: str
    # Keys are gyro/accel followed by X, Y or Z. Times in seconds, errors in log10 deviation.
    readings_s: dict[str, tuple[float, ...]]
    held_out_error_with_allowance: dict[str, float]
    physical_run_limit_s: None = None
####


def short_noise_case(device: str, *, index: Catalog = catalog) -> ShortNoiseCase | None:
    """Fit each measured axis at 0.1–1 s. Board studies use their original 100 Hz.

    Use leave-one-out checks for the five-point ADI grids and alternating
    checks for the denser board studies. Reject a failure on any axis.
    No transfer from a chip to an assembled product or a different source edition.
    """
    from . import figure_comparison

    selected = index[device]
    reviewed = {
        "bmi088": "757d76f18bf91c7d41fd55c85b25f8f77e34e335eb9bb53d92f27df47b4ad616",
        "icm_20948": "7ac507b197333233697b01e514c24b52b4ffcb4a6ec2055a19e0091506d08f96",
    }
    figures = {
        **{f"ADIS16475-{i}": "784f80772ebcbcec41aaa73003f9d339345d4a90806c45cceacfe0204411d825" for i in (1, 2, 3)},
        **{f"ADIS16477-{i}": "3e81c8ef6c6a03bde7ed3e75b90b07d39205ffeb35ec2389350073752afaa4c9" for i in (1, 2, 3)},
    }
    reviewed.update(figures)
    name = selected.name
    if name not in reviewed or selected != catalog[name]:
        return None
    ####
    gyro = figure_comparison(name, sensor="gyro", index=index)
    accel = figure_comparison(name, sensor="accel", index=index)
    if not gyro or not accel:
        return None
    ####
    errors: dict[str, float] = {}
    readings: dict[str, tuple[float, ...]] = {}
    axes: dict[str, AxisConfig] = {}
    for channel, panel in (("gyroscope", gyro), ("accelerometer", accel)):
        if panel.source_sha256 != reviewed[name] or panel.provisional or set(panel.axes) != set("XYZ"):
            return None
        ####
        density = []
        for axis in "XYZ":
            trace = panel.axes[axis]
            key = panel.sensor + " " + axis
            samples = [(t, log10(y * sqrt(t))) for t, y in zip(trace.tau_s, trace.observed_si, strict=True)
                       if 0.1 <= t <= 1]
            if name in figures:
                if len(samples) != 5 or samples[0][0] != 0.1 or samples[-1][0] != 1:
                    return None
                ####
            elif len(samples) < 6:
                return None
            ####
            readings[key] = tuple(t for t, _ in samples)
            values = [value for _, value in samples]
            if name in figures:
                worst = max(abs(y - fmean(values[:i] + values[i+1:])) for i, y in enumerate(values))
            else:
                train = fmean(values[::2])
                worst = max(abs(y - train) for y in values[1::2])
            ####
            errors[key] = worst + trace.reading_allowance_decades
            fitted = fmean(values)
            if errors[key] > LOG_TOLERANCE or any(
                abs(y - fitted) + trace.reading_allowance_decades > LOG_TOLERANCE for y in values
            ):
                return None
            ####
            density.append(10.0**fitted)
        ####
        x, y, z = map(float, np.square(density))
        axes[channel] = AxisConfig(noise_covariance=((x, 0., 0.), (0., y, 0.), (0., 0., z)))
    ####
    base = selected.resolve()
    if name in figures:
        source = gyro.title + " and " + accel.title
        tag, title, dt = "manufacturer_figure", "manufacturer figure", base.sample_period_s
        warning = ("The catalog sample rate is assumed for simulation. The figure does not establish the output "
                   "filter. Shared acceleration curves do not independently characterize each variant. "
                   "Do not extrapolate this white approximation below 0.1 s or above 1 s.")
    else:
        source = gyro.title
        tag, title, dt = "board_study", "board study", 0.01
        warning = "This 100 Hz study case omits filtering and slow bias. It cannot establish elapsed-run accuracy."
    ####
    reviewed_on = date(2026, 12, 26)
    metadata = ProfileMetadata(
        family=base.metadata.family,
        vendor=base.metadata.vendor,
        active=False,
        grade=f"Effective {title} noise only",
        revision=source,
        source_date=reviewed_on,
        tags=("unqualified_run", tag, "white_noise_only"),
        sources=(ProfileSource(url=HttpUrl(gyro.url), date=reviewed_on),),
    )
    doc = ProfileDocument(
        model_name=f"{name} · 0.1–1 s Allan samples · {title} only",
        sample_period_s=dt,
        metadata=metadata,
        gyroscope=axes["gyroscope"],
        accelerometer=axes["accelerometer"],
    )
    return ShortNoiseCase(
        device=name, source=source, source_sha256=gyro.source_sha256, condition=gyro.condition,
        document=doc, readings_s=readings, held_out_error_with_allowance=errors,
        warning="Independent axes assumed. Only the sampled 0.1–1 s Allan points were screened. " + warning,
    )
####
