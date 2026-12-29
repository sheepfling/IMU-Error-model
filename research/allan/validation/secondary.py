"""Challenge frozen alternatives on other recordings without assigning missing grades or orientations."""

from dataclasses import dataclass

import numpy as np

from research.allan.models.reviewed import FitStudy

from examples.catalog.family_studies import family_data
from imu_error_model import AxisConfig
from imu_catalog.qualification import repeated_studies
from imu_catalog.qualification.analytical import components
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from imu_catalog.qualification.transitions import density_covariance
from research.allan.capture.field_units import digitize
from research.allan.models.long_window import BOARDS, FIELDS
from research.allan.models.sparse_figures import family_paths
from research.allan.validation.field import CPT7
from research.allan.validation.honeywell import challenge
from research.contracts import ModelQualification


@dataclass(frozen=True)
class Study:
    """Secondary comparison with unknown hardware orientation or grade."""

    label: str
    digest: str
    url: str
    conditions: str
    record_s: float | None
####


def envelope(axis: AxisConfig, times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return min/max additive deviation over all unit directions at each averaging time.

    Bound any projection by the covariance eigenvalues. The extremizing
    direction can vary with time, so overlap alone cannot establish a fit.
    """
    terms = components(axis, times)
    del terms["W"]
    covariance = density_covariance(axis)[None, :, :] / times[:, None, None]
    for variance in terms.values():
        covariance += np.eye(3) * np.broadcast_to(variance, (3, len(times))).T[:, :, None]
    ####
    roots = np.sqrt(np.maximum(0., np.linalg.eigvalsh(covariance)))
    return roots[:, 0], roots[:, -1]
####


@dataclass(frozen=True, slots=True, kw_only=True)
class DirectionCheck:
    """Bounds over possible mounting directions for one observed trace in SI units."""

    device: str
    profile: str
    study: str
    url: str
    sha256: str
    conditions: str
    record_s: float | None
    sensor: str
    study_trace: str
    role: str
    uses_study_context: bool
    unit: str
    first_s: float
    last_s: float
    samples: int
    threshold_decades: float
    model_low_samples: int
    model_high_samples: int
    worst_factor: float
    worst_s: float
    observed_si: float
    min_direction_si: float
    max_direction_si: float
    last_observed_si: float
    last_min_direction_si: float
    last_max_direction_si: float
    physical_run_limit_s: None = None
####


def check(device: str, profile: str, study: Study, sensor: str, trace: str, tau: np.ndarray,
          values: np.ndarray, allowance: float, candidates: dict[str, AxisConfig]) -> list[DirectionCheck]:
    """Report incompatibilities even after allowing any mounting direction and the reading margin."""
    if not len(tau) or np.any(values <= 0) or np.any(tau <= 0) or len(values) != len(tau):
        raise ValueError("Invalid comparison coordinates")
    ####
    result = []
    for role, config in candidates.items():
        low, high = envelope(config, tau)
        if not (np.all(low > 0) and np.all(np.isfinite(high)) and np.all(high >= low)):
            raise ValueError("Expected positive finite directional bounds")
        ####
        # Signed log distance to the nearest feasible direction. Do not select an axis.
        delta = np.log10(values / np.clip(values, low, high))
        worst = int(np.argmax(np.abs(delta)))
        threshold = LOG_TOLERANCE + allowance
        reused = role == "extended" and ((study.label == "Hou (2004)" and sensor == "accel")
                                         or study.label.startswith("FFI "))
        result.append(DirectionCheck(
            device=device, profile=profile, study=study.label, url=study.url, sha256=study.digest,
            conditions=study.conditions, record_s=study.record_s, sensor=sensor, study_trace=trace,
            role=role, uses_study_context=reused, unit="rad/s" if sensor == "gyro" else "m/s²",
            first_s=tau[0], last_s=tau[-1], samples=len(tau), threshold_decades=threshold,
            model_low_samples=int(np.count_nonzero(delta > threshold)),
            model_high_samples=int(np.count_nonzero(delta < -threshold)),
            worst_factor=10.**abs(delta[worst]), worst_s=tau[worst], observed_si=values[worst],
            min_direction_si=low[worst], max_direction_si=high[worst],
            last_observed_si=values[-1], last_min_direction_si=low[-1], last_max_direction_si=high[-1],
            physical_run_limit_s=None,
        ))
    ####
    return result
####


def compare(profiles: dict[tuple[str, str], ModelQualification], windows: dict[str, FitStudy]) -> list[DirectionCheck]:
    """Check archived traces on the observed overlap only. No result is used to calibrate a candidate."""
    results = []
    for device in BOARDS:
        trial = windows[device].peak_trial
        if not trial or not trial.document:
            continue
        ####
        doc = trial.document
        record = profiles[device, "nominal"]
        for ref in repeated_studies(device):
            panel = trial.panels[ref.sensor]
            if ref.source_sha256 == panel.sha256:
                raise ValueError("Board cross-check reused the training document")
            ####
            study = Study(ref.title, ref.source_sha256, ref.url, ref.condition, ref.record_s)
            start, end = trial.common_intervals()[ref.sensor]
            field = FIELDS[ref.sensor]
            options = {"selected": getattr(record.model.config, field), "board": getattr(doc, field)}
            for label, trace in ref.traces.items():
                t = np.array(trace.tau_s)
                use = (t >= start) & (t <= end)
                results.extend(check(device, "nominal", study, ref.sensor, label, t[use],
                                     np.array(trace.observed_si)[use], trace.reading_allowance_decades, options))
            ####
        ####
    ####

    def choices(device: str, profile: str, sensor: str) -> dict[str, AxisConfig]:
        """Map profile-specific roles to existing channels. No interpolation across grades."""
        record = profiles[device, profile]
        role, = record.comparison.growth_roles()
        field = FIELDS[sensor]
        result = {"selected": getattr(record.model.config, field),
                  "extended": getattr(record.comparison.opt_in[role].document, field)}
        other = challenge(record)
        if other:
            result["other"] = other.gyro if sensor == "gyro" else other.accel
        ####
        return result
    ####

    for source in family_data():
        for panel in source["figures"]:
            sensor = {"Gyroscope": "gyro", "Accelerometer": "accel"}[panel["channel"]]
            paths = family_paths(source, panel, sensor)
            hours = source["record_hours"]
            study = Study(source["label"], panel["sha256"], panel["url"], source["description"],
                          hours * 3600 if hours else None)
            for (device, profile), record in sorted(profiles.items()):
                if record.identity.family != source["family"] or not record.comparison.growth_roles():
                    continue
                ####
                options = choices(device, profile, sensor)
                for label, path in paths.items():
                    results.extend(check(device, profile, study, sensor, label, path.tau, path.observed,
                                         path.allowance, options))
                ####
            ####
        ####
    ####
    stream = digitize().boxi["cpt7"]
    if stream.devices or stream.sample_hz != 100.:
        raise ValueError("Recheck CPT7 identity and output settings")
    ####
    for sensor in FIELDS:
        study = Study("CPT7", stream.sha256, stream.url, stream.conditions[sensor], stream.record_s)
        for device in CPT7:
            for label, values in stream.deviation_si[sensor].items():
                results.extend(check(device, "nominal", study, sensor, label, np.asarray(stream.tau_s),
                                     np.asarray(values), 0., choices(device, "nominal", sensor)))
            ####
        ####
    ####
    return results
####
