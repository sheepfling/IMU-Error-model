"""Review boundaries for built-in evidence. Approval is a reviewed Git change, never a build side effect."""

from __future__ import annotations

from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path
from typing import TYPE_CHECKING

from .allan import ledger
from .records import ROOT, decode
from .stages import STAGES, _digest

if TYPE_CHECKING:
    from .ingestion import Review
####

LOCK = ROOT / "intake.lock"
PROPOSAL = Path("artifacts/research/proposed/intake.lock")


def _reading(path: Path, pointer: str, cache: dict) -> object:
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
        item = item[int(key)] if isinstance(item, list) else item[key]
    ####
    return item
####


def _derived(value: object) -> object:
    """Ignore platform libm rounding in recalculated diagnostic fields only."""
    if isinstance(value, float):
        return float(format(value, ".12g"))
    ####
    if isinstance(value, dict):
        return {k: _derived(v) for k, v in value.items()}
    ####
    if isinstance(value, list):
        return [_derived(v) for v in value]
    ####
    return value
####


def snapshot(checked: Review) -> dict:
    """Group accepted inputs by stage and fingerprint each offering's actual dependencies."""
    paths = {path: stage for stage, _, path in ledger.reviewed_paths()}
    inputs = {stage: {} for stage in STAGES}
    for stage, key, _ in ledger.reviewed_paths():
        inputs[stage][key] = checked.evidence.inputs[key]
    ####
    sources = {}
    for doc in checked.documents:
        # Consumers and roles change as profiles are added. Neither changes an edition.
        key = _digest([doc["url"], doc["sha256"]])
        sources[key] = _digest({k: v for k, v in doc.items() if k not in ("uses", "devices_or_editions")})
    ####
    cache: dict = {}
    figures = ledger.load_fit_inputs()
    profiles = {}
    for (device, profile), record in sorted(checked.profiles.items()):
        parts: dict[str, list] = {stage: [] for stage in STAGES}
        for ref in record.evidence.locations:
            path = ROOT.parent / ref.path
            if path in paths and ref.role != "Family purpose":
                parts[paths[path]].append([ref.role, _digest(_reading(path, ref.pointer, cache))])
            ####
        ####
        row = record.model_dump(mode="json")
        docs = (*record.sources.documents, *record.sources.other_device_research)
        editions = sorted({_digest([doc.url, doc.sha256]) for doc in docs})
        parts["research"].extend([row["identity"], row["sources"]["references"], editions])
        source = row["evidence"]["source_inputs"]
        if source:
            parts["capture"].append({k: v for k, v in source.items() if k != "access"})
        ####
        for sensor, conversions in row["normalization"].items():
            for item in conversions:
                item.pop("selected_si")
            ####
            figure = figures.get((device, sensor))
            if figure:
                parts["digitization"].append(figure.model_dump(mode="json"))
            ####
        ####
        parts["digitization"].append(row["normalization"])
        for study in row["evidence"]["contextual_studies"].values():
            parts["digitization"].append(study["observations"])
        ####
        # Only the transient log-space fit and squared white/bias crossing use
        # platform math here. Preserve exact source, saved fit and config hashes.
        options = row["comparison"]["opt_in"]
        if "short_noise_case" in options:
            options["short_noise_case"] = _derived(options["short_noise_case"])
        ####
        for channel in row["model"]["channels"].values():
            if stability := channel["stability"]:
                stability["white_equal_s"] = _derived(stability["white_equal_s"])
            ####
        ####
        parts["qualification"].extend([row["model"], row["comparison"], row["evidence"]["calibration"]])
        profiles[f"{device}/{profile}"] = dict(
            family=record.identity.family,
            editions=editions,
            stages={key: _digest(value) for key, value in parts.items()},
            limitations=dict(
                research=any(doc.retrieval_exception or not doc.exact_archives for doc in docs),
                capture=record.evidence.source_inputs is None,
                digitization=any(v != "figure" for v in record.evidence.curves.values()),
                qualification=record.comparison.horizon.physical_run_limit_s is None,
            ),
        )
    ####
    return dict(version=1, inputs=inputs, sources=sources, profiles=profiles)
####


def status(current: dict, accepted: dict, family: str | None = None) -> Iterator[dict]:
    """Yield each offering's stage states. Archive-only changes do not invalidate unchanged measurements."""
    if current["version"] != accepted.get("version"):
        raise ValueError("Unsupported intake lock")
    ####
    prior = accepted["profiles"]
    for key in sorted(current["profiles"].keys() | prior.keys()):
        new = current["profiles"].get(key)
        old = prior.get(key)
        group = (new or old)["family"]
        if family and family != group:
            continue
        ####
        states = {}
        stale = False
        for stage in STAGES:
            if not new:
                state = "removed"
            elif not old:
                state = "pending"
            else:
                changed = new["stages"][stage] != old["stages"][stage]
                if stage == "research":
                    stale = new["editions"] != old["editions"]
                    changed |= any(accepted["sources"].get(k) != current["sources"][k] for k in new["editions"])
                else:
                    stale |= changed
                ####
                limited = new["limitations"][stage]
                if stale or changed or limited != old["limitations"][stage]:
                    state = "invalidated"
                else:
                    state = "accepted_with_limitations" if limited else "accepted"
                ####
            ####
            states[stage] = state
        ####
        yield dict(family=group, offering=key, stages=states)
    ####
####


def changed_inputs(current: dict, accepted: dict) -> dict[str, list[str]]:
    """Map each stage to added, changed or removed inventory keys, including unassigned evidence."""
    result = {}
    for stage in STAGES:
        before, after = accepted["inputs"][stage], current["inputs"][stage]
        result[stage] = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    ####
    return result
####


def encode(data: dict) -> bytes:
    """Write one offering per line for reviewable changes."""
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


def read() -> dict:
    value = decode(LOCK.read_bytes())
    if not isinstance(value, dict):
        raise ValueError("Expected a reviewed intake lock")
    ####
    return value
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
