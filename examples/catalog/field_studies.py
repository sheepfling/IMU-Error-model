"""Short, axis-specific comparisons for the offline reader. Keep full arrays in the evidence export."""

from __future__ import annotations
from math import degrees

from imu_catalog import Catalog, catalog
from imu_catalog.qualification import model_guide
from research.allan.capture.field_units import digitize
from research.allan.validation.events import diagnostic, export
from research.allan.validation.field import comparisons


__all__ = ["cross_checks"]


def cross_checks(index: Catalog) -> dict[str, dict]:
    """Map built-in device IDs to supporting observations. Mark the exact profiles compared."""
    data = digitize()
    result = {}
    for score in comparisons(data).scores:
        source = score.last.match
        device = source.device
        if score.region != "all" or device not in index or index[device] != catalog[device]:
            continue
        ####
        key = source.study
        page = result.setdefault(device, {"studies": {}, "profiles": {"nominal": "configured"}})
        study = page["studies"].setdefault(
            key,
            dict(
                name=key,
                links={},
                sha256=source.source_sha256,
                rate=source.study_rate_hz,
                record_s=source.record_s,
                scope=source.scope,
                gyro={},
                accel={},
            ),
        )
        study["links"][source.sensor] = source.source_url
        axis = study[source.sensor].setdefault(
            source.axis,
            dict(
                first_s=score.errors.first_s,
                last_s=score.errors.last_s,
                unit=source.unit,
                last_observed_si=score.last.observed.y,
                last_complete_windows=score.last_complete_windows,
                display_unit="°/s" if source.sensor == "gyro" else "m/s²",
                display_observed=degrees(score.last.observed.y) if source.sensor == "gyro" else score.last.observed.y,
                count=score.errors.count,
                reuses_acceleration_walk=source.sensor == "accel" and key == "Hou",
            ),
        )
        axis[source.role] = dict(
            last_ratio=score.last_ratio,
            rms_decades=score.errors.rms_decades,
            last_prediction_si=score.last.predicted,
            median_factor=score.errors.median_factor,
            max_factor=score.errors.max_factor,
            config_sha256=source.config_sha256,
            basis=source.basis,
            assumption=source.assumption,
        )
        if key in ("Hou", "Yi") and "lag" not in page:
            page["lag"] = {
                row.sensor: row.model_dump(include={
                    "reported_correlation_s", "approximate_error_printed", "record_s",
                    "figure", "page", "sha256", "url",
                })
                for row in data.nassar
            }
        ####
    ####
    if "ADIS16475-2" in result:
        event = export(diagnostic(data.boxi["adis"]))
        event["discussion"] = next(r["comment"] for r in data.study_context if r.get("topic") == "anomaly")
        result["ADIS16475-2"]["event"] = event
    ####
    if "livox_mid_360" in result:
        # The separate M3DGR offering is the comparison attached to nominal.
        study_profile = model_guide("livox_mid_360", "m3dgr_experimental").selected
        case = model_guide("livox_mid_360").extended
        if (
            case is None
            or case.config != study_profile.config
            or case.document.sample_period_s != study_profile.sample_period_s
        ):
            raise ValueError("Recheck the MID-360 assembly comparison")
        ####
        result["livox_mid_360"]["profiles"]["m3dgr_experimental"] = "growth"
    ####
    for record in data.system_only:
        for device in record.devices:
            if device in index and index[device] == catalog[device]:
                result[device] = {"system": record.model_dump(mode="json")}
            ####
        ####
    ####
    return result
####
