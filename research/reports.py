"""Reconstruct review tables independently of the website and any earlier build."""

from pathlib import Path

from imu_catalog.qualification import EvidenceLedger, load_ledger
from . import archives
from .allan import ledger, long_profiles
from .allan.capture import figure_paths
from .allan.models import axis_sensitivity, fit, growth, window_fit
from .allan.validation import closeout, review
from .ingestion import review as review_catalog
from .records import destination, diagnostic_bytes, manifest
from .tables import csv_export, snapshot


def registers(checked: EvidenceLedger) -> dict[Path, str]:
    """Map register output paths to CSV text for the review archive and local reports."""
    return closeout.snapshot() | {ledger.TABLE: ledger.table(checked), ledger.SOURCES: ledger.sources(checked)}
####


def csv_names() -> list[str]:
    """List the public table names, including CSV views of the channel-grouped JSONL tables."""
    registry = manifest()
    return sorted([e.file.stem for e in registry.exports.values() if e.file.suffix == ".csv"] + list(registry.tables))
####


def csv_report(name: str) -> bytes:
    """Generate a named UTF-8 table directly from its authoritative inputs."""
    if name in ("archive_register", "archive_needed"):
        return archives.inventory(review_catalog()).csv(pending=name == "archive_needed")
    ####
    if name in manifest().tables:
        return csv_export(name)
    ####
    if name == "adis_window":
        return window_fit.window_csv().encode()
    ####
    if name == "scores":
        return fit.score_csv(ledger.read(fit.HERE / "reviewed/fits.json")).encode()
    ####
    if name == "growth":
        return growth.score_csv(ledger.read(fit.HERE / "reviewed/growth.json")["studies"]).encode()
    ####
    if name == "long_profiles":
        return long_profiles.score_csv(long_profiles.review_candidates()).encode()
    ####
    if name == "axis_sensitivity":
        return axis_sensitivity.score_csv().encode()
    ####
    if name == "review":
        return review.spreadsheet().encode()
    ####
    if name == "sources":
        return ledger.sources(load_ledger()).encode()
    ####
    if name == "ledger":
        return ledger.table(load_ledger()).encode()
    ####
    for path, text in closeout.snapshot().items():
        if path.stem == name:
            return text.encode()
        ####
    ####
    raise KeyError(name)
####


def export() -> tuple[Path, ...]:
    """Recheck all candidates, materialize the declared reports, then write under artifacts/ only."""
    verified = review_catalog(refit=True)
    register = registers(verified.evidence)
    links = archives.inventory(verified)
    outputs = {key: diagnostic_bytes(value) for key, value in ledger.replay_diagnostics().items()}
    outputs["allan.points"] = diagnostic_bytes(figure_paths.points())
    outputs["allan.adis_edges"] = diagnostic_bytes([g.edges for g in figure_paths.grids()])
    for name, table in manifest().tables.items():
        outputs[table.dataset] = snapshot(name)
    ####
    outputs["evidence.archive_register"] = links.csv()
    outputs["evidence.archive_needed"] = links.csv(pending=True)
    for key, item in manifest().exports.items():
        path = item.file
        if path.suffix == ".csv" and key not in outputs:
            outputs[key] = register[path].encode() if path in register else csv_report(path.stem)
        ####
    ####
    if outputs.keys() != manifest().exports.keys():
        raise ValueError(f"Missing or unexpected report {outputs.keys() ^ manifest().exports.keys()}")
    ####
    paths = []
    for key, content in sorted(outputs.items()):
        path = destination(key)
        path.write_bytes(content)
        paths.append(path)
    ####
    return tuple(paths)
####
