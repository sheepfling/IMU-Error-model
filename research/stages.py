"""Offline intake checkpoints. A verified handoff describes work completed, never physical accuracy."""

from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Self, get_args

from pydantic import Field, JsonValue, StrictBool, field_serializer, model_validator

from . import captures
from .allan import ledger
from .allan.capture import cells
from .allan.capture.field_records import FieldData
from .allan.models.fit import Figure, PulseFigure
from .contracts import ArchiveEdition, OptionRole
from .ingestion import Review, review
from .intake import Digest, Register, Text, Url, family_briefs, registers
from .records import Record, Stage, decode
from .units import UNITS, VARIANCES

STAGES: tuple[Stage, ...] = get_args(Stage)
Count = Annotated[int, Field(strict=True, ge=0)]
Version = Annotated[int, Field(strict=True, ge=1, le=1)]


class _Reading(Record):
    source_row: Count
    field: Text
    unit: Text
    xyz: tuple[float, float, float]
####


class Digitization(Record):
    """Decoded evidence before any model choice. Context panels are exported unchanged."""

    source_cells: list[_Reading]
    fit_inputs: list[Figure | PulseFigure]
    unassigned_family_figures: list[dict[str, JsonValue]]
    unscaled_hg4930: list[dict[str, JsonValue]]
    temperature_markers: list[dict[str, JsonValue]]
    independent_studies: FieldData

    @field_serializer("independent_studies")
    def observations(self, studies: FieldData) -> dict[str, JsonValue]:
        """Preserve absent optional study fields in the digitization export."""
        return studies.model_dump(mode="json", exclude_unset=True)
    ####
####


class _Receipt(Record):
    inputs: dict[Text, Digest]
####


class _Research(_Receipt):
    supplementary_replay_checks: Count
    families: Count
    editions: Count
    byte_matches: Count
    content_archives: Count
    dated_git_paths: Count
    rendering_only: Count
    archive_exceptions: dict[Url, Text]
####


class _Capture(_Receipt):
    observations: Count
    printed_rows: Count
    assignments: Count
    web_locations: Count
####


class _Digitized(_Receipt):
    observations: Count
    xyz_fields: Count
    fit_panels: Count
    supplementary_allan_axes: Count
    unassigned_lag_panels: Count
    register_readings: Count
    digitization_sha256: Digest
    register_conversions_sha256: Digest
####


class _Qualification(_Receipt):
    profiles: dict[Text, Digest]
    six_axis_walk_cases: dict[Text, list[OptionRole]]
    condition_walk_cases: dict[Text, list[OptionRole]]
    physical_run_limits: Count
####


Step = _Research | _Capture | _Digitized | _Qualification


class _Stages(Record):
    """Each stage name selects its own receipt schema, including during replay."""

    research: _Research
    capture: _Capture | None = None
    digitization: _Digitized | None = None
    qualification: _Qualification | None = None
####


class Checkpoint(Record):
    """A contiguous prefix of the intake, with a specific receipt for each completed stage."""

    version: Version
    through: Stage
    candidate: StrictBool
    stages: _Stages

    @field_serializer("stages")
    def completed(self, stages: _Stages) -> dict[str, JsonValue]:
        """Omit future stages so saved checkpoints keep their original wire format."""
        return stages.model_dump(mode="json", exclude_unset=True)
    ####

    @model_validator(mode="after")
    def complete(self) -> Self:
        expected = STAGES[: STAGES.index(self.through) + 1]
        if self.stages.model_fields_set != set(expected) or any(getattr(self.stages, name) is None for name in expected):
            raise ValueError("Incomplete intake checkpoint")
        ####
        if self.candidate and self.through == "qualification":
            raise ValueError("Candidate input checks cannot qualify models")
        ####
        return self
    ####
####


def _digest(value: object) -> str:
    """Hash a decoded result independently of JSON whitespace and member order."""
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
####


def digitization() -> Digitization:
    """Keep printed-row conversions and decoded figures separate from model choices and fits."""
    from examples.catalog.family_studies import calibration_readings, family_data, hg4930_figure
    from .allan.capture.field_units import digitize

    readings = []
    for i, row in enumerate(ledger.read(cells.FILE)["rows"]):
        for field in sorted(row.keys() & cells.SI.keys()):
            unit = row[field][0]
            x, y, z = cells.convert(field, row)
            readings.append(
                _Reading(
                    source_row=i,
                    field=field,
                    unit=VARIANCES[field][1] if "sample_period_s" in row else UNITS[unit].unit,
                    xyz=(float(x), float(y), float(z)),
                )
            )
        ####
    ####
    figures = ledger.load_fit_inputs()
    # A single printed panel can be applicable to several device IDs.
    panels = [f for (name, _), f in figures.items() if name == f.devices[0]]
    return Digitization(
        source_cells=readings,
        fit_inputs=panels,
        unassigned_family_figures=[panel for study in family_data() for panel in study["figures"]],
        unscaled_hg4930=[
            {key: value for key, value in figure.items() if key != "growth"} for figure in hg4930_figure()["figures"]
        ],
        temperature_markers=list(calibration_readings()),
        independent_studies=digitize(),
    )
####


