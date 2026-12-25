"""Build an offline catalog with reproducible profile downloads."""

import json
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from imu_error_model import DeviceIdentity, LoadedProfile, ProfileOffering, ProfileSource, SourceRole, catalog
from imu_error_model.config import ProfileDocument
from imu_error_model.quantities import Specification


if __package__:
    from .qualify_catalog import OUTPUT, Run
    from .source_review import Inspection, PublicCheck, registers, render
else:
    from qualify_catalog import OUTPUT, Run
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


class Entry(Specification):
    identity: DeviceIdentity
    offering: ProfileOffering
    document: ProfileDocument
    seed: int | None
    citations: list[Citation]
    run: Run | None
####


def entries(output: Path = OUTPUT) -> list[Entry]:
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
        result.append(Entry(identity=device.identity, offering=row, document=document, seed=seed,
                            citations=citations(row, checks, public),
                            run=qualification(output / f"{row.device}-{row.profile}.json", row, profile)))
    ####
    return result
####


def build_page() -> str:
    payload = TypeAdapter(list[Entry]).dump_json(entries()).decode().replace("<", "\\u003c")
    review = json.dumps(render()).replace("<", "\\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("/*REVIEW*/", review).replace("/*DATA*/", payload)
####


if __name__ == "__main__":
    path = Path("artifacts/catalog.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_name("source-review.html").write_text(render(), encoding="utf-8")
    path.write_text(build_page(), encoding="utf-8")
    print(path.resolve())
####
