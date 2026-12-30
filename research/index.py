"""Find the editable inputs for one offering without copying the evidence into per-device files."""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from examples.studies.calibration import CalibrationInputs
from examples.studies.thermal_study import TARGETS
from imu_catalog import catalog
from imu_catalog.qualification import ProfileReview, load_ledger
from imu_catalog.qualification.ledger import Coverage
from .captures import DATA, book
from .intake import registers
from .records import ROOT, Record, decode, manifest

PACKAGE = ROOT.parent / "packages/imu-catalog/src/imu_catalog"
PROFILES = PACKAGE / "data/example_profiles"
QUALIFICATION = PACKAGE / "qualification"
Sensor = Literal["gyro", "accel"]


class Location(Record):
    """One file and optional JSON Pointer. Shared identities name records to recheck after a correction."""

    role: str
    path: str
    pointer: str = ""
    shared_with: tuple[str, ...] = ()
####


class Entry(Record):
    """A view of a reviewed offering, separate from raw evidence and alternative models."""

    device: str
    profile: str
    draw_seed: int | None
    decision: str
    reason: str
    input_kind: str
    input_device: str | None
    coverage: dict[Sensor, Coverage]
    locations: tuple[Location, ...]
    consumers: tuple[str, ...]
####


class _Panel(BaseModel):
    """Read only the routing metadata. Numerical validation stays with each dataset's reader."""

    devices: tuple[str, ...]
    sensor: Sensor | None = None
    profiles: tuple[str, ...] = ()
    sha256: str | None = None
####


class _Sweep(BaseModel):
    device: str
    channel: Literal["Gyroscope", "Accelerometer"]
####


@lru_cache
def _panels(path: Path, member: str = "") -> tuple[_Panel, ...]:
    """Return the source order, preserving panel indices for JSON Pointers."""
    if path.parent == DATA:
        return tuple(_Panel.model_validate(record, from_attributes=True) for record in book(path).records)
    ####
    raw = decode(path.read_bytes())
    if member:
        if not isinstance(raw, dict):
            raise ValueError(f"Expected a named collection in {path}")
        ####
        raw = raw[member]
    ####
    return TypeAdapter(tuple[_Panel, ...]).validate_python(raw)
####


def _at(role: str, path: Path, *keys: str | int, shared: tuple[str, ...] = ()) -> Location:
    """Use checkout-relative paths and RFC 6901 escaping for JSON member names."""
    pointer = "".join("/" + str(key).replace("~", "~0").replace("/", "~1") for key in keys)
    return Location(role=role, path=path.relative_to(ROOT.parent).as_posix(), pointer=pointer, shared_with=shared)
####


