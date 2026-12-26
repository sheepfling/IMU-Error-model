"""Review the built-in families offline before publishing their catalog pages.

The compiled view joins existing research and model contracts. Only family
introductions are editorial inputs here. A shared family never selects a donor.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from imu_error_model import DeviceKind, catalog
from imu_error_model.qualification import (
    EvidenceLedger,
    horizon_evidence,
    model_coverage,
    profile_scope,
    run_scenario,
    short_noise_case,
    stress_case,
)
from .allan import ledger
from .allan.capture.cells import SI, WebLocation
from .allan.validation import closeout
from .index import Sensor, lookup
from .records import Record, decode, manifest

Key = tuple[str, str]
Vector = tuple[float, float, float]
Purpose = Annotated[str, Field(min_length=1, max_length=180)]


def family_briefs() -> dict[str, str]:
    """Map the catalog's exact family IDs to short descriptions of their intended use."""
    path = manifest().datasets["evidence.families"].file
    briefs = TypeAdapter(dict[str, Purpose]).validate_python(decode(path.read_bytes()))
    families = {device.identity.family for device in catalog.devices()}
    if families != briefs.keys() or any(not value.strip() for value in briefs.values()):
        raise ValueError(f"Check family descriptions {sorted(families ^ briefs.keys())}")
    ####
    return briefs
####


class Conversion(Record):
    """Original field → SI multiplier → source and selected XYZ values. A blank source stays blank."""

    quantity: Literal["White input", "Bias diffusion", "Reported stability"]
    field: str | None
    multiplier: float | None
    unit: str
    source_si: Vector | None
    selected_si: Vector | None
    web: WebLocation | None
####


class Trace(Record):
    """Publication metadata for exactly one built-in device and profile."""

    purpose: str
    decision: str
    reason: str
    normalization: dict[Sensor, tuple[Conversion, ...]]
    long_option: str
    config_sha256: str
    draw_seed: int | None
    draw_basis: str | None
####


@dataclass(frozen=True)
class Review:
    """A checked build. Profile keys are (device ID, profile ID), never display names."""

    evidence: EvidenceLedger
    documents: list[dict]
    observations: int
    profiles: dict[Key, Trace]

    def describe(self, device: str, profile: str = "nominal") -> dict:
        """Return the family, links, original observations, SI comparison, limits and model selection in order."""
        row = self.evidence.review(device, profile)
        name, key = row.device, row.profile
        selected = catalog[name]
        trace = self.profiles[name, key]
        entry = lookup(name, key)
        scope = profile_scope(name, key, seed=row.draw_seed)
        horizon = horizon_evidence(name, key)
        sources = selected.sources(key) if selected.identity.kind != DeviceKind.SYNTHETIC else ()
        roles: dict[tuple[str, str], set[str]] = defaultdict(set)
        for role, url, digest in ledger.profile_sources(row):
            roles[url.split("#")[0], digest].add(role)
        ####
        documents = []
        context = []
        for doc in self.documents:
            ref = doc["url"], doc["sha256"]
            if ref in roles:
                documents.append(dict(doc, uses=" | ".join(sorted(roles.pop(ref))), devices_or_editions=name))
            elif name in doc["devices_or_editions"].split(" | "):
                context.append(doc)
            ####
        ####
        if roles:
            raise ValueError(f"Missing source edition for {name}/{key}: {sorted(roles)}")
        ####
        short = short_noise_case(name) if key == "nominal" else None
        cases = {}
        for role, case in (
            ("short_noise_case", short),
            ("run_scenario", run_scenario(name, key)),
            ("stress_case", stress_case(name, key)),
        ):
            if case is not None:
                cases[role] = case.model_dump(mode="json", exclude={"traces"})
            ####
        ####
        return {
            "schema_version": 1,
            "identity": {
                "device": name,
                "profile": key,
                "family": selected.identity.family,
                "manufacturer": selected.identity.vendor,
                "purpose": trace.purpose,
                "part_numbers": [part.model_dump(mode="json") for part in selected.identity.part_numbers],
            },
            "sources": {
                "references": [s.model_dump(mode="json") for s in sources],
                "documents": documents,
                "other_device_research": context,
            },
            "evidence": {
                "noise_input": row.noise_input,
                "input_device": entry.input_device,
                "source_inputs": asdict(scope.source_inputs) if scope.source_inputs else None,
                "curves": entry.coverage,
                "locations": [x.model_dump(mode="json") for x in entry.locations],
            },
            "normalization": trace.model_dump(mode="json")["normalization"],
            "comparison": {
                "decision": row.decision,
                "reason": row.reason,
                "use": scope.purpose,
                "restriction": scope.restriction,
                "condition": scope.condition,
                "horizon": asdict(horizon),
                "gyro": row.gyro.model_dump(mode="json"),
                "accel": row.accel.model_dump(mode="json"),
                "long_option": trace.long_option,
                "opt_in": cases,
            },
            "model": {
                "profile": key,
                "sample_period_s": row.sample_period_s,
                "requires_seed": trace.draw_seed is not None,
                "draw_seed": row.draw_seed,
                "draw_basis": trace.draw_basis,
                "parameter_distribution": selected.default_characterization.model_dump(mode="json")
                if row.draw_seed is not None
                else None,
                "channels": {"gyro": asdict(scope.gyro), "accel": asdict(scope.accel)},
                "config_sha256": trace.config_sha256,
                "config": selected.resolve(key, seed=row.draw_seed).config.model_dump(mode="json"),
            },
        }
    ####
