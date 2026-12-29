"""Read published simulation choices independently of physical characterizations.

Use --sources with the recovered cache or the three PDFs listed in DOCUMENTS.
The offline catalog and sensitivity calculations need only the reviewed cells.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final, Literal, Self, TypeAlias

from pydantic import Field, NonNegativeFloat, PositiveInt, TypeAdapter, model_validator

from imu_error_model import AxisConfig, LoadedProfile
from imu_catalog import catalog
from research import captures
from research.allan.models.run_scenarios import check_technology
from research.records import Record
from research.recovery import verified_path

__all__ = [
    "BRODY", "Cell", "DOCUMENTS", "Document", "FLARE", "Inputs", "NAVLAB", "PATH", "extract", "hg9900_timing",
    "load", "rows",
]

PATH: Final = Path(__file__).parents[1] / "data/simulation_inputs.json"
BRODY: Final = "Brody"
FLARE: Final = "Sequeira"
NAVLAB: Final = "Kjørsvik"
_Box: TypeAlias = tuple[float, float, float, float]
_Crop: TypeAlias = tuple[int, int, int, int]
_Word: TypeAlias = tuple[float, float, float, float, str, int, int, int]


class Document(Record):
    """One pinned publication, including where its hypotheses apply."""

    title: str = Field(min_length=1, description="Title on the paper.")
    edition: str = Field(min_length=1, description="Author and revision used for recovery.")
    url: str = Field(pattern=r"^https://", description="Publisher PDF without a page fragment.")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$", description="Digest of the entire original.")
    file: str = Field(pattern=r"^[^/]+[.]pdf$", description="Local source filename.")
    role: str = Field(min_length=1, description="Use restrictions and known transfers.")
    identities: tuple[str, ...] = Field(min_length=1, description="Affected devices or families.")
####


DOCUMENTS: Final[Mapping[str, Document]] = MappingProxyType({
    BRODY: Document(
        title="Sources of Error in GPS-Denied Odometry",
        edition="Brody et al., ARL-TR-9798, September 2023",
        url="https://arl.devcom.army.mil/wp-content/uploads/sites/3/ARL-TR-9798.pdf",
        sha256="310e72823d6a7cf4233f7a4f948243464b6192365d3827c8f6cfa9e5d9220c17",
        file="arl.pdf",
        role=(
            "Exemplar models. The authors selected a common time constant based on a one-hour simulation. No "
            "measured autocorrelation or Allan figure. Use only the HG9900 timing hypothesis."
        ),
        identities=("hg9900", "hg1930", "bmi088"),
    ),
    FLARE: Document(
        title=(
            "Flight Tested Results & Performance Analysis of a Machine Learning Software-Enhanced Inertial "
            "Navigation System"
        ),
        edition="Sequeira et al., Flare Bright white paper 2023, updated PDF",
        url="https://www.flarebright.com/wp-content/uploads/2024/12/GPS-FreeCapabilityAssessment_UPDATED.pdf",
        sha256="a9bc00e95a1fe50a252b987d891e642e04d5b625a58d096d62a2a7900937c1f7",
        file="flare.pdf",
        role=(
            "Virtual IMUs. A constant bias is drawn per flight. ICM20948 settings use in-house tests. No "
            "primary stationary characterization. The HG1700 suffix and Pulse generation are unidentified. "
            "HG9900 entries with # are copied from HG1700. None of these rows sets a profile."
        ),
        identities=("icm_20948", "hg1700", "sbg_pulse", "hg9900"),
    ),
    NAVLAB: Document(
        title="Tightly Coupled Precise Point Positioning and Inertial Navigation Systems",
        edition="Kjørsvik et al., EuroCOW 2010, Table 1",
        url="https://www.isprs.org/proceedings/XXXVIII/Eurocow2010/euroCOW2010_files/papers/22.pdf",
        sha256="2a67feac16a7752eae7fed69a79f9449da3bedd06d1a3a110e9dac13ecc0d7c0",
        file="terrapos.pdf",
        role=(
            "Experience-based processing inputs. The HG9900 supplies the reference trajectory in case B. Only "
            "the two correlation times enter a sensitivity comparison. No stationary drift measurement."
        ),
        identities=("hg9900",),
    ),
})


def _number(token: str) -> float:
    """Recover the numeric part of a printed word, preserving the original token separately."""
    return float(token.partition("◦")[0].strip("[]*,#"))
####


def _role(study: str, table: int | None, hardware: str, token: str) -> str:
    """Preserve the source's distinction between borrowed and chosen settings."""
    if study == NAVLAB:
        return "processing assumption"
    ####
    if table is None:
        return "prior model cited in discussion"
    ####
    if study == FLARE:
        if token.endswith("#"):
            return "copied from HG1700"
        ####
        if hardware == "ICM20948":
            return "in-house basis for simulation"
        ####
    ####
    return "simulation input"
