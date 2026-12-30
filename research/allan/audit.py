"""Report resolved simulation terms separately from evidence for hardware behavior."""

import json
from pathlib import Path
from typing import cast
from examples.catalog.terms import terms

import numpy as np
from pydantic import BaseModel, JsonValue
from research.allan.capture import figure_paths
from research.tables import csv_export, location, serialize
from imu_error_model import AxisConfig
from imu_catalog import Catalog, catalog
from imu_catalog.qualification import profile_scope

HERE = Path(__file__).parent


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


def audit(index: Catalog = catalog) -> list[Coverage]:
    sheets = {
        name: "Rev. " + str(f["revision"])
        for f in figure_paths.points()
        for name in cast(list[str], f["devices"])
    }
    rows = []
    for offering in index.configured_offerings():
        name, profile = offering.device, offering.profile
        device = index[name]
        seed = 117 if offering.requires_seed else None
        p = device.resolve(profile, seed=seed)
        scope = profile_scope(name, profile, seed=seed, index=index)
        spec = device.estimates.get(profile, device.estimates["nominal"]).published or device.published
        for sensor, axis in (("gyro", p.config.gyroscope), ("accel", p.config.accelerometer)):
            reference = getattr(scope, sensor).stability
            stability = list(reference.xyz) if reference else None
            missing = bool(
                stability
                and any(stability)
                and not (
                    np.any(axis.bias_std) or np.any(axis.bias_random_walk_density) or np.any(axis.flicker_bias_std)
                )
            )
            explanation = offering.description
            if missing:
                explanation += " " + (
                    "Isolates spectral density."
                    if profile == "band_density" or name == "xsens_mti_630" or scope.noise_input == "study_noise"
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
                    stability_unit="µg" if sensor == "accel" else "°/h",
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
                    else reference.source
                    if reference and not spec
                    else sheets.get(name),
                    profile_revision=p.metadata.revision,
                    seed=seed,
                )
            )
        ####
    ####
    return rows
####


def fields(row: Coverage) -> dict[str, JsonValue]:
    """Map audit columns to native values, including the complete SI inputs and source arrays."""
    record = row.model_dump(mode="json", exclude={"terms", "inputs", "sources"}) | row.terms
    record["source_inputs"] = json.loads(row.source_inputs) if row.source_inputs else None
    record["inputs_si"] = row.inputs.model_dump(mode="json")
    record["sources"] = row.sources
    return record
####


def write(index: Catalog = catalog, output: Path | None = None) -> None:
    """Store the per-device snapshot, or a separate spreadsheet when explicitly requested."""
    rows = audit(index)
    path = output or location("coverage")
    path.parent.mkdir(parents=True,exist_ok=True)
    records = [fields(row) for row in rows]
    if path.suffix == ".jsonl":
        path.write_bytes(serialize("coverage", records))
    else:
        path.write_bytes(csv_export("coverage", records))
    ####
    gaps = [r for r in rows if r.missing_dynamics]
    print(len(rows), len(gaps), len({r.device for r in gaps}), len({r.device for r in gaps if r.profile == "nominal"}))
    print(
        sorted({r.device for r in gaps if r.profile != "nominal"} - {r.device for r in gaps if r.profile == "nominal"})
    )
####


if __name__ == "__main__":
    import argparse
    from imu_catalog.plugins import validate_catalog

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
        if not args.output or args.output.resolve() == location("coverage").resolve():
            parser.error("Specify a separate --output file for an extended catalog")
        ####
    ####
    write(selected, args.output)
####
