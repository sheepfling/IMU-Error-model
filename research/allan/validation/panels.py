"""Check time forecasts against separate panels and two grade-unknown Honeywell studies.

A device code is never assigned to an anonymous grade. Pooled predictions are
compared to every target line separately. Panels can share a lab, device or
publication, so none of these comparisons grants physical run qualification.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from statistics import median
from typing import TYPE_CHECKING

from examples.catalog.family_studies import DATA, decoded, hg1700 as family_studies
from imu_catalog.qualification import horizon_evidence, repeated_studies
from research import captures
from research.allan.capture import tabulated
from research.allan.models import hg1700
from .forecast import Estimate, Point
from .holdout import arrays, errors, fit, points, sufficient

if TYPE_CHECKING:
    from research.allan.models import transfer
####


@dataclass(frozen=True)
class ReadingSet:
    label: str
    digest: str
    source: str
    record_s: float | None
    traces: dict[str, tuple[Point, ...]]
####


def measured(pair: transfer.Pair, panel: transfer.Panel) -> ReadingSet:
    """Use each study's own reported duration, including missing values."""
    repeats = {r.group: r for r in repeated_studies(pair.device) if r.sensor == pair.sensor}
    if panel.name in repeats:
        study = repeats[panel.name]
        assert study.source_sha256 == panel.sha256
        record = study.record_s
    else:
        record = horizon_evidence(pair.device).source_record_s
    ####
    return ReadingSet(
        panel.name, panel.sha256, panel.source, record, {k: points(v, record) for k, v in panel.traces.items()}
    )
####


def honeywell(study: str, sensor: str) -> ReadingSet:
    """Hou and Yi label the axes but do not identify the exact HG1700 grade."""
    rows = [r for r in captures.read(DATA) if r["study"] == study and r["sensor"] == sensor]
    digest = tabulated.SOURCES[study][1]
    traces = {}
    for row in rows:
        if row["sha256"] != digest:
            raise ValueError("Changed HG1700 source edition")
        ####
        x0, y0, x1, y1 = row["frame_px"]
        a, b, c, d = row["log10_bounds"]
        # Sensitivity to one pixel in each direction. For the candidate
        # additive processes the absolute log slope is at most one half.
        margin = abs(d - c) / (y1 - y0) + 0.5 * abs(b - a) / (x1 - x0)
        converted = ((t, y * hg1700.SCALES[row["unit"]]) for t, y in decoded(row))
        traces[row["axis"]] = tuple(Point(t, v, v, v, margin) for t, v in converted if t >= 5)
    ####
    if set(traces) != set("XYZ"):
        raise ValueError("Missing HG1700 axis")
    ####
    channel = {"gyro": "Gyroscope", "accel": "Accelerometer"}[sensor]
    sources: list[dict] = list(family_studies())
    source, fig = next(
        (doc, f) for doc in sources for f in doc["figures"] if f["sha256"] == digest and f["channel"] == channel
    )
    return ReadingSet(study, digest, fig["url"], source["record_hours"] * 3600, traces)
####


def forecast(
    device: str, sensor: str, source: ReadingSet, other: ReadingSet, white: float | None, cutoff: float, comparison: str
) -> list[dict]:
    """Pool only the earlier points on the training panel. Never pool test scores across lines."""
    train = tuple(sorted((p for line in source.traces.values() for p in line if p.t <= cutoff), key=lambda p: p.t))
    if not sufficient(train):
        raise ValueError("Too few training readings")
    ####
    predictions = {}
    if white is not None:
        predictions["white"] = Estimate(white)
        predictions["FR"] = fit(train, white, source.record_s, "FR").params
    else:
        # There is no grade-specific N on which to condition the HG1700 comparison.
        predictions["N"] = fit(train, None, source.record_s, "N").params
    ####
    predictions["NFR"] = fit(train, None, source.record_s, "NFR").params
    if device == "HG1700" and sensor == "accel":
        # Evaluate the reported full-source K as a different experiment.
        # Its own panel is not an out-of-time test. Only score the other study.
        key = {"Yi": "Yi_Allan", "Hou": "Hou"}[source.label]
        k = float(median(hg1700.inputs()[key][sensor]["K"]))
        predictions["source_K"] = Estimate(predictions["N"].n, r=k)
    ####
    rows = []
    for method, cfg in predictions.items():
        for relation, target in (("later", source), ("other", other)):
            if relation == "later" and method == "source_K":
                continue
            ####
            for line, values in target.traces.items():
                test = tuple(p for p in values if p.t > cutoff)
                if not test:
                    continue
                ####
                pred = cfg.predict(arrays(test)[0])
                rows.append(
                    dict(
                        device=device,
                        sensor=sensor,
                        method=method,
                        cutoff_s=cutoff,
                        training_panel=source.label,
                        training_sha256=source.digest,
                        training_url=source.source,
                        training_record_s=source.record_s,
                        training_first_s=train[0].t,
                        training_last_s=train[-1].t,
                        training_points=len(train),
                        full_source_k=method == "source_K",
                        target=relation,
                        panel=target.label,
                        target_sha256=target.digest,
                        target_url=target.source,
                        record_s=target.record_s,
                        line=line,
                        **asdict(cfg),
                        **asdict(errors(test, pred, target.record_s)),
                        comparison=comparison,
                    )
                )
            ####
        ####
    ####
    return rows
####


def checks() -> list[dict]:
    """Return forward and panel comparisons. Rows are trace diagnostics, never independent sample counts."""
    # The separate panel forecast imports the full website review. Keep source readers independent of it.
    from research.allan.models import transfer

    rows = []
    for pair in transfer.pairs():
        a, b = measured(pair, pair.training), measured(pair, pair.evaluation)
        for cutoff in (100.0, 1000.0):
            rows.extend(forecast(pair.device, pair.sensor, a, b, pair.density, cutoff, pair.comparison))
        ####
    ####
    for sensor in ("gyro", "accel"):
        hou, yi = honeywell("Hou", sensor), honeywell("Yi", sensor)
        for source, target in ((hou, yi), (yi, hou)):
            rows.extend(
                forecast(
                    "HG1700",
                    sensor,
                    source,
                    target,
                    None,
                    120.0,
                    "Unknown grades. From 5 s to reduce quantization. Yi removed a quadratic temperature trend. "
                    "One-pixel sensitivity. Pooled across axes.",
                )
            )
        ####
    ####
    return rows
####
