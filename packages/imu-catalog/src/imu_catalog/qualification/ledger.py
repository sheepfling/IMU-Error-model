"""Offline first-pass review of catalog Allan evidence. No network or fitting dependencies."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest, sha256
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal, Self, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, model_validator

from imu_error_model.config import ProfileSource
from ..catalogs import Catalog, catalog
from .comparison import FigureComparison, RepeatedStudy
from .usage import ProfileScope, profile_scope

if TYPE_CHECKING:
    from . import HorizonEvidence
####


Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Sensor = Literal["gyro", "accel"]
Coverage = Literal["figure", "provisional", "separate_study", "no_curve", "reference"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
####


class AllanCurve(Record):
    """Additive model deviation in rad/s or m/s². XYZ denotes one common prediction."""

    tau_s: tuple[PositiveFloat, ...]
    axes: tuple[Literal["X", "Y", "Z", "XYZ", "unspecified"], ...]
    adev_si: tuple[tuple[NonNegativeFloat, ...], ...]

    @model_validator(mode="after")
    def aligned(self) -> Self:
        if len(self.tau_s) < 2 or any(a >= b for a, b in zip(self.tau_s, self.tau_s[1:])):
            raise ValueError("Averaging times must increase")
        ####
        if self.axes not in (("XYZ",), ("unspecified",), ("X", "Y", "Z")):
            raise ValueError("Expected common XYZ, separate X/Y/Z or one unassigned axis")
        ####
        if len(self.adev_si) != len(self.axes) or any(len(y) != len(self.tau_s) for y in self.adev_si):
            raise ValueError("Each curve needs one deviation per averaging time")
        ####
        return self
    ####

    def deviation(self, axis: str) -> tuple[float, ...]:
        """Never substitute an unassigned reading for a specific physical axis."""
        if axis not in ("X", "Y", "Z", "unspecified"):
            raise ValueError("Use X, Y, Z or unspecified")
        ####
        key = "XYZ" if self.axes == ("XYZ",) and axis != "unspecified" else axis
        return self.adev_si[self.axes.index(key)]
    ####

    def variance(self, axis: str) -> tuple[float, ...]:
        """Allan variance in squared SI units, derived from the saved deviation."""
        return tuple(x * x for x in self.deviation(axis))
    ####
####


class ParameterChange(Record):
    """One proposed bias-process edit in the original AxisConfig field units."""

    field: Literal[
        "bias_std",
        "bias_correlation_time",
        "bias_random_walk_density",
        "flicker_bias_std",
        "flicker_components",
        "flicker_min_correlation_time",
        "flicker_max_correlation_time",
    ]
    before: NonNegativeFloat | None
    after: NonNegativeFloat | None
####


class FitReview(Record):
    """Candidate on the original training and validation grid, including withheld fits.

    White noise stays fixed. F replaces the old slow terms with 16 flicker components
    from 1 to 10,000 s. FR also adds independent bias diffusion. The driving density
    has units of rate or acceleration per square root second. Errors are log10 RMS.
    """

    source_sha256: Digest
    model: Literal["F", "FR"]
    flicker_target_si: PositiveFloat
    bias_walk_density_si: PositiveFloat | None
    changes: tuple[ParameterChange, ...]
    candidate: AllanCurve
    training_log_rms: NonNegativeFloat
    baseline_test_log_rms: NonNegativeFloat
    test_log_rms: NonNegativeFloat
    prefix_tail_log_rms: NonNegativeFloat
    failures: tuple[str, ...]

    @model_validator(mode="after")
    def check_model(self) -> Self:
        if (self.model == "FR") != (self.bias_walk_density_si is not None):
            raise ValueError("Bias diffusion is present for FR only")
        ####
        if not self.changes or len({c.field for c in self.changes}) != len(self.changes):
            raise ValueError("Missing or duplicate parameter changes")
        ####
        return self
    ####

    @property
    def training_s(self) -> tuple[float, ...]:
        return self.candidate.tau_s[::2]
    ####

    @property
    def validation_s(self) -> tuple[float, ...]:
        return self.candidate.tau_s[1::2]
    ####

    @property
    def tail_s(self) -> tuple[float, ...]:
        """A separate prefix refit predicts these times."""
        times = self.candidate.tau_s
        return times[int(0.75 * len(times)) :]
    ####
####


class ChannelReview(Record):
    coverage: Coverage
    projection: AllanCurve
    fit: FitReview | None
####


class ProfileReview(Record):
    """One offering. Any retained alternative remains experimental and opt in."""

    device: str
    profile: str
    config_sha256: Digest
    sample_period_s: PositiveFloat
    draw_seed: int | None
    noise_input: str
    source_device: str | None
    gyro: ChannelReview
    accel: ChannelReview
    decision: Literal[
        "experimental", "withheld", "comparison_only", "reported_fit", "inputs_only", "proxy", "assumption", "reference"
    ]
    reason: Annotated[str, Field(min_length=1)]

    @model_validator(mode="after")
    def check_pair(self) -> Self:
        if self.gyro.projection.tau_s != self.accel.projection.tau_s:
            raise ValueError("Inconsistent projection times")
        ####
        fits = [c.fit for c in (self.gyro, self.accel) if c.fit]
        if fits:
            if (
                self.profile != "nominal"
                or len(fits) != 2
                or any(c.coverage != "figure" for c in (self.gyro, self.accel))
            ):
                raise ValueError("Only a pair of nominal primary figures can support this screen")
            ####
            expected = "withheld" if any(f.failures for f in fits) else "experimental"
            if self.decision != expected:
                raise ValueError("Decision conflicts with the paired fit screen")
            ####
        elif self.decision in ("experimental", "withheld"):
            raise ValueError("Missing fit record")
        ####
        return self
    ####
####


class ArchiveCapture(Record):
    url: Annotated[str, Field(pattern=r"^https?://web\.archive\.org/web/\d{14}(?:id_)?/https?://")]
    sha256: Digest
    edition: str
    warning: str
    rendered_match_for: Digest | None = None
####


@dataclass(frozen=True)
class EvidenceSource:
    """The live source and only those archived copies with the identical recorded digest."""

    url: str
    sha256: str | None
    captures: tuple[ArchiveCapture, ...]
    rendered_matches: tuple[ArchiveCapture, ...]

    @property
    def history_url(self) -> str:
        """Discovery only. A calendar link does not establish that a copy exists."""
        return "https://web.archive.org/web/*/" + self.url.split("#")[0]
    ####

    def matches(self, path: str | Path) -> bool:
        """Confirm a retrieved file before digitization. Unpinned sources never pass."""
        if self.sha256 is None:
            return False
        ####
        with Path(path).open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest() == self.sha256
        ####
    ####
####


class EvidenceLedger(Record):
    """Versioned review index. A documented decision carries no run-duration guarantee."""

    schema_version: Literal[1]
    inputs: dict[str, Digest]
    captures: tuple[ArchiveCapture, ...]
    reviews: tuple[ProfileReview, ...]

    @model_validator(mode="after")
    def unique(self) -> Self:
        if not self.reviews or len({(r.device, r.profile) for r in self.reviews}) != len(self.reviews):
            raise ValueError("Expected one decision per device and profile")
        ####
        if len({c.url for c in self.captures}) != len(self.captures):
            raise ValueError("Ambiguous archive capture")
        ####
        return self
    ####

    def review(self, device: str, profile: str = "nominal") -> ProfileReview:
        """Look up an exact, canonical offering in this snapshot."""
        for r in self.reviews:
            if (r.device, r.profile) == (device, profile):
                return r
            ####
        ####
        raise KeyError(f"Unreviewed offering {device}/{profile}")
    ####

    def source(self, url: str, digest: str | None) -> EvidenceSource:
        return EvidenceSource(
            url,
            digest,
            tuple(c for c in self.captures if c.sha256 == digest),
            tuple(c for c in self.captures if digest and c.rendered_match_for == digest),
        )
    ####
####


@dataclass(frozen=True)
class ChannelEvidence:
    """A traceable join of the reviewed offering, printed readings, model and decision."""

    review: ProfileReview
    sensor: Sensor
    scope: ProfileScope
    horizon: "HorizonEvidence"
    figure: FigureComparison | None
    repeats: tuple[RepeatedStudy, ...]
    input_source: EvidenceSource | None
    figure_source: EvidenceSource | None
    repeat_sources: tuple[EvidenceSource, ...]
    condition_sources: tuple[EvidenceSource, ...]
    profile_sources: tuple[ProfileSource, ...]

    @property
    def channel(self) -> ChannelReview:
        return self.review.gyro if self.sensor == "gyro" else self.review.accel
    ####

    @property
    def fit(self) -> FitReview | None:
        return self.channel.fit
    ####

    @property
    def unit(self) -> str:
        return "rad/s" if self.sensor == "gyro" else "m/s²"
    ####
####


@lru_cache(maxsize=1)
def _packaged() -> EvidenceLedger:
    root = files("imu_catalog.qualification")
    ledger = EvidenceLedger.model_validate_json(root.joinpath("ledger.json").read_bytes())
    for name in ("figures.json", "conditions.json", "source_cells.json"):
        if sha256(root.joinpath(name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != ledger.inputs.get(name):
            raise ValueError(f"Stale evidence ledger for {name}")
        ####
    ####
    return ledger
####


def load_ledger(path: str | Path | None = None) -> EvidenceLedger:
    """Open the installed snapshot or validate a standalone version-1 ledger."""
    return _packaged() if path is None else EvidenceLedger.model_validate_json(Path(path).read_bytes())
####


def load_evidence(
    device: str, profile: str = "nominal", *, sensor: Sensor = "gyro", index: Catalog = catalog
) -> ChannelEvidence:
    """Load one reviewed catalog offering. Inspect its optional experimental candidate via fit.

    Stochastic offerings use the recorded review draw. A plugin replacement cannot
    inherit the original device's review by reusing its identifier.
    """
    from . import figure_comparison, horizon_evidence, repeated_studies

    if sensor not in ("gyro", "accel"):
        raise ValueError("Unknown sensor")
    ####
    selected = index[device]
    name = selected.name
    if name not in catalog or selected != catalog[name]:
        raise KeyError(f"Unreviewed device {name}")
    ####
    ledger = load_ledger()
    review = ledger.review(name, profile)
    loaded = selected.resolve(profile, seed=review.draw_seed)
    if (
        loaded.sample_period_s != review.sample_period_s
        or sha256(loaded.config.model_dump_json().encode()).hexdigest() != review.config_sha256
    ):
        raise ValueError(f"Stale evidence for {name}/{profile}")
    ####
    scope = profile_scope(name, profile, seed=review.draw_seed, index=index)
    src = scope.source_inputs
    fig = figure_comparison(name, profile, sensor=sensor, index=index)
    repeats = tuple(r for r in repeated_studies(name, profile, index=index) if r.sensor == sensor)
    horizon = horizon_evidence(name, profile, index=index)
    return ChannelEvidence(
        review,
        sensor,
        scope,
        horizon,
        fig,
        repeats,
        ledger.source(src.url, src.sha256) if src else None,
        ledger.source(fig.url, fig.source_sha256) if fig else None,
        tuple(ledger.source(r.url, r.source_sha256) for r in repeats),
        tuple(ledger.source(c.url, c.source_sha256) for c in horizon.conditions),
        tuple(loaded.metadata.sources),
    )
####