####


class Cell(Record):
    """A located scalar in the source's own units, including zero and reference marks."""

    study: str = Field(description="Document key in the reviewed source register.")
    pdf_page: PositiveInt = Field(description="One-based page in the pinned PDF.")
    table: PositiveInt | None = Field(description="Printed number, absent for prose.")
    hardware: str = Field(min_length=1, description="Hardware label as printed.")
    field: str = Field(min_length=1, description="Quantity or setting represented by this cell.")
    component: PositiveInt | None = Field(description="One-based vector position, absent for a scalar.")
    unit: str = Field(min_length=1, description="Units before conversion.")
    token: str = Field(min_length=1, description="Exact word, including punctuation.")
    value: NonNegativeFloat = Field(description="Numeric portion of the token in the source units.")
    role: str = Field(description="How this number entered the source model.")
    box_pt: _Box = Field(description="Word bounds in points from the upper left.")
    crop_pt: _Crop = Field(description="Row or column selection in the same page coordinates.")

    @model_validator(mode="after")
    def check(self) -> Self:
        """Reject altered tokens, incorrect transfers and misplaced source coordinates."""
        if self.study not in DOCUMENTS or _number(self.token) != self.value:
            raise ValueError("Unknown publication or changed numeric token")
        ####
        if self.role != _role(self.study, self.table, self.hardware, self.token):
            raise ValueError("Inconsistent source role")
        ####
        x, y, right, bottom = self.box_pt
        x0, y0, x1, y1 = self.crop_pt
        if not (0 <= x0 <= x < right <= x1 and 0 <= y0 <= y < bottom <= y1):
            raise ValueError("Word outside the recorded crop")
        ####
        if self.field.endswith("correlation time") and (self.unit != "s" or self.value <= 0):
            raise ValueError("Correlation time must be positive in seconds")
        ####
        return self
    ####

    @property
    def url(self) -> str:
        """Link directly to the recorded page."""
        return f"{DOCUMENTS[self.study].url}#page={self.pdf_page}"
    ####
####


class Inputs(Record):
    """Published model settings kept separate from measured hardware inputs."""

    schema_version: Literal[1] = Field(description="Capture format version.")
    sources: Mapping[str, Document] = Field(description="Pinned studies keyed by citation name.")
    cells: tuple[Cell, ...] = Field(min_length=1, description="Located settings in extraction order.")
    coordinates: str = Field(description="PDF coordinate convention.")
    scope: str = Field(description="Interpretation of the extracted values.")

    @model_validator(mode="after")
    def check(self) -> Self:
        """Require one reviewable origin per quantity and vector position."""
        if self.sources != DOCUMENTS or {cell.study for cell in self.cells} != DOCUMENTS.keys():
            raise ValueError("Unrecognized or missing secondary study editions")
        ####
        keys = {(c.study, c.hardware, c.field, c.component) for c in self.cells}
        if len(keys) != len(self.cells):
            raise ValueError("Duplicate external setting")
        ####
        return self
    ####

    def timing(self, study: str, quantity: str) -> float:
        """Read one scalar HG9900 timing in seconds from the requested source."""
        for cell in self.cells:
            if (cell.study == study and cell.hardware == "HG9900" and cell.component is None
                    and cell.field == quantity + " correlation time"):
                return cell.value
            ####
        ####
        raise ValueError(f"Missing {study} HG9900 {quantity} correlation time")
    ####
