"""Deterministic distribution of reviewed models and the observations behind them."""

from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import acceptance
from .allan.ledger import csv_text, reviewed_inputs
from .contracts import ModelQualification
from .ingestion import Review
from .intake import FamilyResearch, Register
from .records import ROOT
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

Schema version 2 includes contextual studies and calibration sensitivity checks.
Only model.config is active. A parameter draw uses the recorded draw seed, separate
from the simulator's realization seed. Alternatives under comparison.opt_in are
inactive. Check their conditions and evidence before using them. An Allan averaging
time does not establish physical accuracy over a run of that duration.

intake.lock records accepted dependencies and limitations. stages.json groups the reviewed inputs by intake stage. sources.json lists all
editions, including unassigned studies and exceptions. Check the archive status
and scope separately from the model decision. digitization.json retains decoded
figure inputs and SI conversions. source_row indexes inputs/source_cells.json
rows from zero. Family traces without a grade or time unit stay separate.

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


def _models(archive: ZipFile, checked: Review) -> None:
    rows = []
    for (device, profile), record in sorted(checked.profiles.items()):
        identity, model, comparison = record.identity, record.model, record.comparison
        path = f"families/{identity.family}/{device}/{profile}.json"
        data = json_bytes(record.model_dump(mode="json"))
        _put(archive, path, data)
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
                physical_run_limit_s=comparison.horizon.physical_run_limit_s,
                gyro_curve=comparison.gyro.coverage,
                accel_curve=comparison.accel.coverage,
                sha256=sha256(data).hexdigest(),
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
            _put(archive, "digitization.json", json_bytes(decoded))
            receipts = checkpoint("qualification", checked=checked, digitized=decoded)
            _put(archive, "stages.json", json_bytes(receipts))
            for name, register in sorted(checked.registers.items()):
                _put(archive, f"registers/{name}.json", json_bytes(register.model_dump(mode="json")))
            ####
            _models(archive, checked)
        ####
        pending.replace(destination)
    ####
    return destination
####
