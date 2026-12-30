"""Review boundaries for built-in evidence. Approval is a reviewed Git change, never a build side effect."""

from __future__ import annotations

from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path
from typing import Literal, Self, TypedDict

from pydantic import StrictBool, model_validator

from . import archives
from .allan import ledger
from .ingestion import Review
from .intake import Digest, Text
from .records import ROOT, Record, Stage, decode
from .stages import STAGES, Version, _digest


LOCK = ROOT / "intake.lock"
PROPOSAL = Path("artifacts/research/proposed/intake.lock")


class ProfileLock(Record):
    """Dependency fingerprints and explicit limitations of one reviewed offering."""

    family: Text
    editions: tuple[Digest, ...]
    stages: dict[Stage, Digest]
    limitations: dict[Stage, StrictBool]

    @model_validator(mode="after")
    def complete(self) -> Self:
        if set(STAGES) != self.stages.keys() or self.stages.keys() != self.limitations.keys():
            raise ValueError("Incomplete profile stages")
        ####
        if tuple(sorted(set(self.editions))) != self.editions:
            raise ValueError("Expected unique, ordered edition keys")
        ####
        return self
    ####
####


class IntakeLock(Record):
    """One reviewed intake snapshot, keyed by stage, edition digest and device/profile."""

    version: Version
    inputs: dict[Stage, dict[Text, Digest]]
    sources: dict[Digest, Digest]
    profiles: dict[Text, ProfileLock]

    @model_validator(mode="after")
    def dependencies(self) -> Self:
        if self.inputs.keys() != set(STAGES):
            raise ValueError("Incomplete inventory stages")
        ####
        for name, profile in self.profiles.items():
            if not self.sources.keys() >= set(profile.editions):
                raise ValueError(f"Unknown source edition in {name}")
            ####
        ####
        return self
    ####
####


State = Literal["pending", "removed", "invalidated", "accepted", "accepted_with_limitations"]


class Status(TypedDict):
    """Stage states for one device/profile in the CLI report."""

    family: str
    offering: str
    stages: dict[Stage, State]
####


def _reading(path: Path, pointer: str, cache: dict[Path, object]) -> object:
    """Resolve the exact observation. Row numbers locate data but do not identify it across editions."""
    if not pointer:
        return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    ####
    if path not in cache:
        cache[path] = decode(path.read_bytes())
    ####
    item = cache[path]
    for part in pointer.split("/")[1:]:
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(item, list) and key.isdecimal():
            item = item[int(key)]
        elif isinstance(item, dict):
            item = item[key]
        else:
            raise ValueError(f"Invalid observation pointer {pointer} in {path}")
        ####
    ####
    return item
####


def _derived(value: object, digits: int = 12) -> object:
    """Ignore platform libm rounding in recalculated diagnostic fields only."""
    if isinstance(value, float):
        return float(format(value, f".{digits}g"))
    ####
    if isinstance(value, dict):
        return {k: _derived(v, digits) for k, v in value.items()}
    ####
    if isinstance(value, list):
        return [_derived(v, digits) for v in value]
    ####
    return value
####


