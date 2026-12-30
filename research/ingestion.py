"""Compile, check and publish the same source-to-model record for every catalog offering."""

from collections import defaultdict
from dataclasses import dataclass

from pydantic import JsonValue

from examples.studies.calibration import CalibrationRow, qualification
from imu_catalog import DeviceKind, catalog
from imu_catalog.qualification import (
    EvidenceLedger,
    ProfileReview,
    horizon_evidence,
    model_coverage,
    profile_scope,
    short_noise_case,
)
from imu_catalog.qualification.engineering import run_options
from .allan import ledger
from .allan.validation import closeout
from .contracts import (
    Comparison,
    Conversion,
    Edition,
    Evidence,
    Identity,
    Model,
    ModelQualification,
    ParameterStudy,
    Sources,
    VarianceConversion,
)
from .index import Sensor, lookup
from .intake import FamilyResearch, Register, families, registers
from .units import SI

Key = tuple[str, str]


@dataclass(frozen=True)
class Review:
    """A fully checked build. Keys are exact (device, profile) IDs, never display names."""

    evidence: EvidenceLedger
    editions: tuple[Edition, ...]
    observations: int
    families: dict[str, FamilyResearch]
    registers: dict[str, Register]
    profiles: dict[Key, ModelQualification]

    @property
    def documents(self) -> list[dict[str, JsonValue]]:
        """Export assigned editions in the archive register's field order."""
        return [edition.model_dump(mode="json") for edition in self.editions]
    ####

    def describe(self, device: str, profile: str = "nominal") -> dict[str, JsonValue]:
        """Return the same record used by the offline site, CLI and bulk export."""
        row = self.evidence.review(device, profile)
        return self.profiles[row.device, row.profile].model_dump(mode="json")
    ####
####


def _sources(row: ProfileReview, editions: tuple[Edition, ...]) -> Sources:
    """Attach only the exact edition to model inputs. Other studies remain contextual."""
    device = catalog[row.device]
    roles: dict[tuple[str, str], set[str]] = defaultdict(set)
    for role, url, digest in ledger.profile_sources(row):
        roles[url.split("#")[0], digest].add(role)
    ####
    documents = []
    context = []
    for doc in editions:
        ref = doc.url, doc.sha256
        if ref in roles:
            documents.append(
                doc.model_copy(update=dict(uses=" | ".join(sorted(roles.pop(ref))), devices_or_editions=row.device))
            )
        elif row.device in doc.devices_or_editions.split(" | "):
            context.append(doc)
        ####
    ####
    if roles:
        raise ValueError(f"Missing source edition for {row.device}/{row.profile}: {sorted(roles)}")
    ####
    refs = device.sources(row.profile) if device.identity.kind != DeviceKind.SYNTHETIC else ()
    return Sources(references=refs, documents=tuple(documents), other_device_research=tuple(context))
####


def _context(inputs: dict[str, Register]) -> dict[str, dict[str, ParameterStudy]]:
    """Index exact-device observations by hardware, then by their original register ID."""
    result: dict[str, dict[str, ParameterStudy]] = defaultdict(dict)
    for dataset, register in inputs.items():
        for label, name in register.matches.items():
            if name is None:
                continue
            ####
            rows = register.devices[label]
            keys = {r.source_id for r in rows if r.source_id}
            result[name][dataset] = ParameterStudy(
                label=label, observations=rows, sources={k: register.sources[k] for k in sorted(keys)}
            )
        ####
    ####
    return result
####


def _normalize(checked: ledger.CheckedInputs) -> dict[Key, dict[Sensor, tuple[Conversion, ...]]]:
    """Group SI checks by offering and channel, preserving the printed axis assignments."""
    result: dict[Key, dict[Sensor, list[Conversion]]] = defaultdict(lambda: {"gyro": [], "accel": []})
    for row in checked.readings:
        field = row["input_type"]
        group = result[row["device"], row["profile"]][row["sensor"]]
        values = dict(
            quantity=row["quantity"], field=field, unit=row["si_unit"], source_si=row["source_xyz_si"],
            web=checked.web.get((row["sha256"], field)),
            selected_si=None if row["quantity"] == "Reported stability" else row["catalog_xyz_si"],
        )
        if row["variance_period_s"] is not None:
            group.append(VarianceConversion.model_validate(dict(**values, multiplier=None, variance_period_s=row["variance_period_s"])))
        else:
            factor = SI[field][row["interpreted_unit"]] if field else None
            group.append(Conversion.model_validate(dict(**values, multiplier=factor)))
        ####
    ####
    return {key: {sensor: tuple(rows) for sensor, rows in channels.items()} for key, channels in result.items()}