def _digitized(
    data: Digitization, studies: dict[str, Register], inputs: dict[str, str], observations: int
) -> _Digitized:
    """Fingerprint both original-scale digitizations and normalized register values."""
    normalized = {
        key: {name: [r.normalized.model_dump(mode="json") for r in rows] for name, rows in study.devices.items()}
        for key, study in studies.items()
    }
    return _Digitized(
        inputs=inputs, observations=observations,
        xyz_fields=len(data.source_cells),
        fit_panels=len(data.fit_inputs),
        supplementary_allan_axes=sum(
            len(traces)
            for stream in data.independent_studies.boxi.values()
            for traces in stream.deviation_si.values()
        ),
        unassigned_lag_panels=len(data.independent_studies.nassar),
        register_readings=sum(len(rows) for study in normalized.values() for rows in study.values()),
        digitization_sha256=_digest(data.model_dump(mode="json")),
        register_conversions_sha256=_digest(normalized),
    )
####


def _changes(before: Step, after: Step) -> list[str]:
    """List changed summary fields and individual file or profile keys in a replay."""
    old, new = before.model_dump(), after.model_dump()
    details = []
    for key in sorted(old):
        if old[key] == new[key]:
            continue
        ####
        if key in ("inputs", "profiles"):
            left, right = old[key], new[key]
            details.extend(k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k))
        else:
            details.append(key)
        ####
    ####
    return details
####


def _qualification(checked: Review, inputs: dict[str, str]) -> _Qualification:
    """Fingerprint the decisions and runnable products separately from their original evidence."""
    profiles = {
        f"{device}/{profile}": _digest(
            {
                "model": record.model.model_dump(mode="json"),
                "comparison": record.comparison.model_dump(mode="json"),
            }
        )
        for (device, profile), record in sorted(checked.profiles.items())
    }
    return _Qualification(
        inputs=inputs, profiles=profiles,
        six_axis_walk_cases={
            device: list(row.comparison.growth_roles())
            for (device, profile), row in sorted(checked.profiles.items())
            if profile == "nominal" and row.comparison.decision != "reference"
        },
        condition_walk_cases={
            f"{device}/{profile}": list(row.comparison.growth_roles())
            for (device, profile), row in sorted(checked.profiles.items())
            if profile != "nominal" and row.comparison.growth_roles()
        },
        physical_run_limits=sum(
            row.comparison.horizon.physical_run_limit_s is not None for row in checked.profiles.values()
        ),
    )
####


def checkpoint(
    through: Stage,
    *,
    checked: Review | None = None,
    against: Path | None = None,
    candidate: bool = False,
    digitized: Digitization | None = None,
) -> Checkpoint:
    """Verify the requested prefix in order. Only the last stage requires a runnable model."""
    if candidate and (through == "qualification" or checked is not None):
        raise ValueError("Candidate input checks cannot qualify models")
    ####
    steps = STAGES[: STAGES.index(through) + 1]
    previous = Checkpoint.model_validate(decode(against.read_bytes())).stages if against else None
    saved = checked.evidence if checked else ledger.load_ledger(ledger.LEDGER)
    result: dict[Stage, Step] = {}
    panels: list[Path] = []
    archives = ledger.archive_captures()
    briefs = family_briefs()
    identities = {device for family in briefs.values() for device in family.devices}
    docs: list[ArchiveEdition] = []
    for stage in steps:
        inputs = {key: sha256(data).hexdigest() for key, data in ledger.reviewed_inputs(stage)}
        if not candidate:
            for key, digest in inputs.items():
                if saved.inputs.get(key) != digest:
                    raise ValueError(f"{stage} input differs from the reviewed ledger: {key}")
                ####
            ####
        ####
        step: Step
        if stage == "research":
            from .archives import copies

            if not candidate and archives != saved.captures:
                raise ValueError("Research archive receipts differ from the reviewed ledger")
            ####
            docs = ledger.source_inventory(saved.model_copy(update={"captures": archives}))
            step = _Research(
                inputs=inputs, supplementary_replay_checks=len(copies()),
                families=len(briefs),
                editions=len(docs),
                byte_matches=sum(bool(d.exact_archives) for d in docs),
                content_archives=sum(bool(d.content_archive) for d in docs),
                dated_git_paths=sum(bool(d.origin_visit) for d in docs),
                rendering_only=sum(bool(d.rendered_matches) and not d.exact_archives for d in docs),
                archive_exceptions={d.url: d.retrieval_exception for d in docs if d.retrieval_exception},
            )
        elif stage in ("capture", "digitization"):
            panels.extend(
                path for owner, _, path in ledger.reviewed_paths() if owner == stage and path.parent == captures.DATA
            )
            observations = ledger.check_observations(docs, panels, identities)
            register = ledger.read(cells.FILE)
            if stage == "capture":
                editions = {(d.url, d.sha256) for d in docs}
                for doc in register["sources"].values():
                    if (doc["url"].split("#")[0], doc["sha256"]) not in editions:
                        raise ValueError(f"Unknown source edition for {doc['title']}")
                    ####
                ####
                step = _Capture(
                    inputs=inputs, observations=observations,
                    printed_rows=len(register["rows"]),
                    assignments=len(cells.records(register)),
                    web_locations=len(cells.web_locations(register)),
                )
            else:
                studies = checked.registers if checked else registers(archives)
                step = _digitized(digitized or digitization(), studies, inputs, observations)
            ####
        else:
            step = _qualification(checked or review(), inputs)
        ####
        prior: Step | None = getattr(previous, stage) if previous else None
        if prior is not None and prior != step:
            details = _changes(prior, step)
            raise ValueError(f"Review {stage} before reusing this checkpoint. Changed {', '.join(details)}")
        ####
        result[stage] = step
    ####
    return Checkpoint(version=1, through=through, candidate=candidate, stages=_Stages.model_validate(result))
####
