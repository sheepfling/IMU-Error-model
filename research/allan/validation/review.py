"""Reconcile hardware baselines and separately test inactive stationary fits."""

import csv
from io import StringIO
from research.records import destination
from research.tables import read_table
import json
from collections import Counter

import numpy as np
from examples.studies.thermal_study import TARGETS
from imu_error_model import catalog
from research.allan.audit import HERE, audit
from research.allan.models.fit import Fit, UNITS, fit, rms

EVIDENCE = HERE.parent / "evidence"


def diagnostics(name: str, channel: str, trial: Fit) -> dict:
    """Replicate the original screen before testing temporal generalization."""
    config = catalog[name].resolve().config
    axis = config.gyroscope if channel == "gyro" else config.accelerometer
    f = trial.figure
    _, repeat = fit(axis, f)
    if repeat.accepted != trial.accepted or any(
        not np.allclose(repeat.analytical[a], trial.analytical[a], rtol=1e-10, atol=0) for a in "XYZ"
    ):
        raise ValueError(f"Stale figure fit for {name} {channel}")
    tau = np.asarray(f.tau_s)
    split = 3 * len(tau) // 4
    _, forward = fit(axis, f, prefix=split)
    observed = np.array([f.values.get(a, f.values.get("unspecified")) for a in "XYZ"])
    white = np.asarray(trial.white_si)[:, None] / np.sqrt(tau) / UNITS[f.unit]
    odd = np.arange(len(tau)) % 2 == 1
    axis_errors = [rms(np.asarray(trial.analytical[a])[odd] / observed[i, odd]) for i, a in enumerate("XYZ")]
    result = {
        "figure_sha256": f.sha256,
        "shared_variants": "|".join(f.devices),
        "axes": "/".join(f.values),
        "min_s": tau[0],
        "max_s": tau[-1],
        "process": trial.process,
        "correlation_s_fit": trial.correlation_s,
        "screen": "pass" if trial.accepted else "boundary" if trial.boundary else "residual",
        "baseline_rms": trial.baseline_error,
        "fit_rms": trial.validation_error,
        "worst_axis_rms": max(axis_errors),
        "simulation_vs_fit_rms": trial.simulation_vs_prediction,
        "tail_from_s": tau[split],
        "prefix_process": forward.process,
        "prefix_boundary": forward.boundary,
        "tail_rms": forward.validation_error,
        "baseline_tail_rms": forward.baseline_error,
        "white_above_trace": int((white > observed).sum())
        if "unspecified" not in f.values
        else int((white[0] > observed[0]).sum()),
        "readings": len(f.values) * len(tau),
    }
    if trial.boundary:
        _, wide = fit(axis, f, span=10)
        result.update(wide_time_s=wide.correlation_s, wide_boundary=wide.boundary, wide_rms=wide.validation_error)
    return result


def matrix() -> list[dict]:
    studies = json.loads((HERE / "reviewed/fits.json").read_text(encoding="utf-8"))
    register = json.loads((EVIDENCE / "data/register.json").read_text(encoding="utf-8"))
    records = {device: register["devices"][label] for label, device in register["matches"].items() if device}
    checks = Counter(
        (r["device"], str(r["channel"]).lower()) for r in read_table("calibration") if r["profile"] == "nominal"
    )
    sweeps: dict[tuple[str, str], set[str]] = {}
    for file, effect in [("bias_traces", "bias"), ("traces", "gain")]:
        for trace in json.loads((EVIDENCE / "data" / (file + ".json")).read_text(encoding="utf-8")):
            if trace["x_unit"] != "°C":
                continue
            target = trace["device"]
            for name in TARGETS.get(target, (target,)):
                key = name, "gyro" if trace["channel"] == "Gyroscope" else "accel"
                sweeps.setdefault(key, set()).add(f"{effect} {trace['edition']} Fig. {trace['figure']}")
    rows = []
    for r in audit():
        if r.kind != "hardware" or r.profile != "nominal":
            continue
        device = catalog[r.device]
        study = studies.get(r.device)
        facts = [
            x
            for x in records.get(r.device, [])
            if x["value"] is not None and x["parameter"].startswith(r.channel + "_")
        ]

        def citations(*fragments: str) -> str:
            return "|".join(
                sorted(
                    {
                        x["parameter"] + "@" + x["source_id"]
                        for x in facts
                        if any(k in x["parameter"] for k in fragments) and x["source_id"]
                    }
                )
            )

        encoding = {}
        fields = {x["parameter"]: x for x in facts}
        for bits in (16, 32):
            lsb = fields.get(f"{r.channel}_LSB_{bits}bit")
            sensitivity = fields.get(f"{r.channel}_sensitivity_{bits}bit")
            if lsb and sensitivity and r.channel == "gyro":
                if (
                    lsb["unit"] != "deg/s/LSB"
                    or sensitivity["unit"] != "LSB/(deg/s)"
                    or not np.isclose(lsb["value"] * sensitivity["value"], 1)
                ):
                    raise ValueError(f"Inconsistent register scaling for {r.device}")
                encoding[f"gyro_{bits}bit_rad_s_per_lsb"] = np.deg2rad(lsb["value"])
        rows.append(
            {
                "device": r.device,
                "channel": r.channel,
                "family": device.identity.family,
                "range_basis": device.estimates["nominal"].range_evidence.value,
                "stability_xyz": r.stability,
                "unit": r.stability_unit,
                "missing_dynamics": r.missing_dynamics,
                **r.terms,
                "calibration_checks": checks[r.device, r.channel],
                "temperature_figures": "|".join(sorted(sweeps.get((r.device, r.channel), set()))),
                **encoding,
                "repeatability_records": citations("bias_repeatability"),
                "digital_records": citations("resolution", "LSB", "sensitivity_16bit", "sensitivity_32bit"),
                "fit_status": "experimental" if study and study["document"] else "withheld" if study else "unassessed",
                **(diagnostics(r.device, r.channel, Fit.model_validate(study["fits"][r.channel])) if study else {}),
            }
        )
    return rows


def spreadsheet() -> str:
    """Generate the hardware comparison without requiring a checked-in CSV."""
    rows=matrix()
    stream=StringIO()
    writer=csv.DictWriter(stream,fieldnames=list(dict.fromkeys(k for row in rows for k in row)),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


if __name__ == "__main__":
    destination("allan.review").write_text(spreadsheet(), encoding="utf-8", newline="")
