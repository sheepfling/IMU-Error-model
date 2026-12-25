"""Build an offline catalog with reproducible profile downloads."""

import argparse
import base64
import gzip
import json
from dataclasses import replace
from math import degrees
from pathlib import Path
from zlib import crc32

import numpy as np

from pydantic import TypeAdapter, ValidationError

from imu_error_model import DeviceKind, DeviceIdentity, LoadedProfile, Parameter, ProfileOffering, ProfileSource, PublishedPerformance, SourceRole, catalog
from imu_error_model.analysis import analyze_rates
from imu_error_model.config import ProfileDocument
from imu_error_model.quantities import Specification


if __package__:
    from .cat_specs import ASSEMBLIES, GS520Sheet
    from .trimble_catalog import build_page as sensitivity_page
    from .qualify_catalog import OUTPUT, Run, record
    from .source_review import Inspection, PublicCheck, registers, render
else:
    from cat_specs import ASSEMBLIES, GS520Sheet
    from trimble_catalog import build_page as sensitivity_page
    from qualify_catalog import OUTPUT, Run, record
    from source_review import Inspection, PublicCheck, registers, render
####


class Citation(Specification):
    source: ProfileSource
    supports: tuple[str, ...]
    history: str
    capture: str | None
    timestamp: str | None
    inspection: Inspection | None
    public_check: PublicCheck | None
####


def citations(row: ProfileOffering, checks: dict[str, Inspection],
              public: dict[str, PublicCheck]) -> list[Citation]:
    device = catalog[row.device]
    sources: dict[str, ProfileSource] = {}
    claims: dict[str, list[str]] = {}

    def add(source: ProfileSource, claim: str) -> None:
        url = str(source.url)
        if url not in sources or sources[url].role == SourceRole.REFERENCE:
            sources[url] = source
        ####
        labels = claims.setdefault(url, [])
        if claim not in labels:
            labels.append(claim)
        ####
    ####

    if device.identity.kind == DeviceKind.SYNTHETIC:
        return []
    ####
    for source in row.sources:
        add(source, "Profile reference" if source.role == SourceRole.REFERENCE else
            "Assembly identity" if source.role == SourceRole.PART_LISTING else "Profile documentation")
    ####
    for source in device.documentation:
        if str(source.url) not in sources:
            add(source, "Other device documentation")
        ####
    ####
    for part in device.identity.part_numbers:
        for source in part.evidence.sources:
            add(source, f"{part.issuer} {part.number} · {part.evidence.kind.value}")
        ####
    ####
    for relation in device.identity.relationships:
        for source in relation.evidence.sources:
            add(source, f"{relation.kind.value.replace('_', ' ')} {relation.target} · {relation.evidence.kind.value}")
        ####
    ####

    result = []
    for url, source in sources.items():
        capture = str(source.snapshot_url) if source.snapshot_url else None
        timestamp = source.snapshot_time
        result.append(Citation(
            source=source, supports=tuple(claims[url]), history=source.wayback_history,
            capture=capture, timestamp=timestamp.strftime("%Y-%m-%d %H:%M:%S UTC") if timestamp else None,
            inspection=checks.get(capture) if capture else None, public_check=public.get(url),
        ))
    ####
    return result
####


def qualification(path: Path, row: ProfileOffering, profile: LoadedProfile) -> Run | None:
    """Ignore old or unrelated runs, including a different parameter draw."""
    if not path.is_file():
        return None
    ####
    try:
        run = Run.model_validate_json(path.read_bytes())
    except ValidationError:
        return None
    ####
    if (run.device, run.profile, run.period_s, run.config) != (
            row.device, row.profile, profile.sample_period_s, profile.config):
        return None
    ####
    return run
####


class Curves(Specification):
    """Display samples in SI, ordered acceleration XYZ then angular rate XYZ."""

    samples: int
    seed: int
    segment: int
    tau: list[float]
    deviation: list[list[float]]
    frequency: list[float]
    asd: list[list[float]]
    residual: list[list[float]]
    drift: list[list[float]]
####


