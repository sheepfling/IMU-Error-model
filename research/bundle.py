"""Deterministic distribution of reviewed models and the observations behind them."""

from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from imu_catalog.qualification import model_guide

from . import acceptance
from .allan.ledger import csv_text, reviewed_inputs
from .archives import ArchiveRegister, inventory
from .contracts import ModelQualification
from .ingestion import Review
from .intake import FamilyResearch, Register
from .records import ROOT
from .run_export import agreement_row, decision_row, projection_row
from .run_review import audit, guide_summary
from .stages import checkpoint, digitization

OUTPUT = ROOT.parent / "artifacts/catalog-review/model-evidence.zip"

GUIDE = """# IMU model evidence

Use index.csv to choose a hardware identity and profile. Each file in families/
contains the same record as the offline catalog and the research --flow command.
The sha256 column covers the entire UTF-8 file including its final newline.

With this version of the repository on the Python path, run from the extracted folder

```python
from pathlib import Path
from research.contracts import ModelQualification

row = ModelQualification.load(Path("families/adis1647x/ADIS16470/nominal.json").read_bytes())
config = row.model.config
dt = row.model.sample_period_s
print(row.comparison.use, row.comparison.restriction)
```

For a smaller simulation input, open pair_file from index.csv. Read
selected.config and, when present, extended.config with
ImuConfig.model_validate. Keep sample_period_s and the original parameter
draw seed with the file. A null extended field means this selection has
no six-axis long-run comparison. No other profile has been substituted.
The extended configuration is an opt-in sensitivity test. Neither case
guarantees physical accuracy or bounds the other. See time_support for
source averaging intervals and any separate physical run limit.

archive_register.csv covers inputs, optional cases, supporting citations
and related research including records without a model assignment.
archive_needed.csv contains each unresolved source with its next action.
Join the two tables and model links by source_key. The cited edition can
change at the same live URL. Keep rendered matches, related pages, original
file bytes and calendar searches distinct. The register describes saved
checks. It makes no network requests and cannot guarantee current availability.

Schema version 2 includes contextual studies and calibration sensitivity checks.
Only model.config is active. A parameter draw uses the recorded draw seed, separate
from the simulator's realization seed. Alternatives under comparison.opt_in are
inactive. Check their conditions and evidence before using them. An Allan averaging
time does not establish physical accuracy over a run of that duration.

run-use.csv gives a disposition for every profile. Noise isolation rows point
to a separate same-device profile. No profile is replaced automatically.
Dynamic coverage means time-dependent bias terms on all six axes in one
configuration. The six_axis_walk_cases column identifies runnable alternatives
with a bias walk on every axis through the five 2–24 h checkpoints. A walk_case
adds a hypothetical two-hour crossover only where its parent lacks a walk.
This stress test supplies no measured drift coefficient or validity horizon.
Check the separate six_axis_close columns for local agreement
at the requested averaging time. Each listed role passed on all six named
axes of the primary figures, excluding provisional or edge-sensitive readings.
Blank means no such pass. It may reflect missing data. Shared figures and fits
to those same readings supply no independent verification.

run-agreement.csv covers every physical offering, with blank axes where a primary
figure is absent. Each bracket joins adjacent primary readings within 0.15 log10
decades of the continuous prediction including reading margins. The last usable
ratio compares the central reading with that prediction, even if outside tolerance.
These checks exclude provisional data and sensitive edge points. The model may
have used these observations for fitting. See separate_panels for other evidence.
These are Allan averaging times only. There is no elapsed-time qualification.

run-windows.csv reports analytical additive errors before clipping and rounding
at 1 s, 1 min, 10 min and 1, 2, 4, 8, 12 and 24 h where applicable. Integral sigma is one standard deviation
over elapsed time. Allan deviation uses a separate averaging time of equal
length. A constant startup offset contributes only to the integral. These are
predictions at the recorded seed for parameter draws. Alternatives are opt-in
sensitivity studies. A stress case supplies no performance bound.
known_startup_sigma isolates the same model with only independent turn-on spread
removed. Frozen drift is retained. independent_startup_sigma_si uses rad/s or m/s².
startup_variance_fraction is absent when total spread is zero.
figure_check compares the model in that row to the primary figure using the
continuous additive equations. Ratios follow the same order as reading times at
primary named-axis readings or both neighbors, separate from the native-grid
prediction. Blank means no such check. Inspect provisional and edge flags.
Follow device and profile through index.csv for conditions, sources, alternate
studies and limitations. Empty physical duration fields mean unverified.

intake.lock records accepted dependencies and limitations. stages.json groups the reviewed inputs by intake stage. sources.json lists all
editions, including unassigned studies and exceptions. Check the archive status
and scope separately from the model decision. digitization.json retains decoded
figure inputs and SI conversions. source_row indexes inputs/source_cells.json
rows from zero. Family traces without a grade or time unit stay separate.
See independent_studies for exploratory field comparisons. A content_archive
recovers matching file bytes. The origin_visit and visit_date together link
a pinned path to a dated Git snapshot. Neither qualifies the model duration.

inputs/ preserves the reviewed transcriptions, source cells, curves, fits and
other ledger inputs. Keys correspond to inputs.json. registers/ includes even
unassigned research labels with a null match. See research/README.md in the
checkout for source recovery and fit replay.
"""


