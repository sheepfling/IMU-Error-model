"""Reproduce the four-device 2–24 hour sensitivity study offline."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import degrees, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from zlib import crc32

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, simulate_window
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import RunScenario
from research.allan.ledger import csv_text
from research.bundle import _put, json_bytes
from research.contracts import ModelQualification
from research.ingestion import review
from research.run_export import CsvRow, projection_row
from research.run_review import Replay, inspect_profile

__all__ = ["HOURS", "LongRun", "OUTPUT", "TARGETS", "build", "documents", "report", "study"]

HOURS = (2, 4, 8, 12, 24)
TARGETS = {
    "hg9900": (
        "Honeywell HG9900",
        "Compare the assumed one-hour correlation with 100 s and a persistent offset. Neither correlation is measured. The ordering suffix is unresolved.",
    ),
    "hg1700ag58": (
        "Honeywell HG1700AG58",
        "Compare the assumed startup and drift split with persistent bias and a family acceleration walk. The two-hour Hou and eight-hour Yi studies do not identify AG58. Their recording durations cannot validate a run.",
    ),
    "sbg_pulse_40_v2": (
        "SBG Pulse-40 V2",
        "The configured profile isolates white noise. The figure stress case changes the white input and slow terms. Gyro and acceleration figures end before two hours. The rejected paired fit remains withheld.",
    ),
    "cat_5967347": (
        "Caterpillar 596-7347",
        "Both cases use GS520 engineering assumptions. The stress case removes mean reversion. Neither case measures Caterpillar noise or bounds its performance.",
    ),
}
OUTPUT = Path("artifacts/catalog-review/long-runs.zip")


def documents(record: ModelQualification) -> dict[str, ProfileDocument]:
    """Map each role to a runnable document, keeping opt-in scenarios inactive."""
    p = catalog[record.identity.device].resolve(record.model.profile, seed=record.model.draw_seed)
    if p.config != record.model.config or p.sample_period_s != record.model.sample_period_s:
        raise ValueError("Stale configured profile")
    ####
    if (p.config.output_scale_accelerometer, p.config.output_scale_gyroscope) != (1.0, 1.0):
        raise ValueError("Review output scaling before exporting this profile")
    ####
    result = {
        "configured": ProfileDocument(
            model_name=p.model_name,
            metadata=p.metadata,
            sample_period_s=p.sample_period_s,
            accelerometer=p.config.accelerometer,
            gyroscope=p.config.gyroscope,
        )
    }
    for role, case in record.comparison.opt_in.items():
        if isinstance(case, RunScenario):
            if case.document.metadata.active:
                raise ValueError("A sensitivity scenario must be inactive")
            ####
            result[role] = case.document
        ####
    ####
    return result
####


@dataclass(frozen=True, slots=True, kw_only=True)
class LongRun:
    """An accumulated-error result and the contributions to its integral variance in SI units."""

    replay: Replay
    label: str
    six_axis_growth: bool
    integral_variances: Mapping[str, float]

    def csv_row(self) -> CsvRow:
        """Map window and ensemble fields to export columns, omitting shares for zero total variance."""
        result = self.replay
        key = result.projection.key
        total = sum(self.integral_variances.values())
        return dict(
            projection_row(result.projection), label=self.label, six_axis_growth=self.six_axis_growth,
            integral_sigma_without_startup=sqrt(sum(v for k, v in self.integral_variances.items() if k != "startup")),
            simulation_seed=result.simulation_seed, runs=result.runs, allan_windows=result.blocks_per_run,
            allan_record_s=result.simulated_record_s, simulated_allan_rms=result.allan_ensemble_rms,
            simulated_integral_rms=result.integral_ensemble_rms,
            **{
                f"{k}_integral_variance_share": self.integral_variances.get(k, 0.0) / total if total else None
                for k in ("white", "startup", "drift", "flicker", "walk")
            },
            profile_file=f"{key.device}/{key.role}.json",
        )
    ####
####


def study(record: ModelQualification, cases: Mapping[str, ProfileDocument]) -> list[LongRun]:
    """Compare native-grid moments with independently seeded ensembles at each horizon."""
    results: list[LongRun] = []
    study = inspect_profile(record, windows=tuple(h * 3600 for h in HOURS))
    draws = {}
    comparisons = record.comparison.growth_roles()
    for row in study.projections:
        name, role, sensor = row.key.device, row.key.role, row.key.sensor
        document = cases[role]
        dt = document.sample_period_s
        count = row.native_samples
        key = (role, sensor, count)
        seed = crc32(f"long-runs-v1/{name}/{role}/{sensor}/{count}".encode())
        if key not in draws:
            channel = document.gyroscope if sensor == "gyro" else document.accelerometer
            draws[key] = simulate_window(channel, dt, count, np.random.default_rng(seed))
        ####
        result = draws[key]
        axis = "XYZ".index(row.axis)
        np.testing.assert_allclose(
            [row.allan_deviation, row.integral_sigma],
            [result.allan_deviation[axis], result.integral_sigma[axis]],
            rtol=1e-12,
            atol=0,
        )
        alternative = record.comparison.opt_in.get(role) if role != "configured" else None
        results.append(LongRun(
            replay=Replay(
                projection=row, simulation_seed=seed, runs=RUNS, blocks_per_run=WINDOWS,
                simulated_record_s=result.record_s, allan_ensemble_rms=result.rms[0][axis],
                integral_ensemble_rms=result.rms[1][axis],
            ),
            label=alternative.label if isinstance(alternative, RunScenario) else "Configured",
            six_axis_growth=role in comparisons,
            integral_variances={k: float(v[1, axis]) for k, v in result.variance.items()},
        ))
    ####
    return results
####


def report(rows: Sequence[LongRun], cases: dict[str, dict[str, ProfileDocument]]) -> str:
    """Summarize like-for-like single-axis accumulated standard deviations."""
    lines = [
        "# IMU model projections over 2–24 hours",
        "",
        "Every duration here is an extrapolation of physical performance. No independent elapsed-run validation is available for these four offerings.",
        "",
        "The 2 h crossover is hypothetical. An independent walk matches the parent comparison’s Allan variance at 2 h only on the listed axes. HG1700 uses Hou for the parent acceleration walk and tests Yi separately.",
        "",
        "Compare **Configured** with **Growth test** to reproduce the two cases in the model guide. Other rows isolate different assumptions. These cases have no assigned probabilities.",
        "",
        "Rows marked **known offset** remove only independent startup uncertainty. They retain any frozen initial drift. Identical results are shown once. Real calibration has its own uncertainty.",
        "",
        "Each entry is one standard deviation of the integrated additive error at reference temperature before clipping and rounding. Identical axes appear once. Otherwise values follow X / Y / Z order. The angles are unwrapped integrals of individual gyro errors. These calculations exclude navigation dynamics and cannot bound hardware performance.",
        "",
    ]
    for name, (title, note) in TARGETS.items():
        lines.extend([f"## {title}", "", note, ""])
        for sensor, label in (("gyro", "Integrated angular error (°)"), ("accel", "Integrated velocity error (m/s)")):
            lines.extend(
                [
                    f"### {label}",
                    "",
                    "| Case | " + " | ".join(f"{h} h" for h in HOURS) + " |",
                    "| --- |" + " ---: |" * len(HOURS),
                ]
            )
            for role in cases[name]:
                matching = [r for r in rows if r.replay.projection.key.device == name
                            and r.replay.projection.key.sensor == sensor and r.replay.projection.key.role == role]
                key = "Configured" if role == "configured" else matching[0].label
                if matching[0].six_axis_growth:
                    key = "Growth test · " + key
                ####
                cells = []
                residual = []
                for h in HOURS:
                    projections = [r.replay.projection for r in matching if r.replay.projection.key.requested_s == 3600 * h]
                    xyz = [p.integral_sigma for p in projections]
                    if len(xyz) != 3:
                        raise ValueError(f"Incomplete {name} {role} {sensor} {h} h")
                    ####
                    reduced = [p.known_startup_sigma for p in projections]
                    for series, target in ((xyz, cells), (reduced, residual)):
                        values = series[:1] if len(set(series)) == 1 else series
                        target.append(" / ".join(f"{degrees(v) if sensor == 'gyro' else v:.4g}" for v in values))
                    ####
                ####
                lines.append(f"| [{key}]({name}/{role}.json) | " + " | ".join(cells) + " |")
                if residual != cells:
                    lines.append(f"| {key} · known offset | " + " | ".join(residual) + " |")
                ####
            ####
            lines.append("")
        ####
        lines.extend([f"[Evidence and scenario conditions]({name}/evidence.json)", ""])
    ####
    lines.extend(
        [
            "## Numerical checks",
            "",
            f"Each row of [windows.csv](windows.csv) compares analytical moments with {RUNS} seeded paths using exact aggregation of the native discrete transitions. The integral uses the first window. Allan RMS uses {WINDOWS} consecutive windows per path. Runs at different horizons are separate ensembles.",
            "",
            "CSV angle and angular rate are in radians and rad/s. Velocity and acceleration use m/s and m/s². Variance shares sum to one for nonzero totals. Startup offsets cancel in Allan differences. Empty figure fields indicate missing comparisons. The checks verify the additive calculation only.",
            "",
            "The tables use integral_sigma and known_startup_sigma. The separate CSV diagnostic integral_sigma_without_startup removes the entire constant offset variance, including any initial drift stored there. For persistence cases it can leave only white noise.",
            "",
            "Load a linked case with imu_error_model.load_profile_document(path). Keep the associated evidence file with the configuration. Selection is explicit and never updates the catalog.",
        ]
    )
    return "\n".join(lines) + "\n"
####


def build(destination: Path = OUTPUT) -> Path:
    """Publish the report, full-precision rows and accepted source records together."""
    reviewed = review()
    cases = {}
    rows = []
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as folder:
        pending = Path(folder) / destination.name
        with ZipFile(pending, "w") as archive:
            for name in TARGETS:
                record = reviewed.profiles[name, "nominal"]
                cases[name] = documents(record)
                rows.extend(study(record, cases[name]))
                _put(archive, f"{name}/evidence.json", json_bytes(record.model_dump(mode="json")))
                for role in cases[name]:
                    _put(archive, f"{name}/{role}.json", cases[name][role].model_dump_json(indent=2).encode())
                ####
            ####
            _put(archive, "windows.csv", csv_text([row.csv_row() for row in rows]).encode())
            _put(archive, "README.md", report(rows, cases).encode())
        ####
        pending.replace(destination)
    ####
    return destination
####


if __name__ == "__main__":
    print(build())
####
