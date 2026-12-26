"""Screen one-channel thermal bias models against signed mean traces."""

from __future__ import annotations

import json
from typing import Literal, NamedTuple
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, JsonValue, PositiveFloat, PositiveInt, TypeAdapter

from imu_error_model import AxisConfig, catalog
from imu_error_model.config import ProfileDocument
from imu_error_model.thermal import LinearThermalModel

if __package__:
    from .thermal_study import REFERENCE, ROOT, TARGETS, rms
else:
    from thermal_study import REFERENCE, ROOT, TARGETS, rms
####

EVIDENCE = ROOT / "research/evidence"
SI = {"°/s": np.pi / 180, "mg": 9.80665e-3, "mm/s²": 1e-3}


class Reading(NamedTuple):
    """Temperature and signed mean bias in the figure's original units."""

    temperature_c: int | float
    bias: float
####


class Bounds(NamedTuple):
    low: int
    high: int
####


class Terms(NamedTuple):
    """Coefficients of ΔT and ΔT² about the fixed reference temperature."""

    linear: float
    quadratic: float
####


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
####


class HalfStroke(Record):
    """Extraction tolerance in physical axis units."""

    x: PositiveFloat
    y: PositiveFloat
    units: Literal["axis units"]
####


class MeanPath(Record):
    mean: tuple[int, ...] = Field(alias="Mean", min_length=1)
####


class MeanSeries(Record):
    mean: tuple[Reading, ...] = Field(alias="Mean", min_length=2)
####


class BiasTrace(Record):
    """One source figure. Frame coordinates are left, top, right, bottom in PDF points."""

    half_stroke: HalfStroke
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    url: str
    pdf_page: PositiveInt
    figure: PositiveInt
    frame_pt: tuple[float, float, float, float]
    paths: MeanPath
    series: MeanSeries
    log_axes: Literal[False]
    axis_bounds_exponents: None
    axis_bounds: tuple[int | float, int | float, int | float, int | float]
    edition: str
    device: str
    temperature: str
    channel: Literal["Gyroscope", "Accelerometer"]
    x_unit: Literal["°C"]
    unit: Literal["°/s", "mg", "mm/s²"]
    sweep: Literal["Cold to hot", "Hot to cold"] | None
####


class LinearFit(Record):
    """Blocked RMS maps the fold count to prediction error in the original bias unit."""

    status: Literal["No consistent improvement", "Improvement below plot resolution", "Experimental"]
    reference_at_25: float
    domain_c: Bounds
    step_c: int
    slope: float
    coefficient_si: float
    baseline_rms: float
    blocked_rms: dict[str, float]
    worst_improvement: float
    curve: list[Reading]
####


class FoldScores(Record):
    """RMS errors and improvement over the better of the two simpler fits."""

    constant: float
    linear: float
    quadratic: float
    improvement: float
####


class QuadraticFit(Record):
    """Scores are indexed by temperature spacing and fold count, e.g. 5C_3fold."""

    coefficients: Terms
    coefficients_si: Terms
    curve: list[Reading]
    scores: dict[str, FoldScores]
    worst_improvement: float
    clears_stroke: bool
####


class SweepGap(Record):
    """Paired heating and cooling figures, with differences in the original bias unit."""

    figures: tuple[int, int]
    temperature_c: list[int]
    cooling_minus_warming: list[float]
    at_25: float
    minimum_possible_rms: float
    centered_minimum_rms: float
    reading_scale: float
####


class BiasStudy(Record):
    """Each document map associates a reviewed hardware ID with an inactive experiment."""

    trace: BiasTrace
    fit: LinearFit
    curvature: QuadraticFit
    devices: tuple[str, ...]
    documents: dict[str, ProfileDocument]
    quadratic_documents: dict[str, ProfileDocument]
    sweep_gap: SweepGap | None = None

    def export(self) -> dict[str, JsonValue]:
        """Flatten the source and fit fields for the existing JSON, omitting unpaired sweeps."""
        results = self.model_dump(mode="json", exclude={"trace", "sweep_gap"} if self.sweep_gap is None else {"trace"})
        return self.trace.model_dump(mode="json", by_alias=True) | results
    ####
####