####


def load() -> Inputs:
    """Validate the complete offline register before using any of its assumptions."""
    return Inputs.model_validate(captures.read(PATH))
####


def extract(directory: Path) -> Inputs:
    """Extract published inputs from the verified editions in document and table order."""
    # PyMuPDF is optional and used only when replaying original PDFs.
    import pymupdf

    words_reader = TypeAdapter(list[_Word])
    cells: list[Cell] = []

    def append(book: str, page: int, table: int | None, crop: _Crop, hardware: str, field: str,
               unit: str, word: _Word, component: int | None = None) -> None:
        """Keep the original word and its location alongside the interpreted number."""
        token = word[4]
        cells.append(Cell(
            study=book, pdf_page=page, table=table, hardware=hardware, field=field, component=component,
            unit=unit, token=token, value=_number(token), role=_role(book, table, hardware, token),
            box_pt=(round(word[0], 4), round(word[1], 4), round(word[2], 4), round(word[3], 4)), crop_pt=crop,
        ))
    ####

    for study, entry in DOCUMENTS.items():
        with pymupdf.open(verified_path(directory / entry.file, entry.sha256)) as doc:
            if study == BRODY:
                crop = (110, 530, 530, 665)
                words = words_reader.validate_python(doc[16].get_text("words", clip=crop))
                for key, top in [("Scorpion", 590), ("GNSS-INS-SIM", 607)]:
                    value, = (w for w in words if abs(w[1]-top) < 1 and w[4].isdigit())
                    append(study, 17, None, crop, "HG9900", key+" correlation time", "s", value)
                ####
                for table, ys, sensor, rate, density in [
                    (2, (171, 182, 194), "accel", "m/s²", "m/s^(3/2)"),
                    (3, (289, 301, 313), "gyro", "°/s", "°/√s"),
                ]:
                    crop = (145, min(ys)-3, 470, max(ys)+14)
                    words = words_reader.validate_python(doc[17].get_text("words", clip=crop))
                    for hardware, y in zip(("HG9900", "HG1930", "BMI088"), ys, strict=True):
                        row = sorted((w for w in words if abs(w[1]-y)<1), key=lambda w: w[0])
                        length = 7 if (sensor, hardware) == ("gyro", "HG1930") else 5
                        if len(row) != length or row[1][4] != hardware:
                            raise ValueError(f"Recheck table {table} {hardware}")
                        ####
                        for i, (term, unit) in enumerate([("bias std", rate), ("correlation time", "s")]):
                            append(study, 18, table, crop, hardware, sensor+" "+term, unit, row[i+2])
                        ####
                        # Keep vector order without inferring body-axis names from the brackets.
                        for j, word in enumerate(row[4:], 1):
                            append(study, 18, table, crop, hardware, sensor+" white", density, word,
                                   j if length == 7 else None)
                        ####
                    ####
                ####
            elif study == FLARE:
                crop = (49, 366, 564, 452)
                words = words_reader.validate_python(doc[3].get_text("words", clip=crop))
                fields = [("gyro bias", "°/h"), ("ARW", "°/√h"), ("gyro bandwidth", "Hz"),
                          ("accel bias", "mG"), ("VRW", "m/s/√h"), ("accel bandwidth", "Hz"),
                          ("frequency", "Hz")]
                for hardware, y in [("ICM20948", 372), ("HG1700", 399), ("SBG Pulse-40", 426), ("HG9900", 439)]:
                    row = sorted((w for w in words if abs(w[1]-y) < 1), key=lambda w: w[0])
                    if " ".join(w[4] for w in row[:-8]) != hardware:
                        raise ValueError(f"Recheck the Flare Bright row for {hardware}")
                    ####
                    for (term, unit), word in zip(fields, row[-7:], strict=True):
                        append(study, 4, 1, crop, hardware, term, unit, word)
                    ####
                ####
            elif study == NAVLAB:
                page = doc[2]
                if "HG9900" not in page.get_text(clip=(222, 205, 288, 280)):
                    raise ValueError("Check the HG9900 column heading")
                ####
                crop = (222, 284, 288, 410)
                fields = (
                    ("ARW", "°/√h"), ("gyro bias repeatability", "°/h"), ("gyro bias variation", "°/h"),
                    ("gyro correlation time", "s"), ("gyro scale factor repeatability", "ppm"),
                    ("accel white", "µg/√Hz"), ("accel bias repeatability", "µg"), ("accel bias variation", "µg"),
                    ("accel correlation time", "s"), ("accel scale factor repeatability", "ppm"),
                )
                column = sorted((w for w in words_reader.validate_python(page.get_text("words", clip=crop)) if w[4][0].isdigit()),
                                key=lambda w: w[1])
                for (field, unit), word in zip(fields, column, strict=True):
                    append(study, 3, 1, crop, "HG9900", field, unit, word)
                ####
            ####
        ####
    ####

    return Inputs(
        schema_version=1, sources=DOCUMENTS, cells=tuple(cells),
        coordinates="PDF points from upper left. Pages start at one. Row crops exclude headers.",
        scope="External simulation decisions. Keep distinct from manufacturer inputs and observed data.",
    )
