"""Resolve reviewed figure reproductions without changing the original hardware registry."""

from dataclasses import dataclass
from typing import Final
from math import degrees
from pathlib import Path

from imu_error_model import LoadedProfile
from imu_catalog import Catalog, Parameter, ProfileOffering, catalog
from imu_catalog.qualification import figure_comparison
from imu_catalog.qualification.usage import ProfileScope, _channel
from imu_catalog.quantities import EvidenceKind

from research.allan.models.reviewed import FitLibrary, FitStudy, library

__all__ = ["FIT", "Recommendation", "recommendation"]

FIT: Final = "figure_fit"
ROOT: Final = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True, kw_only=True)
class Recommendation:
    """One whole profile for reproducing a particular figure, with its original review."""

    profile: LoadedProfile
    offering: ProfileOffering
    scope: ProfileScope
    review: FitStudy

    def parameters(self, original: dict[str, Parameter]) -> dict[str, Parameter]:
        """Return engineering inputs keyed by catalog field, replacing superseded noise and drift values."""
        result = dict(original)
        for key, sensor, walk in (("gyro", self.scope.gyro, "arw"), ("accel", self.scope.accel, "vrw")):
            for suffix in ("bias", "correlation"):
                result.pop(key + "_" + suffix, None)
            ####
            for field in (key + "_noise", walk):
                values = sensor.density_si
                if key == "gyro":
                    values = tuple(degrees(x) for x in values)
                ####
                scale = 60. if field == walk else 1. if key == "gyro" else 1. / 9.80665e-6
                for old in (field, *(field + "_" + a for a in "xyz")):
                    result.pop(old, None)
                ####
                unit = {"arw": "°/√h", "vrw": "m/s/√h", "gyro_noise": "°/s/√Hz", "accel_noise": "µg/√Hz"}[field]
                label = {"arw": "Angular random walk", "vrw": "Velocity random walk",
                         "gyro_noise": "Gyro noise density", "accel_noise": "Accelerometer noise density"}[field]
                for a, value in zip("xyz", values, strict=True):
                    result[field + "_" + a] = Parameter(
                        label + " (" + a + ")", unit, value * scale, self.offering.noise_evidence,
                        sources=self.offering.sources,
                    )
                ####
            ####
        ####
        return result
    ####
####


def recommendation(
    device: str, *, index: Catalog = catalog, fits: FitLibrary | None = None,
) -> Recommendation | None:
    """Select only complete, source-matched figure fits that improve late RMS on every printed axis."""
    target = index[device]
    if device not in catalog or target != catalog[device]:
        return None
    ####
    # Sparse board diagnostics and sensitivity-only scenarios are not production substitutes.
    records = library() if fits is None else fits
    manufacturer = device in records.manufacturer
    file = "adis_paths_fit.json" if manufacturer else "long_window.json"
    review = (records.manufacturer if manufacturer else records.windows).get(device)
    if not review or not review.document or "path_fit" not in review.document.metadata.tags:
        return None
    ####
    doc = review.document
    base = target.resolve()
    if doc.sample_period_s != base.sample_period_s or doc.metadata.sources != base.metadata.sources:
        raise ValueError(f"Changed source or sample period for {device}")
    ####
    for sensor in ("gyro", "accel"):
        panel = review.panels[sensor]
        source = figure_comparison(device, sensor=sensor, index=index)
        if not source or source.source_sha256 != panel.sha256 or set(source.axes) != set(panel.axes):
            raise ValueError(f"Changed characterization for {device}/{sensor}")
        ####
        if source.provisional or "25 °C" not in source.condition:
            return None
        ####
        if not all(check.improves_path for check in panel.axes.values()):
            return None
        ####
    ####
    cfg = doc.config
    loaded = LoadedProfile(config=cfg, model_name=doc.model_name, sample_period_s=doc.sample_period_s,
                           metadata=doc.metadata, source_path=ROOT / "research/allan/reviewed" / file)
    title = "Reproduce the manufacturer's 25 °C Allan curves within the fitted intervals."
    limit = "Experimental figure fit. Accuracy over elapsed time remains unverified."
    if review.independent:
        limit += " Independent gyroscope recordings disagree."
    ####
    scope = ProfileScope(title, limit, "figure_fit", "25 °C", None, doc.sample_period_s,
                         _channel(doc.gyroscope, target, "nominal", True, doc.sample_period_s),
                         _channel(doc.accelerometer, target, "nominal", False, doc.sample_period_s))
    original = next(row for row in target.offerings if row.profile == "nominal")
    noise_changed = any(getattr(cfg, k).noise_covariance != getattr(base.config, k).noise_covariance
                        or getattr(cfg, k).white_noise_density != getattr(base.config, k).white_noise_density
                        for k in ("gyroscope", "accelerometer"))
    row = original.model_copy(update=dict(
        profile=FIT, description=title, revision=doc.metadata.revision, active=False, white_noise_only=False,
        requires_seed=False, condition=None, caveats=(limit,), noise_evidence=EvidenceKind.ESTIMATE if noise_changed else original.noise_evidence,
        gyro_noise_deg_s_sqrt_hz=tuple(map(degrees, scope.gyro.density_si)),
        accel_noise_ug_sqrt_hz=tuple(x / 9.80665e-6 for x in scope.accel.density_si),
    ))
    return Recommendation(profile=loaded, offering=row, scope=scope, review=review)
####
