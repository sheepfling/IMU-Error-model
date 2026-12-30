"""Compare each Honeywell grade with its own hypotheses at equal native-grid durations."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from math import degrees
from pathlib import Path
from zlib import crc32

import numpy as np

from examples.qualification.horizon import simulate_window
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import RunScenario, profile_scope
from research.allan.capture import simulation_sources
from research.allan.ledger import csv_text
from research.allan.models.run_scenarios import grade_config
from research.allan.models.scenario_channels import remove_reversion
from research.contracts import ModelQualification
from research.records import diagnostic_bytes
from research.run_export import CsvRow
from research.run_review import Replay, WindowKey

__all__ = ["Alternative", "AxisCheck", "Grade", "challenge", "guide", "report"]


@dataclass(frozen=True, slots=True, kw_only=True)
class Alternative:
    """One distinct sensitivity hypothesis. The optional external reference covers timing alone."""

    description: str
    gyro: AxisConfig
    accel: AxisConfig
    source: simulation_sources.Document | None = None
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _OtherResult:
    """Native-grid and ensemble predictions for an optional competing hypothesis."""

    seed: int
    allan_deviation: float
    integral_sigma: float
    allan_ensemble_rms: float
    integral_ensemble_rms: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class AxisCheck:
    """Pair a baseline replay with its corresponding scenario and any diagnostic alternative."""

    selected: Replay
    extended: Replay | None
    drive: float | None
    other: _OtherResult | None

    def __post_init__(self) -> None:
        """Require identical sampling windows and hardware before computing ratios."""
        if self.extended is None:
            return
        ####
        base = self.selected.projection
        trial = self.extended.projection
        if (base.key != trial.key._replace(role="configured") or base.axis != trial.axis
                or base.native_samples != trial.native_samples or base.elapsed_s != trial.elapsed_s
                or trial.point or base.point):
            raise ValueError("Recheck native grid or newly matched Honeywell evidence")
        ####
    ####

    @property
    def allan_ratio(self) -> float | None:
        """Return scenario over baseline rate deviation when available."""
        return (self.extended.projection.allan_deviation / self.selected.projection.allan_deviation
                if self.extended else None)
    ####

    @property
    def integral_ratio(self) -> float | None:
        """Return scenario over baseline accumulated spread when available."""
        return (self.extended.projection.integral_sigma / self.selected.projection.integral_sigma
                if self.extended else None)
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Grade:
    """One exact input profile and its matched, explicitly inactive alternatives."""

    record: ModelQualification
    role: str | None
    case: RunScenario | None
    document: str | None
    document_sha256: str | None
    other: Alternative | None
    axes: tuple[AxisCheck, ...]

    @property
    def family(self) -> str:
        """Return the family of the exact input profile."""
        return self.record.identity.family
    ####

    @property
    def comparison(self) -> str:
        """Give the reviewed case name or identify an isolated white-noise control."""
        return self.case.label if self.case else "Noise isolation only"
    ####
####


def challenge(record: ModelQualification) -> Alternative | None:
    """Return an independent alternative where another allocation or time constant is documented.

    The two family transfers lack a matched grade. The HG9900 timing study only changes persistence.
    """
    who = record.identity
    if who.profile != "nominal":
        return None
    ####
    cfg, dt = record.model.config, record.model.sample_period_s
    if who.device == "hg9900":
        profile = catalog[who.device].resolve(who.profile)
        if cfg != profile.config or dt != profile.sample_period_s:
            raise ValueError("HG9900 comparison does not use the selected native profile")
        ####
        axes = simulation_sources.hg9900_timing(who.device, profile, study=simulation_sources.NAVLAB)
        gyro, accel = axes["gyroscope"], axes["accelerometer"]
        return Alternative(
            description=f"Processing assumption · gyro {gyro.bias_correlation_time:g} s "
                        f"and accel {accel.bias_correlation_time:g} s · unchanged amplitudes",
            gyro=gyro, accel=accel, source=simulation_sources.DOCUMENTS[simulation_sources.NAVLAB],
        )
    ####
    if who.family == "hg1700":
        return Alternative(
            description="Replace 300 s gyro and 250 s accel reversion at equal step variance",
            gyro=remove_reversion(cfg.gyroscope, dt, 300.), accel=remove_reversion(cfg.accelerometer, dt, 250.),
        )
    ####
    parent = record.comparison.opt_in.get("run_scenario")
    if who.family == "hg4930" and isinstance(parent, RunScenario) and parent.kind == "family":
        scope = profile_scope(who.device, who.profile)
        if scope.gyro.terms != ("white",) or scope.accel.terms != ("white",):
            raise ValueError("Grade comparison needs an isolated white baseline")
        ####
        alternate = grade_config(cfg, scope, allan_coefficient=False)
        return Alternative(
            description="Grade RMS in a stationary 1–10,000 s bias bank instead of the study walk",
            gyro=alternate.gyroscope,
            accel=alternate.accelerometer,
        )
    ####
    return None
####


def _results(row: Replay | None, prefix: str) -> CsvRow:
    """Map role-prefixed CSV fields to SI results and ensemble checks, leaving unavailable roles blank."""
    value = row.projection if row else None
    return {
        f"{prefix}_terms": (" | ".join(value.terms) or "none") if value else None,
        f"{prefix}_allan_deviation": value.allan_deviation if value else None,
        f"{prefix}_integral_sigma": value.integral_sigma if value else None,
        f"{prefix}_known_startup_sigma": value.known_startup_sigma if value else None,
        f"{prefix}_startup_variance_fraction": value.startup_variance_fraction if value else None,
        f"{prefix}_simulation_seed": row.simulation_seed if row else None,
        f"{prefix}_allan_ensemble_rms": row.allan_ensemble_rms if row else None,
        f"{prefix}_integral_ensemble_rms": row.integral_ensemble_rms if row else None,
    }
####


def _header(grade: Grade) -> CsvRow:
    """Emit shared identity and role fields, without claiming a physical time limit."""
    who = grade.record.identity
    return dict(family=grade.family, device=who.device, profile=who.profile, role=grade.role,
                comparison=grade.comparison, physical_run_limit_s=None)
####


def _profile_row(grade: Grade) -> CsvRow:
    """Map a grade to provenance columns and endpoint ratios, using a separate diagnostic source."""
    record = grade.record
    source = record.evidence.source_inputs
    extra = grade.other.source if grade.other else None
    row = _header(grade)
    row.update(
        sample_period_s=record.model.sample_period_s, base_sha256=record.model.config_sha256,
        document=grade.document, document_sha256=grade.document_sha256,
        input_source=source.url if source else None, input_sha256=source.sha256 if source else None,
        extension_basis=grade.case.source if grade.case else None,
        interpretation=grade.case.warning if grade.case else record.comparison.restriction,
        other_assumption=grade.other.description if grade.other else "",
    )
    for axis in grade.axes:
        p = axis.selected.projection
        if p.axis == "X" and p.key.requested_s in (7200, 86400):
            prefix = f"{p.key.sensor}_x_{p.key.requested_s // 3600}h"
            row[f"{prefix}_allan_ratio"] = axis.allan_ratio
            row[f"{prefix}_integral_ratio"] = axis.integral_ratio
        ####
    ####
    row.update(other_source=extra.url + "#page=3" if extra else None, other_sha256=extra.sha256 if extra else None,
               other_gyro_time_s=grade.other.gyro.bias_correlation_time if grade.other else None,
               other_accel_time_s=grade.other.accel.bias_correlation_time if grade.other else None)
    return row
####


def _axis_row(grade: Grade, axis: AxisCheck) -> CsvRow:
    """Convert one matched axis to CSV fields with original SI units and simulation seeds."""
    p, other = axis.selected.projection, axis.other
    return dict(
        _header(grade), sensor=p.key.sensor, axis=p.axis, requested_s=p.key.requested_s, averaging_s=p.elapsed_s,
        elapsed_s=p.elapsed_s, native_samples=p.native_samples, deviation_unit=p.deviation_unit,
        integral_unit=p.integral_unit, independent_startup_sigma_si=p.independent_startup_sigma_si,
        independent_startup_basis=p.independent_startup_basis, drive_si_per_sqrt_s=axis.drive,
        runs=axis.selected.runs, blocks_per_run=axis.selected.blocks_per_run,
        **_results(axis.selected, "selected"), **_results(axis.extended, "extended"),
        allan_ratio=axis.allan_ratio, integral_ratio=axis.integral_ratio,
        other_assumption=grade.other.description if grade.other else "", other_seed=other.seed if other else None,
        other_allan_deviation=other.allan_deviation if other else None,
        other_integral_sigma=other.integral_sigma if other else None,
        other_allan_ensemble_rms=other.allan_ensemble_rms if other else None,
        other_integral_ensemble_rms=other.integral_ensemble_rms if other else None,
    )
####


def report(profiles: Mapping[tuple[str, str], ModelQualification], replay: Sequence[Replay],
           hours: tuple[int, ...], directory: Path) -> list[Grade]:
    """Write the comparisons and return one grade per Honeywell profile in catalog key order."""
    rows: dict[tuple[WindowKey, str], Replay] = {}
    for row in replay:
        group = row.projection.key, row.projection.axis
        if group in rows:
            raise ValueError(f"Duplicate replay row for {group}")
        ####
        rows[group] = row
    ####
    summaries: list[Grade] = []
    (directory / "extensions").mkdir(parents=True, exist_ok=True)
    for key, record in sorted(profiles.items()):
        if record.identity.manufacturer != "Honeywell":
            continue
        ####
        device, profile = key
        base, comparison = record.model, record.comparison
        roles = comparison.growth_roles()
        if len(roles) != (0 if profile == "random_walk" else 1):
            raise ValueError(f"Review the purpose of {device}/{profile} before assigning an extension")
        ####
        role = roles[0] if roles else None
        case = comparison.opt_in[role] if role else None
        file = digest = None
        if case:
            if (not isinstance(case, RunScenario) or case.changes_white_input or case.physical_run_limit_s is not None
                    or case.document.metadata.active or case.base_sha256 != base.config_sha256):
                raise ValueError("Only a matched passive sensitivity case is expected")
            ####
            file = f"extensions/{device}-{profile}.json"
            raw = diagnostic_bytes(case.document.model_dump(mode="json"))
            (directory / file).write_bytes(raw)
            digest = sha256(raw).hexdigest()
        ####
        alternate = challenge(record)
        axes: list[AxisCheck] = []
        for hour in hours:
            seconds = hour * 3600
            for sensor in ("gyro", "accel"):
                window_key = WindowKey(device, profile, "configured", sensor, seconds)
                drive = None
                if case:
                    cfg = case.config.gyroscope if sensor == "gyro" else case.config.accelerometer
                    existing = base.config.gyroscope if sensor == "gyro" else base.config.accelerometer
                    if (cfg.white_noise_density != existing.white_noise_density
                            or cfg.noise_covariance != existing.noise_covariance):
                        raise ValueError("An extended case changed the short-term input")
                    ####
                    drive = np.broadcast_to(cfg.bias_random_walk_density, 3)
                ####
                block = None
                if alternate:
                    seed = crc32(f"{device}/{profile}/{sensor}/{seconds}/alternative-v1".encode())
                    dt = base.sample_period_s
                    channel = alternate.gyro if sensor == "gyro" else alternate.accel
                    block = simulate_window(channel, dt, round(seconds / dt), np.random.default_rng(seed))
                ####
                for i, axis in enumerate("XYZ"):
                    other = None
                    if block is not None:
                        other = _OtherResult(
                            seed=seed, allan_deviation=block.allan_deviation[i], integral_sigma=block.integral_sigma[i],
                            allan_ensemble_rms=block.rms[0][i], integral_ensemble_rms=block.rms[1][i],
                        )
                    ####
                    axes.append(AxisCheck(
                        selected=rows[window_key, axis],
                        extended=rows[window_key._replace(role=role), axis] if role else None,
                        drive=float(drive[i]) if drive is not None else None, other=other,
                    ))
                ####
            ####
        ####
        summaries.append(Grade(record=record, role=role, case=case, document=file,
                               document_sha256=digest, other=alternate, axes=tuple(axes)))
    ####
    if summaries:
        files = {
            "honeywell.csv": csv_text([_profile_row(profile) for profile in summaries]),
            "honeywell_axes.csv": csv_text([_axis_row(profile, axis) for profile in summaries for axis in profile.axes]),
            "honeywell.md": guide(summaries),
        }
        for filename, text in files.items():
            (directory / filename).write_text(text, encoding="utf-8")
        ####
    ####
    return summaries
####


def guide(profiles: Sequence[Grade]) -> str:
    """Read the two endpoint projections by grade, keeping the X channel and elapsed time explicit."""
    explanations = {
        "hg1120": "Each grade uses its own bias scale. The full-temperature profile uses fixed inputs without a temperature cycle.",
        "hg1125": "Each grade uses its own bias scale. Neither the specification nor this calculation establishes the duration of the drift.",
        "hg1930": "The assumed Allan target is 0.664 times the printed bias coefficient. The standard profile retains distinct roll and pitch/yaw inputs. The FFI study lacks a grade and has conflicting gyro labels.",
        "hg1700": "The extension retains the initial offset and uses the acceleration walk from Hou’s 100 Hz study of an unidentified grade. Its hypothetical gyro walk contributes as much Allan variance at two hours as the parent gyro model. The Hou and Yi studies disagree.",
        "hg4930": "The family proxy borrows only the walk coefficients from Luong’s unidentified grade. The full-life and AS36/BS36/CS36 cases use their own stability inputs. The full-life profile has no aging process. The CPT7 comparison cannot identify a tested grade.",
        "hg5700": "The ring laser gyro model and the accelerometer model each use their own grade inputs. Continued growth depends on the assumed correlation time.",
        "hg9900": "The model uses this instrument’s own input scales. The assumed restoring time sets the size of the growth test.",
    }
    lines = [
        "# Honeywell extended models", "",
        "Each pair shows **selected → extended** standard deviation on X after elapsed time T.",
        "Angle is unwrapped. Velocity is the integral of acceleration error. Both assume",
        "no external correction and exclude clipping and rounding. These calculations",
        "test sensitivity to drift. They provide no measured accuracy or upper bound.", "",
        "The model links open inactive configuration documents. Use [source records](honeywell.csv)",
        "for the grade, condition, hashes and assumptions. See [all axes and durations](honeywell_axes.csv)",
        "for SI values, independent startup removal and seeded simulations. Keep elapsed T",
        "separate from the Allan averaging time in that table.", "",
        "For a finite band of bias processes, the random walk replaces only the",
        "slowest component (10,000 s). In a single Gauss–Markov model, it replaces",
        "the correlated bias. Both retain the initial spread and step variance.", "",
    ]
    labels = {"Slow bias without mean reversion": "Walk on slowest component", "Drift without mean reversion": "Walk in place of drift",
              "2 h crossover · gyro XYZ": "Hou acceleration and assumed gyro walk", "HG4930 family proxy": "Family proxy"}
    comparisons = []
    for family in sorted({p.family for p in profiles}):
        lines.extend([
            "## " + family.upper(), "", explanations[family], "",
            "| Device and profile | Model | Angle at 2 h (°) | Angle at 24 h (°) | Velocity at 2 h (m/s) | Velocity at 24 h (m/s) |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ])
        controls = []
        for profile in profiles:
            if profile.family != family:
                continue
            ####
            identity = profile.record.identity
            name, key, path = identity.device, identity.profile, profile.document
            rows = {(c.selected.projection.key.sensor, c.selected.projection.key.requested_s): c
                    for c in profile.axes if c.selected.projection.axis == "X"}
            if not path:
                controls.append(name.upper())
                continue
            ####
            cells = [f"[{name.upper()} · {key.replace('_', ' ')}]({path})",
                     labels.get(profile.comparison, profile.comparison)]
            for sensor in ("gyro", "accel"):
                for h in (2, 24):
                    r = rows[sensor, h * 3600]
                    if r.extended is None:
                        raise ValueError("Missing extension in grade report")
                    ####
                    if r.selected.projection.integral_unit != ("rad" if sensor == "gyro" else "m/s"):
                        raise ValueError("Unexpected integration units")
                    ####
                    selected, extended = r.selected.projection.integral_sigma, r.extended.projection.integral_sigma
                    if sensor == "gyro":
                        selected, extended = degrees(selected), degrees(extended)
                        if h == 24 and r.other is not None:
                            other = degrees(r.other.integral_sigma)
                            comparisons.append(f"| {name.upper()} | {selected:.4g} | {extended:.4g} | {other:.4g} |")
                        ####
                    ####
                    cells.append(f"{selected:.4g} → {extended:.4g}")
                ####
            ####
            lines.append("| " + " | ".join(cells) + " |")
        ####
        lines.append("")
        if controls:
            lines.extend(["The separate `random_walk` controls for " + ", ".join(controls)
                          + " isolate white noise and have no extension.", ""])
        ####
    ####
    if comparisons:
        lines.extend([
            "## How much does the assumed process matter?", "",
            "These are three separate predictions of X angle spread after 24 h, in degrees.",
            "For HG1700 the last column removes mean reversion from the grade model.",
            "For HG4930 it uses the grade’s stationary bias scale in place of the borrowed walk.",
            "For HG9900 it uses the processing times from [Kjørsvik et al., Table 1]"
            f"({simulation_sources.DOCUMENTS[simulation_sources.NAVLAB].url}#page=3) at unchanged noise and bias scales.",
            "The last column is a diagnostic. The available studies cannot select the right",
            "long-term dynamics for a particular grade.", "",
            "| Nominal device | Selected | Extended | Other assumption |", "| --- | ---: | ---: | ---: |",
            *comparisons, "",
        ])
    ####
    lines.append("[Return to the characterization report](README.md)")
    return "\n".join(lines) + "\n"
####