def screen(row: BiasTrace) -> LinearFit:
    """Hold the 25 °C calibration point fixed in all temperature partitions."""
    unit = row.unit
    if (unit == "°/s") != (row.channel == "Gyroscope"):
        raise ValueError("Unsupported bias units or axes")
    ####
    x, y = np.array(row.series.mean).T
    if x[0] > x[-1]:
        x, y = x[::-1], y[::-1]
    ####
    low = -5 if row.device == "ADIS16470" else -20
    grid = np.arange(low, 61, 5)
    if not np.isfinite([x, y]).all() or not np.all(np.diff(x) > 0) or x[0] > grid[0] or x[-1] < grid[-1]:
        raise ValueError("Bias trace must cover the study interval without extrapolation")
    ####
    reference = float(np.interp(REFERENCE, x, y))
    t = grid[grid != REFERENCE]
    delta = t - REFERENCE
    b = np.interp(t, x, y) - reference
    slope = float(delta @ b / (delta @ delta))
    scores: dict[str, float] = {}
    for k in (3, 4, 5):
        errors = np.empty_like(b)
        for test in np.array_split(np.arange(len(t)), k):
            train = np.ones(len(t), dtype=bool)
            train[test] = False
            u = delta[train]
            errors[test] = b[test] - delta[test] * (u @ b[train] / (u @ u))
        ####
        scores[str(k)] = rms(errors)
    ####
    baseline = rms(b)
    improvement = baseline - max(scores.values())
    if improvement <= 0:
        status = "No consistent improvement"
    elif improvement <= row.half_stroke.y:
        status = "Improvement below plot resolution"
    else:
        status = "Experimental"
    ####
    coefficient = float(slope * SI[unit])
    # The reference is added back only for display in the source coordinates.
    axis = AxisConfig(thermal_bias_coefficient=coefficient, reference_temperature_celsius=REFERENCE)
    model = LinearThermalModel(axis)
    curve = [Reading(int(v), float(reference + np.asarray(model.evaluate(float(v)).bias_offset)[0] / SI[unit])) for v in grid]
    return LinearFit(
        status=status,
        reference_at_25=reference,
        domain_c=Bounds(low, 60),
        step_c=5,
        slope=slope,
        coefficient_si=coefficient,
        baseline_rms=baseline,
        blocked_rms=scores,
        worst_improvement=improvement,
        curve=curve,
    )
####


def experiment(
    name: str, row: BiasTrace, fit: LinearFit, *, quadratic: QuadraticFit | None = None
) -> ProfileDocument:
    """Build a separate inactive profile with only the screened thermal terms changed."""
    parent = catalog[name].resolve("nominal")
    if not any(row.url.split("#")[0] in map(str, s.archive_urls) for s in parent.metadata.sources):
        raise ValueError(f"Missing archived figure source for {name}")
    ####
    sensor = row.channel.lower()
    config = parent.config
    channels = {"accelerometer": config.accelerometer, "gyroscope": config.gyroscope}
    axis = channels[sensor]
    if (
        np.any(axis.thermal_bias_coefficient)
        or np.any(axis.thermal_bias_quadratic_coefficient)
        or axis.reference_temperature_celsius != REFERENCE
        or config.output_scale_accelerometer != 1
        or config.output_scale_gyroscope != 1
    ):
        raise ValueError(f"Review existing thermal parameters on {name}")
    ####
    linear, curvature_si = quadratic.coefficients_si if quadratic else Terms(fit.coefficient_si, 0.0)
    channels[sensor] = AxisConfig.model_validate(
        dict(axis.model_dump(), thermal_bias_coefficient=linear, thermal_bias_quadratic_coefficient=curvature_si)
    )
    meta = parent.metadata.model_dump()
    label = row.sweep or "Mean"
    low, high = fit.domain_c
    kind = "quadratic " if quadratic else ""
    meta.update(
        active=False,
        source_date="2026-12-25",
        revision=f"{parent.metadata.revision} + {kind}thermal bias v1 · {row.edition} Fig. {row.figure} · {label}",
        tags=[t for t in meta["tags"] if t != "white_noise_only"]
        + [
            "experimental",
            "thermal_bias",
            *(["quadratic_thermal_bias"] if quadratic else []),
            "nominal_parent",
            "assumed_common_xyz",
            "relative_to_25_c",
            f"minus{abs(low)}_to_plus{high}_c",
            label.lower().replace(" ", "_"),
        ],
    )
    return ProfileDocument.model_validate(
        dict(
            model_name=f"{name} experimental {kind}{sensor} bias change from 25 °C · {label} · {low} to +{high} °C",
            sample_period_s=parent.sample_period_s,
            metadata=meta,
            **channels,
        )
    )
####