####


def rows() -> Iterator[dict[str, object]]:
    """Yield CSV fields with original units, verbatim tokens and page links in capture order."""
    for cell in load().cells:
        row: dict[str, object] = cell.model_dump(mode="json")
        row.update(url=cell.url, sha256=DOCUMENTS[cell.study].sha256)
        yield row
    ####
####


def hg9900_timing(device: str, profile: LoadedProfile, *, study: str = BRODY) -> dict[str, AxisConfig]:
    """Return gyroscope and accelerometer configurations with only the named study's timing.

    Both keys are required. Each retains the nominal HG9900 amplitudes and sample grid.
    """
    if device != "hg9900" or profile != catalog["hg9900"].resolve():
        raise ValueError("Timing comparison requires the reviewed nominal HG9900")
    ####
    check_technology("hg9900", profile.metadata.tags)
    if study not in (BRODY, NAVLAB):
        raise ValueError("No reviewed HG9900 timing comparison in this study")
    ####
    inputs = load()
    assumed = inputs.timing(BRODY, "Scorpion")
    target = inputs.timing(BRODY, "GNSS-INS-SIM")
    result = {}
    for name, channel, base in (("gyroscope", "gyro", profile.config.gyroscope),
                                ("accelerometer", "accel", profile.config.accelerometer)):
        time = inputs.timing(study, channel)
        if (base.bias_correlation_time != assumed or time == assumed or (study == BRODY and time != target)):
            raise ValueError("Recheck the HG9900 correlation times")
        ####
        # The capture enforces positive seconds. No process or amplitude changes here.
        result[name] = base.model_copy(update={"bias_correlation_time": time})
    ####
    return result
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write and not args.sources:
        parser.error("Use exact publications to save inputs")
    ####
    if args.sources:
        captured = extract(args.sources)
        if args.write:
            captures.propose(PATH, captured.model_dump(mode="json"))
        elif captured != load():
            raise ValueError("Study table or page positions changed")
        ####
    else:
        captured = load()
    ####
    print(len(captured.cells), "model inputs or cited timings. No fitted hardware values.")
####
