"""Round-trip contract for a single reviewed model, also used by the website."""

from hashlib import sha256
from math import isclose, sqrt
from typing import Literal, Self

from pydantic import Field, PositiveFloat, field_serializer, model_validator

from examples.studies.calibration import CalibrationRow
from imu_error_model import ImuConfig
from imu_catalog import Characterization
from imu_catalog.catalogs.discovery import PartNumber
from imu_error_model.config import ProfileSource
from imu_catalog.qualification import HorizonEvidence, ProfileReview
from imu_catalog.qualification.ledger import ChannelReview, Coverage
from imu_catalog.qualification.scenarios import RunScenario, ShortNoiseCase, StressCase
from imu_catalog.qualification.engineering import growth_comparison
from imu_catalog.qualification.usage import ChannelScope, SourceInputs

from .allan.capture.cells import WebLocation
from .index import Location, Sensor
from .intake import Digest, EvidenceObservation, SourceRecord, Text, Url
from .records import LongOption, Record, decode
from .software import check_binding
from .units import SI, UNITS, VARIANCES, xyz

Vector = tuple[float, float, float]


class Identity(Record):
    device: Text
    profile: Text
    family: Text
    manufacturer: str
    purpose: Text
    part_numbers: tuple[PartNumber, ...]
####


class ArchiveEdition(Record):
    """Checked retrieval status for a URL and exact edition. A receipt can cover only a prefix."""

    uses: str
    devices_or_editions: str
    url: Url
    sha256: Digest
    exact_archives: str
    rendered_matches: str
    unverified_capture: str | None
    search_only: str
    alternate_live: str | None
    content_archive: str | None = None
    origin_visit: str | None = None
    visit_date: str | None = None
    retrieval_exception: str | None
    archived_landing_pages: str
    verified_prefix_archive: str | None
    prefix_bytes: int | None = Field(gt=0)

    @model_validator(mode="after")
    def check_status(self) -> Self:
        check_binding(self.url, self.sha256, self.content_archive, self.origin_visit, self.visit_date)
        if bool(self.exact_archives or self.rendered_matches or self.origin_visit) == bool(self.retrieval_exception):
            raise ValueError("Expected a match or a recovery exception")
        ####
        if bool(self.verified_prefix_archive) != bool(self.prefix_bytes) or (
            self.prefix_bytes and not self.retrieval_exception
        ):
            raise ValueError("A partial source needs its own length, URL and exception")
        ####
        return self
    ####
####


class Edition(ArchiveEdition):
    """An archived edition linked to specific research or catalog uses."""

    uses: Text
    devices_or_editions: Text
####


class Sources(Record):
    references: tuple[ProfileSource, ...]
    documents: tuple[Edition, ...]
    other_device_research: tuple[Edition, ...]
####


class ParameterStudy(Record):
    """Context for the exact hardware, independent of any profile selection."""

    label: Text
    sources: dict[str, SourceRecord]
    observations: tuple[EvidenceObservation, ...]

    @model_validator(mode="after")
    def check_sources(self) -> Self:
        if {r.source_id for r in self.observations if r.source_id} != self.sources.keys():
            raise ValueError(f"Missing or unused sources for {self.label}")
        ####
        return self
    ####
####


class Evidence(Record):
    noise_input: Text
    input_device: str | None
    source_inputs: SourceInputs | None
    curves: dict[Sensor, Coverage]
    locations: tuple[Location, ...]
    contextual_studies: dict[str, ParameterStudy]
    calibration: tuple[CalibrationRow, ...]

    @field_serializer("calibration")
    def calibration_rows(self, rows: tuple[CalibrationRow, ...]) -> list[dict]:
        """Keep inapplicable sensitivity fields absent from legacy calibration downloads."""
        return [r.model_dump(exclude_none=True) for r in rows]
    ####
####