def simulate(profile: LoadedProfile, seed: int, samples: int) -> Curves:
    dt = profile.sample_period_s
    values = record(profile.config, dt, seed, samples)
    segment = min(samples // 8, 1024)
    sizes = np.unique(np.geomspace(1, samples // 16, 24).astype(int))
    result = analyze_rates(values, dt, sizes, overlapping=True, segment_length=segment)
    # Keep actual Welch bins, excluding DC and the undoubled Nyquist endpoint.
    bins = np.unique(np.geomspace(1, segment // 2 - 1, 40).astype(int))

    def compact(matrix: np.ndarray) -> list[list[float]]:
        return [[float(f"{v:.5g}") for v in row] for row in matrix]
    ####

    error = values - np.array([0, 0, 9.80665, 0, 0, 0])
    stride = samples // 64
    return Curves(residual=compact(error[:64]), drift=compact(np.cumsum(error, axis=0)[stride-1::stride] * dt),
                  samples=samples, seed=seed, segment=segment, tau=result.tau_s.tolist(),
                  deviation=compact(result.allan_deviation), frequency=result.frequency_hz[bins].tolist(),
                  asd=compact(result.amplitude_spectral_density[bins]))
####


class DrawSummary(Specification):
    count: int
    mean: float
    half_width: float
####


class Entry(Specification):
    draws: dict[str, DrawSummary]
    parameters: dict[str, Parameter]
    published: PublishedPerformance | None
    curves: Curves | None
    identity: DeviceIdentity
    offering: ProfileOffering
    document: ProfileDocument
    seed: int | None
    citations: list[Citation]
    run: Run | None
####


def entries(output: Path = OUTPUT, *, samples: int = 0) -> list[Entry]:
    checks, public = registers()
    result = []
    for row in catalog.offerings():
        device = catalog[row.device]
        seed = 117 if row.requires_seed else None
        profile = device.resolve(row.profile, seed=seed)
        config = profile.config
        if config.output_scale_accelerometer != 1 or config.output_scale_gyroscope != 1:
            raise ValueError("Profile schema v1 cannot represent global output multipliers")
        ####
        document = ProfileDocument(
            model_name=profile.model_name, sample_period_s=profile.sample_period_s, metadata=profile.metadata,
            accelerometer=config.accelerometer, gyroscope=config.gyroscope,
        )
        estimate = device.estimates.get(row.profile, device.estimates["nominal"])
        published = estimate.published or device.published
        curves = simulate(profile, crc32(row.device.encode()), samples) if samples else None
        parameters = device.describe(row.profile)
        draws: dict[str, DrawSummary] = {}
        if row.requires_seed and estimate.controls:
            # describe() exposes distribution modes. Show the actual exported draw.
            controls = estimate.controls
            if samples:
                population = np.array([controls.display_values(estimate.characterization.sample(i)) for i in range(256)])
                for name, column in zip(controls.sliders(), population.T, strict=True):
                    draws[name] = DrawSummary(count=len(column), mean=float(column.mean()),
                                              half_width=float(1.96 * column.std(ddof=1) / np.sqrt(len(column))))
                ####
            ####
            values = dict(zip(controls.sliders(), controls.display_values(config), strict=True))
            values["arw"] = degrees(60 * config.gyroscope.white_noise_density)
            values["vrw"] = 60 * config.accelerometer.white_noise_density
            for name, value in values.items():
                parameters[name] = replace(parameters[name], default=value)
            ####
        ####
        result.append(Entry(draws=draws, parameters=parameters, published=published, curves=curves,
                            identity=device.identity, offering=row, document=document, seed=seed,
                            citations=citations(row, checks, public),
                            run=qualification(output / f"{row.device}-{row.profile}.json", row, profile)))
    ####
    return result
####


def build_page(*, samples: int = 0) -> str:
    """Compress repeated evidence and configurations once for offline use."""
    rows = entries(samples=samples)
    parts = {part.number for row in rows for part in row.identity.part_numbers if part.issuer == "Caterpillar"}
    if any(spec.part not in parts for spec in ASSEMBLIES):
        raise ValueError("Assembly facts must match catalog part numbers")
    ####
    payload = json.dumps({
        "rows": TypeAdapter(list[Entry]).dump_python(rows, mode="json"),
        "assemblies": [spec.model_dump() for spec in ASSEMBLIES],
        "gs520": GS520Sheet().model_dump(),
        "sliders": sensitivity_page(),
        "review": render(),
    }, ensure_ascii=False, separators=(",", ":")).encode()
    packed = base64.b64encode(gzip.compress(payload, mtime=0)).decode("ascii")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    charts = Path(__file__).with_name("catalog_charts.js").read_text(encoding="utf-8")
    inspector = Path(__file__).with_name("catalog_inspector.js").read_text(encoding="utf-8")
    return template.replace("/*CHARTS*/", charts).replace("/*INSPECTOR*/", inspector).replace("/*DATA*/", packed)
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--light", dest="samples", action="store_const", const=0)
    modes.add_argument("--plots", dest="samples", action="store_const", const=2048)
    modes.add_argument("--full", dest="samples", action="store_const", const=16384)
    parser.set_defaults(samples=2048)
    path = Path("artifacts/catalog.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_page(samples=parser.parse_args().samples), encoding="utf-8")
    print(path.resolve())
####