####


def _normalize(checked: ledger.CheckedInputs) -> dict[Key, dict[Sensor, list[Conversion]]]:
    """Group the exact SI checks by offering and channel, preserving the printed axis assignments."""
    result: dict[Key, dict[Sensor, list[Conversion]]] = defaultdict(lambda: {"gyro": [], "accel": []})
    for row in checked.readings:
        field = row["input_type"]
        group = result[row["device"], row["profile"]][row["sensor"]]
        group.append(
            Conversion(
                quantity=row["quantity"],
                field=field,
                multiplier=SI[field][row["interpreted_unit"]] if field else None,
                unit=row["si_unit"],
                source_si=row["source_xyz_si"],
                web=checked.web.get((row["sha256"], field)),
                # A stability specification alone does not configure any stochastic coefficient.
                selected_si=None if row["quantity"] == "Reported stability" else row["catalog_xyz_si"],
            )
        )
    ####
    return result
####


def review(*, refit: bool = False) -> Review:
    """Check all built-ins before rendering. Resolve each variant and keep longer cases opt-in."""
    briefs = family_briefs()
    checked = ledger.checked_inputs(refit=refit)
    conversions = _normalize(checked)
    offerings = {(o.device, o.profile): o for o in catalog.offerings()}
    if missing := {d.name for d in catalog.devices()} - {
        device for device, profile in offerings if profile == "nominal"
    }:
        raise ValueError(f"Missing baseline model for {sorted(missing)}")
    ####
    profiles: dict[Key, Trace] = {}
    for item in checked.ledger.reviews:
        key = item.device, item.profile
        device = catalog[item.device]
        normalized = conversions.pop(key)
        for channel in normalized.values():
            (white,) = (c for c in channel if c.quantity == "White input")
            if (white.source_si is None) != (item.source_device is None):
                raise ValueError(f"Inconsistent coefficient origin for {key}")
            ####
        ####
        advertised = offerings.pop(key)
        if advertised.requires_seed != (item.draw_seed is not None):
            raise ValueError(f"Mismatch between the advertised draw and the saved model for {key}")
        ####
        if item.draw_seed is not None:
            draw = device.default_characterization.sample(item.draw_seed)
            if draw != device.resolve(item.profile, seed=item.draw_seed).config:
                raise ValueError(f"Saved parameter distribution cannot reproduce {key}")
            ####
        ####
        coverage = model_coverage(*key) if item.decision != "reference" else None
        choice = closeout.long_option(coverage, run_scenario(*key), stress_case(*key))
        if choice == "open" and (not coverage or not coverage.limitation.strip()):
            raise ValueError(f"Document missing long-run coverage for {key}")
        ####
        profiles[key] = Trace(
            purpose=briefs[device.identity.family],
            decision=item.decision,
            reason=item.reason,
            normalization={k: tuple(v) for k, v in normalized.items()},
            long_option=choice,
            config_sha256=item.config_sha256,
            draw_seed=item.draw_seed,
            draw_basis=advertised.noise_evidence if advertised.requires_seed else None,
        )
    ####
    if conversions or offerings:
        raise ValueError("Review and advertised configurations differ")
    ####
    return Review(checked.ledger, checked.documents, checked.observations, profiles)
####
