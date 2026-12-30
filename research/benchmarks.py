"""Small reviewed numerical witnesses. Full simulation reports belong under artifacts/."""

from collections.abc import Iterable, Mapping
from typing import Any, Literal, Self

from pydantic import NonNegativeFloat, PositiveFloat, PositiveInt, StrictInt, model_validator

from .records import Record, decode, manifest


class RunCheck(Record):
    """Numerical checks on one profile, separate from elapsed hardware qualification."""

    native_simulation_s: PositiveFloat
    largest_tested_tau_s: PositiveFloat
    max_relative_adev_error: NonNegativeFloat | None
####


class Estimate(Record):
    """One simulated Allan deviation triad, in SI units at the actual averaging time."""

    seconds: PositiveFloat
    simulated_allan_si: tuple[NonNegativeFloat, NonNegativeFloat, NonNegativeFloat]
####


class Simulation(Record):
    """Both channels share the native period and the averaging times used for plotting."""

    period_s: PositiveFloat
    gyro: tuple[Estimate, ...]
    accel: tuple[Estimate, ...]

    @model_validator(mode="after")
    def common_grid(self) -> Self:
        times = tuple(step.seconds for step in self.gyro)
        if not times or times != tuple(sorted(set(times))) or times != tuple(step.seconds for step in self.accel):
            raise ValueError("Expected a shared, strictly increasing simulation time grid")
        ####
        if times[0] < self.period_s:
            raise ValueError("Averaging times must cover at least one period")
        ####
        return self
    ####
####


class Methods(Record):
    role: str
    slow_terms: str
    units: str
    variance_rows: tuple[str, ...]
    quantiles: tuple[float, ...]
    simulation: str
    runs: PositiveInt
    windows: PositiveInt
    seed: StrictInt
####


class Sensitivity(Record):
    """Independent numerical checks keyed by the exact device/profile, separate from hardware evidence."""

    methods: Methods
    simulation: dict[str, Simulation]
####


class NumericalReview(Record):
    """Keys are exact device/profile IDs, then the gyro and accel channels."""

    schema_version: Literal[1] = 1
    horizons: dict[str, dict[Literal["gyro", "accel"], RunCheck]]
    sensitivity: Sensitivity
    diagnostics: dict[str, Any]
####


def reviewed() -> NumericalReview:
    return NumericalReview.model_validate(decode(manifest().datasets["allan.verification"].file.read_bytes()))
####


def horizon_checks(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[Literal["gyro", "accel"], RunCheck]]:
    """Select the expensive numerical results. All other horizon fields come from the current ledger."""
    checks: dict[str, dict[Literal["gyro", "accel"], RunCheck]] = {}
    for row in rows:
        key = f"{row['device']}/{row['profile']}"
        channel = row["sensor"]
        pair = checks.setdefault(key, {})
        if channel not in ("gyro", "accel") or channel in pair:
            raise ValueError(f"Unexpected numerical result for {key}/{channel}")
        ####
        pair[channel] = RunCheck.model_validate({k: row[k] for k in RunCheck.model_fields})
    ####
    if any(len(value) != 2 for value in checks.values()):
        raise ValueError("Missing numerical result for a channel")
    ####
    return checks
####


def sensitivity_samples(audit: dict) -> dict:
    """Map run IDs to native-grid simulated Allan estimates. Analytical terms are recalculated separately."""
    return {
        "methods": audit["methods"],
        "simulation": {
            key: {
                "period_s": run["period_s"],
                **{
                    sensor: [
                        {field: step[field] for field in ("seconds", "simulated_allan_si")} for step in run[sensor]
                    ]
                    for sensor in ("gyro", "accel")
                },
            }
            for key, run in audit["simulation"].items()
        },
    }
####


def diagnostics(endpoint: dict, grades: dict, guides: dict) -> dict:
    """Keep independent screen residuals and decisions, without duplicate traces or plot coordinates."""
    return {
        "endpoints": [
            {k: row[k] for k in ("device", "sensor", "axis", "source_sha256")}
            | {
                "models": {
                    label: {k: v for k, v in fit.items() if k != "prediction_si"}
                    for label, fit in row["models"].items()
                }
            }
            for row in endpoint["panels"]
        ],
        "hg1700": [
            {k: row[k] for k in ("study", "grade", "sensor", "axis", "sha256", "grade_sensitivity")}
            | {
                section: {label: fit["full"] for label, fit in row[section].items()}
                for section in ("source_reconstructions", "curves")
            }
            for row in grades["panels"]
        ],
        "xsens": {
            sensor: {
                axis: {k: obs[k] for k in ("points", "rms_decades", "peak_decades", "worst_s")}
                for axis, obs in row["against_observations"].items()
            }
            for sensor, row in guides["panels"].items()
        },
    }
####