def json_bytes(data: object) -> bytes:
    """Use the same encoding for single records, bulk records and schemas."""
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
####


def _put(archive: ZipFile, name: str, data: bytes) -> None:
    if any(part in (".", "..") or not re.fullmatch(r"[\w.-]+", part) for part in name.split("/")):
        raise ValueError(f"Unsafe evidence path {name}")
    ####
    info = ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compress_type=ZIP_DEFLATED)
####


def model_pair(record: ModelQualification, links: ArchiveRegister) -> dict:
    """Export the exact reviewed draw and only its own optional six-axis sensitivity case."""
    identity, model, review = record.identity, record.model, record.comparison
    key = identity.device, identity.profile
    guide = model_guide(*key) if review.long_option != "reference" else None
    summary = guide_summary(record, guide) if guide else None
    extended = None
    if guide and guide.extended and summary:
        case = guide.extended
        config = case.config
        extended = dict(
            role=summary.extended_role,
            kind=case.kind,
            label=case.label,
            use="Optional sensitivity study. Neither a performance bound nor a physical duration qualification.",
            source=case.source,
            warning=case.warning,
            physical_run_limit_s=case.physical_run_limit_s,
            allan_window_s=case.allan_window_s,
            basis_profile=case.basis_profile,
            changes_white_input=case.changes_white_input,
            base_sha256=case.base_sha256,
            config_sha256=sha256(config.model_dump_json().encode()).hexdigest(),
            config=config.model_dump(mode="json"),
            projections=[sample.model_dump(mode="json") for sample in case.examples],
        )
    ####
    return dict(
        schema_version=1,
        device=identity.device,
        profile=identity.profile,
        family=identity.family,
        sample_period_s=model.sample_period_s,
        requires_seed=model.requires_seed,
        draw_seed=model.draw_seed,
        draw_basis=model.draw_basis,
        selected=dict(
            use=review.use,
            restriction=review.restriction,
            noise_input=record.evidence.noise_input,
            input_device=record.evidence.input_device,
            config_sha256=model.config_sha256,
            config=model.config.model_dump(mode="json"),
        ),
        extended=extended,
        separate_comparison_profile=summary.comparison_profile if summary else None,
        time_support=review.model_dump(mode="json", include={"horizon"})["horizon"],
        allan_agreement={key: asdict(value) for key, value in summary.agreement.items()} if summary else None,
        interpretation=(
            "Agreement brackets compare primary Allan readings with the corresponding analytical curve. "
            "Averaging time is independent of physical run qualification. Projections are additive "
            "one-sigma angle (rad) and velocity (m/s) over elapsed seconds, in XYZ order, before output electronics."
        ),
        instrument=asdict(summary.instrument) if summary else None,
        sources=links.sources(key),
    )