class Conversion(Record):
    """Source SI and selected SI are distinct. Stability is never an assigned coefficient."""

    quantity: Literal["White input", "Bias diffusion", "Reported stability"]
    field: str | None
    multiplier: float | None
    unit: Text
    source_si: Vector | None
    selected_si: Vector | None
    web: WebLocation | None

    def check_input(self, inputs: SourceInputs | None, expected_field: str, period_s: float) -> None:
        """Replay only the source statistic assigned to this sensor and quantity."""
        if (self.selected_si is None) != (self.quantity == "Reported stability"):
            raise ValueError("Incorrect stability assignment")
        ####
        if self.field is None:
            if self.source_si is not None or self.multiplier is not None or inputs:
                raise ValueError("Undocumented source conversion")
            ####
            return
        ####
        cells = [c for c in inputs.cells if c.field == self.field] if inputs else []
        if not cells or self.field != expected_field:
            raise ValueError("Invalid source conversion")
        ####
        if len({c.unit for c in cells}) != 1:
            raise ValueError("Mixed units within a source reading")
        ####
        unit = cells[0].unit
        dt = None
        if isinstance(self, VarianceConversion):
            dt = self.variance_period_s
            if dt != period_s or self.field not in VARIANCES or VARIANCES[self.field][:2] != (unit, self.unit):
                raise ValueError("Invalid discrete variance conversion")
            ####
        elif (unit not in SI[self.field] or UNITS[unit].unit != self.unit
              or SI[self.field][unit] != self.multiplier):
            raise ValueError("Invalid source conversion")
        ####
        expected = xyz(self.field, unit, [(c.axes, c.printed) for c in cells], variance_period_s=dt)
        if self.selected_si and not all(
            isclose(a, b, rel_tol=1e-7) for a, b in zip(self.selected_si, expected, strict=True)
        ):
            raise ValueError("Selected input disagrees with the reviewed reading")
        ####
        if expected != self.source_si:
            raise ValueError("Converted values differ from the original cells")
        ####
    ####
####


class VarianceConversion(Conversion):
    """White input uses √(variance × Δt). Bias diffusion uses √(variance / Δt), both in SI."""

    field: Literal["gyro_density", "accel_density", "gyro_k", "accel_k"]
    variance_period_s: PositiveFloat
    multiplier: None
####


OptionRole = Literal["short_noise_case", "run_scenario", "stress_case", "growth_case", "walk_case"]


def _role(case: RunScenario) -> OptionRole:
    if isinstance(case, StressCase):
        return "stress_case"
    ####
    if case.kind == "walk_stress":
        return "walk_case"
    ####
    if case.kind in {"slow_walk", "family_stress", "drift_stress"}:
        return "growth_case"
    ####
    return "run_scenario"
####


class Comparison(Record):
    decision: Text
    reason: Text
    use: Text
    restriction: str
    condition: str | None
    horizon: HorizonEvidence
    gyro: ChannelReview
    accel: ChannelReview
    long_option: LongOption
    opt_in: dict[OptionRole, ShortNoiseCase | StressCase | RunScenario]

    def growth_roles(self) -> tuple[OptionRole, ...]:
        """Single runnable alternatives covering all six axes and all five duration checkpoints."""
        return tuple(
            role for role, case in self.opt_in.items()
            if isinstance(case, RunScenario) and growth_comparison(case)
        )
    ####
####


class Model(Record):
    profile: Text
    sample_period_s: PositiveFloat
    requires_seed: bool
    draw_seed: int | None
    draw_basis: str | None
    parameter_distribution: Characterization | None
    channels: dict[Sensor, ChannelScope]
    config_sha256: Digest
    config: ImuConfig

    @model_validator(mode="after")
    def check_model(self) -> Self:
        if self.config_sha256 != sha256(self.config.model_dump_json().encode()).hexdigest():
            raise ValueError("Configuration differs from the reviewed model")
        ####
        if any(
            self.requires_seed != (v is not None)
            for v in (self.draw_seed, self.draw_basis, self.parameter_distribution)
        ):
            raise ValueError("Incomplete or unexpected draw metadata")
        ####
        if (
            self.parameter_distribution
            and self.draw_seed is not None
            and self.parameter_distribution.sample(self.draw_seed) != self.config
        ):
            raise ValueError("Parameter draw does not reproduce the model")
        ####
        return self
    ####
####