####


def _compile(
    row: ProfileReview,
    family: FamilyResearch,
    sources: Sources,
    context: dict[str, ParameterStudy],
    calibration: list[CalibrationRow],
    normalized: dict[Sensor, tuple[Conversion, ...]],
    draw_basis: str | None,
) -> ModelQualification:
    name, key = row.device, row.profile
    device = catalog[name]
    entry = lookup(name, key)
    scope = profile_scope(name, key, seed=row.draw_seed)
    cases = run_options(name, key)
    run, stress = cases.run_scenario, cases.stress_case
    coverage = model_coverage(name, key) if row.decision != "reference" else None
    choice = closeout.long_option(coverage, run, stress)
    if choice == "open" and (not coverage or not coverage.limitation.strip()):
        raise ValueError(f"Document missing long-run coverage for {name}/{key}")
    ####
    options = {}
    if key == "nominal" and (short := short_noise_case(name)):
        options["short_noise_case"] = short
    ####
    if run:
        options["run_scenario"] = run
    ####
    if stress:
        options["stress_case"] = stress
    ####
    if growth := cases.growth_case:
        options["growth_case"] = growth
    ####
    if walk := cases.walk_case:
        options["walk_case"] = walk
    ####
    return ModelQualification(
        identity=Identity(
            device=name,
            profile=key,
            family=family.family,
            manufacturer=device.identity.vendor,
            purpose=family.purpose,
            part_numbers=device.identity.part_numbers,
        ),
        sources=sources,
        evidence=Evidence(
            noise_input=row.noise_input,
            input_device=entry.input_device,
            source_inputs=scope.source_inputs,
            curves=entry.coverage,
            locations=entry.locations,
            contextual_studies=context,
            calibration=tuple(calibration),
        ),
        normalization=normalized,
        comparison=Comparison(
            decision=row.decision,
            reason=row.reason,
            use=scope.purpose,
            restriction=scope.restriction,
            condition=scope.condition,
            horizon=horizon_evidence(name, key),
            gyro=row.gyro,
            accel=row.accel,
            long_option=choice,
            opt_in=options,
        ),
        model=Model(
            profile=key,
            sample_period_s=row.sample_period_s,
            requires_seed=row.draw_seed is not None,
            draw_seed=row.draw_seed,
            draw_basis=draw_basis,
            parameter_distribution=device.default_characterization if row.draw_seed is not None else None,
            channels={"gyro": scope.gyro, "accel": scope.accel},
            config_sha256=row.config_sha256,
            config=device.resolve(key, seed=row.draw_seed).config,
        ),
    )
####


def candidate_review(*, refit: bool = False) -> Review:
    """Run the scientific checks on a candidate. Publication also requires accepted dependencies."""
    groups = families()
    checked = ledger.checked_inputs(refit=refit)
    editions = checked.editions
    inputs = registers()
    studies = _context(inputs)
    calibrations = qualification(inputs["evidence.register"])
    conversions = _normalize(checked)
    offerings = {(o.device, o.profile): o for o in catalog.offerings()}
    if missing := {d.name for d in catalog.devices()} - {d for d, p in offerings if p == "nominal"}:
        raise ValueError(f"Missing baseline model for {sorted(missing)}")
    ####
    profiles: dict[Key, ModelQualification] = {}
    for row in checked.ledger.reviews:
        key = row.device, row.profile
        advertised = offerings.pop(key)
        if advertised.requires_seed != (row.draw_seed is not None):
            raise ValueError(f"Mismatch between the advertised draw and the saved model for {key}")
        ####
        profiles[key] = _compile(
            row,
            groups[catalog[row.device].identity.family],
            _sources(row, editions),
            studies.get(row.device, {}),
            calibrations.get(row.device, {}).get(row.profile, []),
            conversions.pop(key),
            advertised.noise_evidence if advertised.requires_seed else None,
        )
    ####
    if conversions or offerings:
        raise ValueError("Review and advertised configurations differ")
    ####
    return Review(checked.ledger, editions, checked.observations, groups, inputs, profiles)
####


def review(*, refit: bool = False) -> Review:
    """Require both scientific consistency and the reviewed intake snapshot before publication."""
    from .acceptance import verify

    checked = candidate_review(refit=refit)
    verify(checked)
    return checked
####