@lru_cache
def _mappings() -> dict[str, tuple[Location, ...]]:
    """Map canonical device IDs to their explicit catalog and research register entries."""
    found: dict[str, list[Location]] = {name: [] for name in catalog}
    package = PROFILES / "catalog.json"
    data = decode(package.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("Expected the packaged catalog")
    ####
    for name in data["devices"]:
        found[name].append(_at("Catalog", package, "devices", name))
    ####
    for name, key in data["envelope_refs"].items():
        siblings = tuple(k for k, v in data["envelope_refs"].items() if v == key and k != name)
        found[name].append(_at("Shared scenario", package, "envelopes", key, shared=siblings))
    ####
    for dataset, register in registers().items():
        path = manifest().datasets[dataset].file
        for label, name in register.matches.items():
            if name is not None:
                found[name].append(_at("Research register", path, "devices", label))
            ####
        ####
    ####
    for dataset in manifest().datasets.values():
        for device in dataset.context_for:
            found[device].append(_at("Related study", dataset.file))
        ####
    ####
    return {name: tuple(refs) for name, refs in found.items()}
####


@lru_cache
def _calibration_locations() -> dict[tuple[str, str], Location]:
    """Map exact device and profile pairs to their shared calibration readings."""
    inputs = CalibrationInputs.read()
    path = manifest().datasets["evidence.calibration_inputs"].file
    result = {}
    for name, key, index in inputs.assignments():
        siblings = tuple(d for d in inputs.groups[index].applies_to if d != name)
        result[name, key] = _at("Calibration readings", path, "groups", index, shared=siblings)
    ####
    return result
####


def _donor(review: ProfileReview) -> str | None:
    """Distinguish borrowed parameters from the assembly studied in another offering."""
    if review.noise_input == "scenario_proxy":
        (donor,) = (r.target for r in catalog[review.device].identity.relationships if r.kind == "uses_estimate")
        return donor
    ####
    return review.source_device
####


def model_file(review: ProfileReview) -> Path:
    """Find the YAML that defines the reviewed model, including shared scenario templates."""
    source = catalog[review.device].resolve(review.profile, seed=review.draw_seed).source_path
    if source.parts[:2] != ("package:", "imu_catalog.data.example_profiles") or ".." in source.parts:
        raise ValueError(f"Unrecognized catalog path {source}")
    ####
    return PROFILES.joinpath(*source.parts[2:])
####


@lru_cache
def _sweeps(path: Path) -> tuple[_Sweep, ...]:
    return TypeAdapter(tuple[_Sweep, ...]).validate_python(decode(path.read_bytes()))
####


def _locations(review: ProfileReview, sensor: Sensor | None) -> Iterator[Location]:
    """Locate the selected parameters first, then device-level context, without transferring donor curves."""
    name = review.device
    yield _at("Model", model_file(review))
    yield _at("Family purpose", manifest().datasets["evidence.families"].file, catalog[name].identity.family)
    yield from _mappings()[name]
    if calibration := _calibration_locations().get((name, review.profile)):
        yield calibration
    ####
    donor = _donor(review)
    if donor and donor != name:
        for item in _mappings()[donor]:
            if item.role == "Research register":
                yield item.model_copy(update={"role": f"Donor register ({donor})"})
            ####
        ####
    ####
    if review.source_device:
        profile = "nominal" if review.noise_input == "component_proxy" else review.profile
        cells = QUALIFICATION / "source_cells.json"
        ((index, row),) = (
            (i, r)
            for i, r in enumerate(_panels(cells, "rows"))
            if review.source_device in r.devices and profile in r.profiles
        )
        shared = tuple(d for d in row.devices if d != review.source_device)
        yield _at(f"Printed inputs ({review.source_device})", cells, "rows", index, shared=shared)
    ####

    datasets = manifest().datasets
    labels = {
        "allan.clips": "Crop",
        "allan.adis_paths": "PDF coordinates",
        "allan.pulse_points": "Image coordinates",
        "allan.pulse_columns": "Pixel readings",
        "allan.pulse_axes": "Axis labels",
        "allan.supplement": "Additional readings",
        "allan.replication": "Repeat runs",
    }
    sources = {"Conditions": QUALIFICATION / "conditions.json"}
    sources.update(
        {key: row.file for key, row in datasets.items() if row.file.parent == DATA and row.file.suffix == ".json"}
    )
    for key, path in sources.items():
        for i, panel in enumerate(_panels(path)):
            if name in panel.devices and (not sensor or panel.sensor in (None, sensor)):
                shared = tuple(d for d in panel.devices if d != name)
                role = labels.get(key, "Conditions" if key == "Conditions" else "Source reading")
                label = (
                    f"{role} ({panel.sensor})"
                    if panel.sensor and role not in ("Pixel readings", "Axis labels")
                    else role
                )
                yield _at(label, path, *((i,) if key == "Conditions" else ("records", i)), shared=shared)
            ####
        ####
    ####
    for dataset, role in (("evidence.traces", "Thermal gain"), ("evidence.bias_traces", "Thermal bias")):
        path = datasets[dataset].file
        for i, trace in enumerate(_sweeps(path)):
            targets = TARGETS.get(trace.device, (trace.device,))
            channel = "gyro" if trace.channel == "Gyroscope" else "accel"
            if name in targets and (not sensor or sensor == channel):
                shared = tuple(d for d in targets if d != name)
                yield _at(f"{role} ({channel})", path, i, shared=shared)
            ####
        ####
    ####
    figures = QUALIFICATION / "figures.json"
    if name in _member_keys(figures):
        yield _at("Compiled curves", figures, name)
    ####
####


@lru_cache
def _member_keys(path: Path) -> frozenset[str]:
    data = decode(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    ####
    return frozenset(data)
####


def lookup(device: str, profile: str = "nominal", *, sensor: Sensor | None = None) -> Entry:
    """Join one reviewed profile to its source locations and explicit downstream proxy users.

    Coverage maps the requested sensor names to the recorded curve review codes.
    A reference to a device-level document alone confers no qualification on a profile.
    """
    ledger = load_ledger()
    name = catalog[device].name
    review = ledger.review(name, profile)
    consumers = tuple(f"{r.device}/{r.profile}" for r in ledger.reviews if r.device != name and _donor(r) == name)
    coverage: dict[Sensor, Coverage] = {"gyro": review.gyro.coverage, "accel": review.accel.coverage}
    return Entry(
        device=name,
        profile=profile,
        draw_seed=review.draw_seed,
        decision=review.decision,
        reason=review.reason,
        input_kind=review.noise_input,
        input_device=_donor(review),
        coverage={sensor: coverage[sensor]} if sensor else coverage,
        locations=tuple(_locations(review, sensor)),
        consumers=consumers,
    )
####