def snapshot(checked: Review) -> IntakeLock:
    """Group accepted inputs by stage and fingerprint each offering's actual dependencies."""
    paths: dict[Path, Stage] = {path: stage for stage, _, path in ledger.reviewed_paths()}
    inputs: dict[Stage, dict[str, str]] = {stage: {} for stage in STAGES}
    for stage, key, _ in ledger.reviewed_paths():
        inputs[stage][key] = checked.evidence.inputs[key]
    ####
    sources = {}
    for doc in checked.editions:
        # Consumers and roles change as profiles are added. Neither changes an edition.
        key = _digest([doc.url, doc.sha256])
        # Keep unchanged pre-Git-archive receipts stable when no deposit applies.
        sources[key] = _digest({
            k: v for k, v in doc.model_dump(mode="json").items()
            if k not in ("uses", "devices_or_editions")
            and not (v is None and k in ("content_archive", "origin_visit", "visit_date"))
        })
    ####
    cache: dict[Path, object] = {}
    backups = archives.inventory(checked)
    figures = ledger.load_fit_inputs()
    profiles = {}
    for (device, profile), record in sorted(checked.profiles.items()):
        parts: dict[Stage, list[object]] = {stage: [] for stage in STAGES}
        for ref in record.evidence.locations:
            path = ROOT.parent / ref.path
            if path in paths and ref.role != "Family purpose":
                parts[paths[path]].append([ref.role, _digest(_reading(path, ref.pointer, cache))])
            ####
        ####
        docs = (*record.sources.documents, *record.sources.other_device_research)
        editions = sorted({_digest([doc.url, doc.sha256]) for doc in docs})
        references = [citation.model_dump(mode="json") for citation in record.sources.references]
        parts["research"].extend([record.identity.model_dump(mode="json"), references, editions])
        links = backups.sources((device, profile))
        if links:
            parts["research"].append(_digest(links))
        ####
        if record.evidence.source_inputs:
            source = record.evidence.model_dump(
                mode="json", include={"source_inputs"}, exclude={"source_inputs": {"access"}}
            )
            parts["capture"].append(source["source_inputs"])
        ####
        normalized = {}
        for sensor, conversions in record.normalization.items():
            normalized[sensor] = [r.model_dump(mode="json", exclude={"selected_si"}) for r in conversions]
            if figure := figures.get((device, sensor)):
                parts["digitization"].append(figure.model_dump(mode="json"))
            ####
        ####
        parts["digitization"].append(normalized)
        for study in record.evidence.contextual_studies.values():
            parts["digitization"].append([r.model_dump(mode="json") for r in study.observations])
        ####

        # Round only recalculated diagnostic fields in the hash payload. Published
        # readings, saved fits and executable configurations retain full precision.
        comparison = record.comparison.model_dump(mode="json")
        for role in record.comparison.opt_in:
            if role not in ("short_noise_case", "growth_case", "walk_case"):
                continue
            ####
            option = comparison["opt_in"][role]
            # A one-ulp pole difference can accumulate over millions of samples.
            # Quantize only the recomputed projections and two-hour walk anchor
            # more coarsely. The parent cases retain the original inputs.
            if role in ("growth_case", "walk_case"):
                for row in option["examples"]:
                    for field in ("scenario_gyro_rad", "scenario_accel_m_s"):
                        row[field] = _derived(row[field], 7)
                    ####
                ####
                for sensor in ("gyroscope", "accelerometer"):
                    axis = option["document"][sensor]
                    if role == "walk_case":
                        axis["bias_random_walk_density"] = _derived(axis["bias_random_walk_density"], 7)
                    elif option["kind"] == "slow_walk":
                        # Releasing the slowest flicker mode recalibrates these
                        # amplitudes from differences of near-equal exponentials.
                        for field in ("flicker_bias_std", "turn_on_bias_std", "bias_random_walk_density"):
                            axis[field] = _derived(axis[field], 10)
                        ####
                    ####
                ####
            ####
            comparison["opt_in"][role] = _derived(option)
        ####
        model = record.model.model_dump(mode="json")
        for name, channel in record.model.channels.items():
            if channel.stability:
                stability = model["channels"][name]["stability"]
                stability["white_equal_s"] = _derived(stability["white_equal_s"])
            ####
        ####
        calibration = record.evidence.model_dump(mode="json", include={"calibration"})["calibration"]
        parts["qualification"].extend([model, comparison, calibration])
        profiles[f"{device}/{profile}"] = ProfileLock(
            family=record.identity.family,
            editions=tuple(editions),
            stages={key: _digest(value) for key, value in parts.items()},
            limitations={
                "research": any(item["action"] or item["status"] == "render_match" for item in links),
                "capture": record.evidence.source_inputs is None,
                "digitization": any(v != "figure" for v in record.evidence.curves.values()),
                "qualification": record.comparison.horizon.physical_run_limit_s is None,
            },
        )
    ####
    return IntakeLock(version=1, inputs=inputs, sources=sources, profiles=profiles)
####


def status(current: IntakeLock, accepted: IntakeLock, family: str | None = None) -> Iterator[Status]:
    """Yield each offering's stage states. Archive-only changes do not invalidate unchanged measurements."""
    prior = accepted.profiles
    for key in sorted(current.profiles.keys() | prior.keys()):
        new = current.profiles.get(key)
        old = prior.get(key)
        group = new.family if new else prior[key].family
        if family and family != group:
            continue
        ####
        states: dict[Stage, State] = {}
        stale = False
        for stage in STAGES:
            if not new:
                state = "removed"
            elif not old:
                state = "pending"
            else:
                changed = new.stages[stage] != old.stages[stage]
                if stage == "research":
                    stale = new.editions != old.editions
                    changed |= any(accepted.sources.get(k) != current.sources[k] for k in new.editions)
                else:
                    stale |= changed
                ####
                limited = new.limitations[stage]
                if stale or changed or limited != old.limitations[stage]:
                    state = "invalidated"
                else:
                    state = "accepted_with_limitations" if limited else "accepted"
                ####
            ####
            states[stage] = state
        ####
        yield Status(family=group, offering=key, stages=states)
    ####
####


def changed_inputs(current: IntakeLock, accepted: IntakeLock) -> dict[str, list[str]]:
    """Map each stage to added, changed or removed inventory keys, including unassigned evidence."""
    result = {}
    for stage in STAGES:
        before, after = accepted.inputs[stage], current.inputs[stage]
        result[stage] = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    ####
    return result
####


def encode(lock: IntakeLock) -> bytes:
    """Write one offering per line for reviewable changes."""
    data = lock.model_dump(mode="json")
    lines = ['{"version":1,']
    for section in ("inputs", "sources", "profiles"):
        rows = [
            json.dumps(k) + ":" + json.dumps(v, sort_keys=True, separators=(",", ":"))
            for k, v in sorted(data[section].items())
        ]
        lines.append(json.dumps(section) + ":{\n" + ",\n".join(rows) + "\n}" + ("," if section != "profiles" else ""))
    ####
    return ("\n".join(lines) + "\n}\n").encode()
####


def read() -> IntakeLock:
    """Validate the reviewed dependency graph before comparing any offerings."""
    return IntakeLock.model_validate(decode(LOCK.read_bytes()))
####


def verify(checked: Review) -> None:
    """Reject pending, changed or removed dependencies before publication, including unassigned observations."""
    current = snapshot(checked)
    accepted = read()
    if current != accepted:
        changes = [
            f"{r['offering']} {stage}"
            for r in status(current, accepted)
            for stage, state in r["stages"].items()
            if state in ("invalidated", "pending", "removed")
        ]
        detail = ", ".join(changes[:6]) or "inventory or shared research inputs"
        raise ValueError(f"Intake acceptance required for {detail}. Run python -m research --intake-status")
    ####
####
