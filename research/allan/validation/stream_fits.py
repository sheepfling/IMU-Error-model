"""Test whether early portions of deposited Allan curves predict their later shape.

Each fit sees one trace only. This is a diagnostic for this recording, not
a qualification of a chip, suffix, camera or navigation system.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256
from statistics import median

import numpy as np

from imu_catalog.qualification.analytical import prediction
from research.allan.capture.field_records import FieldData, Stream
from research.run_export import CsvRow
from research.allan.models.growth import MODELS
from .field import CPT7, trials
from .forecast import Errors, Estimate, Fit, Point
from .holdout import arrays, errors, fit, sufficient


__all__ = ["StreamForecast", "StreamSummary", "forecast_streams", "summary"]


@dataclass(frozen=True, slots=True, kw_only=True)
class StreamForecast:
    """One deposited stream and one axis. Only early fits have a training window."""

    source: Stream
    sensor: str
    axis: str
    method: str
    metrics: Errors
    last_prediction_over_observed: float
    device: str | None = None
    config_sha256: str | None = None
    estimate: Estimate | None = None
    terms: str | None = None
    train_before_s: float | None = None
    train_count: int | None = None
    train_last_s: float | None = None
    train_rms_decades: float | None = None
    correlation_at_edge: bool | None = None

    def __post_init__(self) -> None:
        if self.axis not in self.source.deviation_si[self.sensor]:
            raise ValueError("Unrecognized stream axis")
        ####
        if self.method == "early_fit":
            if (self.estimate is None or not self.terms or not self.train_count or self.train_rms_decades is None
                    or self.train_last_s is None or self.train_before_s is None
                    or not self.train_last_s < self.train_before_s <= self.metrics.first_s):
                raise ValueError("The training interval must precede every test reading")
            ####
        elif self.method == "reported_maxima":
            if self.estimate is None or self.train_before_s is not None:
                raise ValueError("Deposited maxima require a full-record estimate")
            ####
        elif self.device is None or not self.config_sha256 or self.estimate is not None:
            raise ValueError("Catalog comparisons require the device and its exact configuration")
        ####
    ####

    @property
    def uses_later(self) -> bool:
        """Whether the estimate was computed using the test readings."""
        return self.method == "reported_maxima"
    ####

    @property
    def unit(self) -> str:
        """Return the SI deviation unit of this channel."""
        return "rad/s" if self.sensor == "gyro" else "m/s²"
    ####

    def row(self) -> CsvRow:
        """Return the public stream comparison columns, leaving undefined fit values blank."""
        terms = asdict(self.estimate) if self.estimate else dict(n=None, f=None, r=None, g=None, correlation_s=None)
        return dict(
            study=self.source.stream, source_url=self.source.url, source_sha256=self.source.sha256,
            sensor=self.sensor, axis=self.axis, condition=self.source.conditions[self.sensor], unit=self.unit,
            white_unit=f"({self.unit})/√Hz", drive_unit=f"({self.unit})/√s", record_s=self.source.record_s,
            physical_run_limit_s=None, method=self.method, device=self.device, config_sha256=self.config_sha256,
            uses_later=self.uses_later, terms=self.terms, **terms,
            train_before_s=self.train_before_s, train_count=self.train_count, train_last_s=self.train_last_s,
            train_rms_decades=self.train_rms_decades, correlation_at_edge=self.correlation_at_edge,
            **asdict(self.metrics), last_prediction_over_observed=self.last_prediction_over_observed,
        )
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class StreamSummary:
    """Descriptive scores for distinct measured axes under one training rule."""

    method: str
    train_before_s: float | None
    terms: str | None
    uses_later: bool
    axes: int
    median_rms_decades: float
    under_2x_axes: int
    over_2x_axes: int
    within_margin_axes: int
    edge_axes: int | None
####


def _reported(record: Stream, sensor: str) -> Estimate:
    """Pair the original maximum-over-axes settings under the independent diffusion convention."""
    p = {row.field: row.converted_original_si for row in record.parameters}
    stem = "gyroscope" if sensor == "gyro" else "accelerometer"
    return Estimate(n=p[stem + "_noise_density"], r=p[stem + "_random_walk"])
####


def _axis(sources: FieldData, stream: str, sensor: str, axis: str) -> list[StreamForecast]:
    """Compare fixed earlier cutoffs on common later bins. Keep the full-record reference separate."""
    record = sources.boxi[stream]
    panel = record.event_panel

    def line(t: tuple[float, ...], y: tuple[float, ...]) -> tuple[Point, ...]:
        return tuple(Point(float(x), v, v, v, 0.0) for x, v in zip(t, y, strict=True))
    ####

    later = line(panel.tau_s, panel.deviation_si[sensor][axis])
    times, reference = arrays(later)
    observed = line(record.tau_s, record.deviation_si[sensor][axis])
    rows: list[StreamForecast] = []

    def add(
        method: str, values: np.ndarray, *, device: str | None = None, config_sha256: str | None = None,
        published: Estimate | None = None, code: str | None = None, train: tuple[Point, ...] = (),
        cutoff: float | None = None, trained: Fit | None = None,
    ) -> None:
        rows.append(StreamForecast(
            source=record, sensor=sensor, axis=axis, method=method, device=device,
            config_sha256=config_sha256, terms=code, estimate=trained.params if trained else published,
            train_before_s=cutoff, train_count=len(train) if train else None, train_last_s=train[-1].t if train else None,
            train_rms_decades=trained.rms_decades if trained else None,
            correlation_at_edge=trained.edge if trained and code and "G" in code else None,
            metrics=errors(later, values, None), last_prediction_over_observed=float(values[-1] / reference[-1]),
        ))
    ####

    # For the CPT7 case score both possible grades but never duplicate the
    # recording in the fits or give it a grade-specific identity.
    for device in CPT7 if stream == "cpt7" else record.devices:
        for case in trials(device, sensor, axis, sources):
            add(
                case.role,
                np.asarray(prediction(case.config, sensor, axis, tuple(times))),
                device=device,
                config_sha256=sha256(case.config.model_dump_json().encode()).hexdigest(),
            )
        ####
    ####
    published = _reported(record, sensor)
    add("reported_maxima", published.predict(times), published=published, code="NR")
    for cutoff in (10.0, 100.0):
        train = tuple(p for p in observed if p.t < cutoff)
        if not sufficient(train) or train[-1].t >= later[0].t:
            raise ValueError("Expected disjoint early and late Allan ranges")
        ####
        for model in MODELS:
            code = "N" if model == "W" else "N" + model
            result = fit(train, None, None, code)
            add(
                "early_fit",
                result.params.predict(times),
                trained=result,
                code=code,
                train=train,
                cutoff=cutoff,
            )
        ####
    ####
    return rows
####




def forecast_streams(sources: FieldData) -> list[StreamForecast]:
    """Score 24 distinct axes using the same sampling grid and model families on all streams."""
    return [
        row
        for stream in sources.boxi
        for sensor in ("accel", "gyro")
        for axis in "XYZ"
        for row in _axis(sources, stream, sensor, axis)
    ]
####




def summary(rows: list[StreamForecast]) -> list[StreamSummary]:
    """Count distinct traces per method, excluding the suspected level change."""
    groups: dict[tuple[str, float | None, str | None], dict[tuple[str, str, str], StreamForecast]] = defaultdict(dict)
    for r in rows:
        if r.source.stream == "adis":
            continue
        ####
        method = r.method, r.train_before_s, r.terms
        trace = r.source.sha256, r.sensor, r.axis
        existing = groups[method].setdefault(trace, r)
        # Two possible CPT7 grades produce one continuous prediction. Never
        # pick a favorable grade if their analytical curves later diverge.
        if existing.metrics != r.metrics:
            raise ValueError("Cannot pool different predictions for one field trace")
        ####
    ####
    result = []
    for (name, cutoff, code), values in groups.items():
        cases = list(values.values())
        result.append(StreamSummary(
            method=name, train_before_s=cutoff, terms=code, uses_later=cases[0].uses_later,
            axes=len(cases), median_rms_decades=median(r.metrics.rms_decades for r in cases),
            under_2x_axes=sum(r.metrics.under_2x > 0 for r in cases),
            over_2x_axes=sum(r.metrics.over_2x > 0 for r in cases),
            within_margin_axes=sum(r.metrics.robust_close for r in cases),
            edge_axes=sum(bool(r.correlation_at_edge) for r in cases) if code and "G" in code else None,
        ))
    ####
    return result
####
