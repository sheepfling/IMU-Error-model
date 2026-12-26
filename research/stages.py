"""Offline intake checkpoints. A verified handoff describes work completed, never physical accuracy."""

from hashlib import sha256
import json
from pathlib import Path
from typing import get_args

from . import captures
from .allan import ledger
from .allan.capture import cells
from .ingestion import Review, review
from .intake import Register, family_briefs, registers
from .records import Stage, decode
from .units import UNITS

STAGES = get_args(Stage)


def _digest(value: object) -> str:
    """Hash a decoded result independently of JSON whitespace and member order."""
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
####


def digitization() -> dict:
    """Keep printed-row conversions and decoded figures separate from model choices and fits."""
    from examples.catalog.family_studies import calibration_readings, family_data, hg4930_figure

    readings = []
    for i, row in enumerate(ledger.read(cells.FILE)["rows"]):
        for field in sorted(row.keys() & cells.SI.keys()):
            unit = row[field][0]
            readings.append(
                dict(source_row=i, field=field, unit=UNITS[unit].unit, xyz=cells.convert(field, row).tolist())
            )
        ####
    ####
    figures = ledger.load_fit_inputs()
    # A single printed panel can be applicable to several device IDs.
    panels = [f.model_dump(mode="json") for (name, _), f in figures.items() if name == f.devices[0]]
    return dict(
        source_cells=readings,
        fit_inputs=panels,
        unassigned_family_figures=[panel for study in family_data() for panel in study["figures"]],
        unscaled_hg4930=[
            {key: value for key, value in figure.items() if key != "growth"} for figure in hg4930_figure()["figures"]
        ],
        temperature_markers=list(calibration_readings()),
    )
####


def _digitized(data: dict, studies: dict[str, Register]) -> dict:
    """Fingerprint both original-scale digitizations and normalized register values."""
    normalized = {
        key: {name: [r.normalized.model_dump(mode="json") for r in rows] for name, rows in study.devices.items()}
        for key, study in studies.items()
    }
    return dict(
        xyz_fields=len(data["source_cells"]),
        fit_panels=len(data["fit_inputs"]),
        register_readings=sum(len(rows) for study in normalized.values() for rows in study.values()),
        digitization_sha256=_digest(data),
        register_conversions_sha256=_digest(normalized),
    )
####


def _previous(path: Path) -> dict:
    """Read the saved prefix, rejecting missing steps and attempts to skip ahead."""
    old = decode(path.read_bytes())
    if not isinstance(old, dict) or old.get("version") != 1 or old.get("through") not in STAGES:
        raise ValueError("Expected an intake checkpoint")
    ####
    expected = STAGES[: STAGES.index(old["through"]) + 1]
    stages = old.get("stages")
    if (
        not isinstance(stages, dict)
        or set(stages) != set(expected)
        or any(not isinstance(v, dict) for v in stages.values())
    ):
        raise ValueError("Incomplete intake checkpoint")
    ####
    return stages
####


def _qualification(checked: Review) -> dict:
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
    return dict(
        profiles=profiles,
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
    digitized: dict | None = None,
) -> dict:
    """Verify the requested prefix in order. Only the last stage requires a runnable model."""
    if candidate and (through == "qualification" or checked is not None):
        raise ValueError("Candidate input checks cannot qualify models")
    ####
    steps = STAGES[: STAGES.index(through) + 1]
    previous = _previous(against) if against else {}
    saved = checked.evidence if checked else ledger.load_ledger(ledger.LEDGER)
    result: dict[str, dict] = {}
    panels: list[Path] = []
    archives = ledger.archive_captures()
    briefs = family_briefs()
    identities = {device for family in briefs.values() for device in family.devices}
    docs: list[dict] = []
    for stage in steps:
        inputs = {key: sha256(data).hexdigest() for key, data in ledger.reviewed_inputs(stage)}
        if not candidate:
            for key, digest in inputs.items():
                if saved.inputs.get(key) != digest:
                    raise ValueError(f"{stage} input differs from the reviewed ledger: {key}")
                ####
            ####
        ####
        step: dict = dict(inputs=inputs)
        if stage == "research":
            if not candidate and archives != saved.captures:
                raise ValueError("Research archive receipts differ from the reviewed ledger")
            ####
            docs = ledger.source_inventory(saved.model_copy(update={"captures": archives}))
            step.update(
                families=len(briefs),
                editions=len(docs),
                byte_matches=sum(bool(d["exact_archives"]) for d in docs),
                rendering_only=sum(bool(d["rendered_matches"]) and not d["exact_archives"] for d in docs),
                archive_exceptions={d["url"]: d["retrieval_exception"] for d in docs if d["retrieval_exception"]},
            )
        elif stage in ("capture", "digitization"):
            panels.extend(
                path for owner, _, path in ledger.reviewed_paths() if owner == stage and path.parent == captures.DATA
            )
            step.update(observations=ledger.check_observations(docs, panels, identities))
            register = ledger.read(cells.FILE)
            if stage == "capture":
                editions = {(doc["url"], doc["sha256"]) for doc in docs}
                for doc in register["sources"].values():
                    if (doc["url"].split("#")[0], doc["sha256"]) not in editions:
                        raise ValueError(f"Unknown source edition for {doc['title']}")
                    ####
                ####
                step.update(
                    printed_rows=len(register["rows"]),
                    assignments=len(cells.records(register)),
                    web_locations=len(cells.web_locations(register)),
                )
            else:
                studies = checked.registers if checked else registers(archives)
                step.update(_digitized(digitized if digitized is not None else digitization(), studies))
            ####
        else:
            step.update(_qualification(checked or review()))
        ####
        if stage in previous and previous[stage] != step:
            old = previous[stage]
            changed = sorted(key for key in old.keys() | step.keys() if old.get(key) != step.get(key))
            details = []
            for key in changed:
                if key in ("inputs", "profiles") and isinstance(old.get(key), dict):
                    details.extend(
                        k for k in sorted(old[key].keys() | step[key].keys()) if old[key].get(k) != step[key].get(k)
                    )
                else:
                    details.append(key)
                ####
            ####
            raise ValueError(f"Review {stage} before reusing this checkpoint. Changed {', '.join(details)}")
        ####
        result[stage] = step
    ####
    return dict(version=1, through=through, candidate=candidate, stages=result)
####