def curvature(row: BiasTrace, fit: LinearFit) -> QuadraticFit:
    """Challenge both constant and linear bias with one additional degree of freedom."""
    x, y = np.asarray(sorted(row.series.mean), dtype=float).T
    low, high = fit.domain_c
    scores: dict[str, FoldScores] = {}
    coefficients: Terms | None = None
    for step in (5, 10):
        grid = np.unique(np.append(np.arange(low, high + 1, step), high))
        t = grid[grid != REFERENCE]
        u = t - REFERENCE
        response = np.interp(t, x, y) - fit.reference_at_25
        design = np.column_stack((u, u**2))
        if step == 5:
            coefficients = Terms(*np.linalg.lstsq(design, response, rcond=None)[0].tolist())
        ####
        for k in (3, 4, 5):
            residual = np.empty((2, len(t)))
            for test in np.array_split(np.arange(len(t)), k):
                train = np.ones(len(t), dtype=bool)
                train[test] = False
                for i in range(2):
                    terms = design[:, : i + 1]
                    params = np.linalg.lstsq(terms[train], response[train], rcond=None)[0]
                    residual[i, test] = response[test] - terms[test] @ params
                ####
            ####
            constant, line, quadratic = rms(response), rms(residual[0]), rms(residual[1])
            scores[f"{step}C_{k}fold"] = FoldScores(
                constant=constant, linear=line, quadratic=quadratic, improvement=min(constant, line) - quadratic
            )
        ####
    ####
    if coefficients is None:
        raise ValueError("Missing 5 °C fit")
    ####
    worst = min(s.improvement for s in scores.values())
    factor = SI[row.unit]
    a, b = [c * factor for c in coefficients]
    model = LinearThermalModel(
        AxisConfig(
            thermal_bias_coefficient=a, thermal_bias_quadratic_coefficient=b, reference_temperature_celsius=REFERENCE
        )
    )
    curve = [
        Reading(t, float(fit.reference_at_25 + np.asarray(model.evaluate(t).bias_offset)[0] / factor))
        for t, _ in fit.curve
    ]
    return QuadraticFit(
        coefficients=coefficients,
        coefficients_si=Terms(a, b),
        curve=curve,
        scores=scores,
        worst_improvement=worst,
        clears_stroke=worst > row.half_stroke.y,
    )
####


def sweep_gap(warm: BiasTrace, cool: BiasTrace) -> SweepGap:
    """Compare absolute means before each branch is anchored at its own reference."""
    if (warm.device, warm.channel, warm.unit, warm.edition, warm.sha256) != (
        cool.device, cool.channel, cool.unit, cool.edition, cool.sha256
    ):
        raise ValueError("Incompatible sweep pair")
    ####
    if (warm.sweep, cool.sweep) != ("Cold to hot", "Hot to cold"):
        raise ValueError("Expected heating followed by cooling")
    ####
    grid = np.arange(-20, 61, 5)
    traces = []
    for row in (warm, cool):
        x, y = np.asarray(sorted(row.series.mean), dtype=float).T
        if x[0] > grid[0] or x[-1] < grid[-1]:
            raise ValueError("Incomplete sweep coverage")
        ####
        traces.append(np.interp(grid, x, y))
    ####
    gap = traces[1] - traces[0]
    ref = float(gap[grid == REFERENCE].item())
    return SweepGap(
        figures=(warm.figure, cool.figure),
        temperature_c=grid.tolist(),
        cooling_minus_warming=gap.tolist(),
        at_25=ref,
        minimum_possible_rms=rms(gap) / 2,
        centered_minimum_rms=rms(gap - ref) / 2,
        reading_scale=warm.half_stroke.y + cool.half_stroke.y,
    )
####


def bias_studies() -> list[BiasStudy]:
    """Validate every trace first, then pair branches and screen the reviewed variants."""
    traces = TypeAdapter(list[BiasTrace]).validate_json((EVIDENCE / "data/bias_traces.json").read_bytes())
    studies: list[BiasStudy] = []
    for row in traces:
        names = TARGETS.get(row.device, (row.device,))
        fit = screen(row)
        challenge = curvature(row, fit)
        gap = None
        if row.sweep == "Cold to hot":
            (cool,) = [
                r for r in traces if r.device == row.device and r.channel == row.channel and r.sweep == "Hot to cold"
            ]
            gap = sweep_gap(row, cool)
        ####
        studies.append(BiasStudy(
            trace=row, fit=fit, curvature=challenge, devices=names, sweep_gap=gap,
            documents={name: experiment(name, row, fit) for name in names if fit.status == "Experimental"},
            quadratic_documents={
                name: experiment(name, row, fit, quadratic=challenge) for name in names if challenge.clears_stroke
            },
        ))
    ####
    return studies
####


if __name__ == "__main__":
    directory = ROOT / "artifacts"
    directory.mkdir(exist_ok=True)
    data = bias_studies()
    with ZipFile(directory / "bias-study.zip", "w", compression=ZIP_DEFLATED) as bundle:
        for record in data:
            suffix = (record.trace.sweep or "mean").lower().replace(" ", "-")
            for documents, ending in ((record.documents, ""), (record.quadratic_documents, "-quadratic")):
                for device, doc in documents.items():
                    bundle.writestr(
                        f"{device}-{record.trace.channel.lower()}-{suffix}{ending}.json",
                        json.dumps(doc.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
                    )
                ####
            ####
        ####
        bundle.writestr("bias-study.json", json.dumps([r.export() for r in data], ensure_ascii=False, indent=2) + "\n")
        bundle.write(EVIDENCE / "docs/bias.md", "bias.md")
    ####
####