class ModelQualification(Record):
    """The same input and output contract for each hardware grade, donor case and reference."""

    schema_version: Literal[2] = 2
    identity: Identity
    sources: Sources
    evidence: Evidence
    normalization: dict[Sensor, tuple[VarianceConversion | Conversion, ...]]
    comparison: Comparison
    model: Model

    @classmethod
    def load(cls, text: str | bytes) -> Self:
        """Validate an exported JSON document without network access or a PDF cache."""
        return cls.model_validate(decode(text))
    ####


    @property
    def draw_seed(self) -> int | None:
        return self.model.draw_seed
    ####


    @model_validator(mode="after")
    def check_product(self) -> Self:
        identity, model, comparison = self.identity, self.model, self.comparison
        if identity.profile != model.profile:
            raise ValueError("Different profile and configuration")
        ####
        # Reuse the ledger's paired-channel fit and disposition rules on import.
        ProfileReview.model_validate(
            dict(
                device=identity.device,
                profile=model.profile,
                config_sha256=model.config_sha256,
                sample_period_s=model.sample_period_s,
                draw_seed=model.draw_seed,
                noise_input=self.evidence.noise_input,
                source_device=self.evidence.input_device,
                gyro=comparison.gyro,
                accel=comparison.accel,
                decision=comparison.decision,
                reason=comparison.reason,
            )
        )
        if comparison.horizon.physical_run_limit_s is not None:
            raise ValueError("No independently validated elapsed duration in this review")
        ####
        if comparison.decision != "reference" and not self.sources.references:
            raise ValueError("Hardware requires citations")
        ####
        for role, case in comparison.opt_in.items():
            if case.device != identity.device or case.document.metadata.active:
                raise ValueError("An alternative must be inactive and for the selected hardware")
            ####
            if isinstance(case, ShortNoiseCase):
                if role != "short_noise_case" or identity.profile != "nominal":
                    raise ValueError("Unexpected short-noise comparison")
                ####
            elif (
                role != _role(case)
                or case.document.sample_period_s != model.sample_period_s
                or case.profile != identity.profile
                or case.base_sha256 != model.config_sha256
            ):
                raise ValueError("Alternative belongs to a different selection")
            ####
        ####
        needs_growth = identity.profile == "nominal" or (identity.family, identity.profile) in {
            ("hg1120", "full_temperature"), ("hg1930", "standard"), ("hg4930", "ten_year"),
        }
        if needs_growth and comparison.decision != "reference" and len(comparison.growth_roles()) != 1:
            raise ValueError(f"{identity.device} needs one six-axis growth comparison through 24 h")
        ####
        inputs = self.evidence.source_inputs
        if inputs and (
            inputs.source_device != self.evidence.input_device
            or inputs.component_proxy != (self.evidence.noise_input == "component_proxy")
            or (not inputs.component_proxy and inputs.source_device != identity.device)
            or (inputs.url.split("#")[0], inputs.sha256) not in {(s.url, s.sha256) for s in self.sources.documents}
        ):
            raise ValueError("Noise readings lack a matching source edition")
        ####
        for keys in (self.normalization, model.channels, self.evidence.curves):
            if set(keys) != {"gyro", "accel"}:
                raise ValueError("Missing sensor channel")
            ####
        ####
        for sensor, readings in self.normalization.items():
            channel = getattr(comparison, sensor)
            if channel.coverage != self.evidence.curves[sensor]:
                raise ValueError("Inconsistent curve coverage")
            ####
            fields = {item.quantity: item for item in readings}
            if len(fields) != len(readings) or "White input" not in fields:
                raise ValueError("Missing or repeated input")
            ####
            white = fields["White input"]
            if ("Reported stability" in fields) != (model.channels[sensor].stability is not None):
                raise ValueError("Missing or unexpected stability reference")
            ####
            axis = model.config.gyroscope if sensor == "gyro" else model.config.accelerometer
            matrix = axis.noise_covariance
            density = (
                (axis.white_noise_density,) * 3
                if matrix is None
                else tuple(sqrt(max(0.0, matrix[i][i])) for i in range(3))
            )
            if model.channels[sensor].density_si != density:
                raise ValueError("White input differs from the executable model")
            ####
            drive = axis.bias_random_walk_density
            diffusion = fields.get("Bias diffusion")
            if isinstance(drive, (int, float)):
                drive = (drive, drive, drive)
            ####
            if (diffusion.selected_si if diffusion else None) != (tuple(drive) if any(drive) else None):
                raise ValueError("Bias diffusion differs from the executable model")
            ####
            walk = "arw" if sensor == "gyro" else "vrw"
            expected_fields = {
                "White input": walk if self.evidence.noise_input == "walk" else sensor + "_density",
                "Bias diffusion": sensor + "_k",
                "Reported stability": sensor + "_stability",
            }
            if white.selected_si != model.channels[sensor].density_si or bool(inputs) != bool(white.source_si):
                raise ValueError("Inconsistent white input")
            ####
            for item in readings:
                item.check_input(inputs, expected_fields[item.quantity], model.sample_period_s)
            ####
        ####
        return self
    ####
####
