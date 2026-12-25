"""Report resolved simulation terms separately from evidence for hardware behavior."""

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel
from imu_error_model import AxisConfig, Catalog, catalog

HERE = Path(__file__).parent
# Honeywell N61-2474-000-001 p. 1 prints one-sigma values for each grade.
HG5700 = {"hg5700aa01": (0.04, 50.0), "hg5700ba01": (0.02, 50.0), "hg5700ca01": (0.01, 35.0)}


class Coverage(BaseModel):
    device: str
    profile: str
    channel: str
    kind: str
    stability: list[float] | None
    stability_unit: str
    missing_dynamics: bool
    basis: str
    terms: dict[str, str]
    source_inputs: str
    inputs: AxisConfig
    sources: list[str]
    source_revision: str | None
    profile_revision: str
    seed: int | None
####




def cross(matrix):
    if matrix is None:
        return False
    ####
    a = np.array(matrix)
    return bool(np.any(a - np.diag(a.diagonal())))
####




def terms(axis: AxisConfig, sensor: str, params: dict[str, Any], noise: str) -> dict[str, str]:
    def status(value, key=None):
        if value is None:
            return "disabled · unset"
        ####
        if not np.any(value):
            return "disabled · zero"
        ####
        param = params.get(sensor + "_" + str(key), params.get(key))
        return param.evidence.value if param else "assumed"
    ####


    drift = axis.bias_correlation_time is not None
    return {
        "white": noise if np.any(axis.noise_covariance) or axis.white_noise_density else "disabled · zero",
        "fixed_bias": "no independent field",
        "turn_on": status(axis.turn_on_bias_std, "start"),
        "gauss_markov": status(axis.bias_std, "bias") if drift else "disabled · no time constant",
        "correlation_s": status(axis.bias_correlation_time, "correlation"),
        "rate_random_walk": status(
            axis.bias_random_walk_density if drift or np.any(axis.bias_random_walk_density) else axis.bias_std,
            "bias_random_walk_density",
        ),
        "flicker": status(axis.flicker_bias_std),
        "scale": status(axis.scale_factor, "scale"),
        "scale_drift": "no independent field",
        "nonlinearity": status(axis.nonlinear_factor, "nonlinearity"),
        "misalignment": status(axis.misalignment_covariance or axis.misalignment_std),
        "thermal_bias": status(axis.thermal_bias_coefficient),
        "thermal_bias_quadratic": status(axis.thermal_bias_quadratic_coefficient),
        "thermal_scale": status(axis.thermal_scale_factor_coefficient),
        "thermal_noise": status(axis.thermal_noise_coefficient),
        "cross_axis": "assumed"
        if cross(axis.noise_covariance) or cross(axis.misalignment_covariance)
        else "disabled · no off-diagonals",
        "saturation": status(axis.measurement_range, "range") if axis.apply_clipping else "disabled · switch",
        "quantization": status(axis.quantization_step),
    }
####




def audit(index: Catalog = catalog) -> list[Coverage]:
    sheets = {
        name: "Rev. " + f["revision"] for f in json.loads((HERE / "points.json").read_text()) for name in f["devices"]
    }
    rows = []
    for offering in index.offerings():
        name, profile = offering.device, offering.profile
        device = index[name]
        seed = 117 if offering.requires_seed else None
        p = device.resolve(profile, seed=seed)
        spec = device.estimates.get(profile, device.estimates["nominal"]).published or device.published
        for i, (sensor, axis) in enumerate([("gyro", p.config.gyroscope), ("accel", p.config.accelerometer)]):
            stability = None
            if spec:
                stability = list(spec.accel_stability_ug if i else spec.gyro_stability_deg_h)
            elif name in HG5700:
                stability = [HG5700[name][i]] * 3
            ####
            missing = bool(stability and any(stability) and not (np.any(axis.bias_std) or np.any(axis.bias_random_walk_density) or axis.flicker_bias_std))
            explanation = offering.description
            if missing:
                explanation += " " + (
                    "Isolates spectral density."
                    if profile == "band_density"
                    else "Isolates the white contribution from walk coefficients."
                )
                explanation += " The stability statistic alone cannot determine a process or its time scales."
            elif name.startswith("hg1700"):
                explanation += " Honeywell combines stability and repeatability."
            ####
            urls = [str(s.url) for s in p.metadata.sources]
            if spec and spec.source:
                urls.insert(0, str(spec.source.url))
            ####
            rows.append(
                Coverage(
                    device=name,
                    profile=profile,
                    channel=sensor,
                    kind=device.identity.kind.value,
                    stability=stability,
                    stability_unit="µg" if i else "°/h",
                    missing_dynamics=missing,
                    basis=explanation,
                    source_inputs=spec.model_dump_json(exclude={"package", "source"}, exclude_none=True)
                    if spec
                    else json.dumps({"stability": stability})
                    if stability
                    else "",
                    inputs=axis,
                    terms=terms(axis, sensor, device.describe(profile), offering.noise_evidence.value),
                    sources=list(dict.fromkeys(urls)),
                    source_revision=spec.source.revision
                    if spec and spec.source
                    else "N61-2474-000-001 p.1"
                    if name in HG5700
                    else sheets.get(name),
                    profile_revision=p.metadata.revision,
                    seed=seed,
                )
            )
        ####
    ####
    return rows
####




def write(index: Catalog = catalog, output: Path = HERE / "coverage.csv") -> None:
    rows = audit(index)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = None
        for r in rows:
            data = r.model_dump(exclude={"terms", "inputs", "sources"}) | r.terms
            data["inputs_si"] = r.inputs.model_dump_json()
            data["sources"] = " | ".join(r.sources)
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(data), lineterminator="\n")
                writer.writeheader()
            ####
            writer.writerow(data)
        ####
    ####
    gaps = [r for r in rows if r.missing_dynamics]
    print(len(rows), len(gaps), len({r.device for r in gaps}), len({r.device for r in gaps if r.profile == "nominal"}))
    print(
        sorted({r.device for r in gaps if r.profile != "nominal"} - {r.device for r in gaps if r.profile == "nominal"})
    )
####




if __name__ == "__main__":
    import argparse
    from imu_error_model.plugins import validate_catalog

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include", action="append", type=Path, default=[])
    parser.add_argument("--plugin", action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    selected = catalog
    for package in args.include:
        selected = selected.with_package(package)
    ####
    selected = selected.with_plugins(*args.plugin)
    validate_catalog(selected)
    if args.include or args.plugin:
        if not args.output or args.output.resolve() == (HERE / "coverage.csv").resolve():
            parser.error("Specify a separate --output file for an extended catalog")
        ####
    ####
    write(selected, args.output or HERE / "coverage.csv")
####