####


def _models(archive: ZipFile, checked: Review, links: ArchiveRegister) -> None:
    rows = []
    for (device, profile), record in sorted(checked.profiles.items()):
        identity, model, comparison = record.identity, record.model, record.comparison
        path = f"families/{identity.family}/{device}/{profile}.json"
        data = json_bytes(record.model_dump(mode="json"))
        _put(archive, path, data)
        pair_path = f"pairs/{identity.family}/{device}/{profile}.json"
        pair = model_pair(record, links)
        pair_data = json_bytes(pair)
        _put(archive, pair_path, pair_data)
        rows.append(
            dict(
                manufacturer=identity.manufacturer,
                family=identity.family,
                device=device,
                profile=profile,
                file=path,
                purpose=identity.purpose,
                noise_input=record.evidence.noise_input,
                input_device=record.evidence.input_device,
                sample_period_s=model.sample_period_s,
                draw_seed=model.draw_seed,
                draw_basis=model.draw_basis,
                comparison_decision=comparison.decision,
                long_option=comparison.long_option,
                six_axis_walk_cases=" | ".join(comparison.growth_roles()),
                physical_run_limit_s=comparison.horizon.physical_run_limit_s,
                gyro_curve=comparison.gyro.coverage,
                accel_curve=comparison.accel.coverage,
                sha256=sha256(data).hexdigest(),
                pair_file=pair_path,
                pair_sha256=sha256(pair_data).hexdigest(),
                pending_sources=sum(bool(item["action"]) for item in pair["sources"]),
            )
        )
    ####
    _put(archive, "index.csv", csv_text(rows).encode())
####


def write_bundle(checked: Review, destination: Path = OUTPUT) -> Path:
    """Publish only after checking all source bytes against the review used for the models."""
    acceptance.verify(checked)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        pending = Path(tmp) / destination.name
        with ZipFile(pending, "w") as archive:
            _put(archive, "README.md", GUIDE.encode())
            _put(archive, "intake.lock", acceptance.LOCK.read_bytes())
            for schema in (ModelQualification, FamilyResearch, Register):
                _put(archive, f"schemas/{schema.__name__}.json", json_bytes(schema.model_json_schema()))
            ####
            inputs = {}
            for name, data in reviewed_inputs():
                inputs[name] = sha256(data).hexdigest()
                _put(archive, f"inputs/{name}", data)
            ####
            if inputs != checked.evidence.inputs:
                raise ValueError("Research inputs changed during publication")
            ####
            _put(archive, "inputs.json", json_bytes(inputs))
            _put(archive, "sources.json", json_bytes(checked.documents))
            decoded = digitization()
            _put(archive, "digitization.json", json_bytes(decoded.model_dump(mode="json")))
            receipts = checkpoint("qualification", checked=checked, digitized=decoded)
            _put(archive, "stages.json", json_bytes(receipts.model_dump(mode="json")))
            for name, register in sorted(checked.registers.items()):
                _put(archive, f"registers/{name}.json", json_bytes(register.model_dump(mode="json")))
            ####
            runs = audit(checked)
            _put(archive, "run-use.csv", csv_text([decision_row(row) for row in runs.decisions]).encode())
            _put(archive, "run-windows.csv", csv_text([projection_row(row) for row in runs.projections]).encode())
            _put(archive, "run-agreement.csv", csv_text([agreement_row(row) for row in runs.agreement]).encode())
            links = inventory(checked)
            _put(archive, "archive_register.csv", links.csv())
            _put(archive, "archive_needed.csv", links.csv(pending=True))
            _models(archive, checked, links)
        ####
        pending.replace(destination)
    ####
    return destination
####
