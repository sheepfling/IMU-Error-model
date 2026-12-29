"""Decode independent studies. Keep time lag, averaging time and elapsed duration distinct."""

from __future__ import annotations

from fractions import Fraction
from math import pi
from typing import Final

from .field_records import (
    Calibration, CalibrationFiles, Coefficient, EventPanel, FieldData, LagPanel, Stream, Support, SystemResult,
    coefficient_unit,
)
from .independent import EVENT_TIMES, ROWS, STREAMS, intercept, observations

__all__ = ["correlation", "digitize"]

# Regression names and pivot times in the source software distinguish the two noise mechanisms.
_COEFFICIENTS: Final[dict[str, tuple[Coefficient, Coefficient]]] = {
    "gyro": ("gyroscope_noise_density", "gyroscope_random_walk"),
    "accel": ("accelerometer_noise_density", "accelerometer_random_walk"),
}


def correlation(row: dict) -> LagPanel:
    """Decode a signed lag plot, retaining stroke thickness and the separately reported time estimate."""
    left, top, right, bottom = row["frame_px"]
    start, stop = row["lag_hours"]
    low, high = row["coefficient_limits"]
    lag = []
    lower = []
    upper = []
    for x, a, b in row["pixels"]:
        if not (left <= x <= right and top <= a <= b <= bottom):
            raise ValueError("Autocorrelation stroke outside the figure")
        ####
        seconds = 3600 * (start + (x - left) * (stop - start) / (right - left))
        lag.append(seconds)
        lower.append(high - (b - top) * (high - low) / (bottom - top))
        upper.append(high - (a - top) * (high - low) / (bottom - top))
    ####
    return LagPanel(
        sha256=row["sha256"],
        figure=row["figure"],
        family=row["family"],
        device=None,
        url=row["url"],
        page=row["page"],
        sensor=row["sensor"],
        axis=row["axes"],
        condition=row["condition"],
        lag_s=tuple(lag),
        stroke_low=tuple(lower),
        stroke_high=tuple(upper),
        record_s=row["record_h"] * 3600,
        reported_correlation_s=float(Fraction(row["correlation_h_printed"]) * 3600),
        approximate_error_printed=row["approximate_error_printed"],
    )
####




def _stream(stream: str, traces: list[dict], notes: list[dict]) -> Stream:
    """Normalize only identified units. A matching regression cannot resolve an unknown sensor scale."""
    citations = [r for r in notes if r.get("stream") == stream]
    meta = {r.get("kind"): r for r in citations}
    if len(meta) != len(citations):
        raise ValueError(f"Missing or duplicated calibration edition for {stream}")
    ####
    files = CalibrationFiles.model_validate(meta)
    config, revision = files.setup.fields, files.update
    (driver,) = (r for r in notes if r.get("software") == "livox-driver")
    lines = [r for r in traces if r["stream"] == stream]
    expected = {(s, a) for s in ("accel", "gyro") for a in "XYZ"}
    if len(lines) != 6 or {(r["sensor"], r["axes"]) for r in lines} != expected:
        raise ValueError("Expected six distinct source traces")
    ####
    first = lines[0]
    if any(
        r["sha256"] != first["sha256"] or r["devices"] != first["devices"] or r["tau_s"] != first["tau_s"]
        for r in lines
    ):
        raise ValueError("Mixed calibration records")
    ####
    axes = {}
    dense = {}
    support = {}
    parameters = []
    for sensor, coefficients in _COEFFICIENTS.items():
        rows = {r["axes"]: r for r in lines if r["sensor"] == sensor}
        scale = pi / 180 if sensor == "gyro" else 1.0
        conditional = stream == "livox" and sensor == "accel"
        conversion = float(driver["printed"]) if conditional else 1.0
        unit = "g" if conditional else "°/s" if sensor == "gyro" else "m/s²"
        if any(r["unit"] != unit or r["quantity"] != "Allan deviation" for r in rows.values()):
            raise ValueError("Unexpected Boxi quantity or unit")
        ####
        axes[sensor] = {a: [v * scale * conversion for v in r["values"]] for a, r in rows.items()}
        dense[sensor] = {}
        support[sensor] = {}
        for axis, row in rows.items():
            values = row["whole_seconds_100_to_999"]
            series = dict(zip(EVENT_TIMES, values, strict=True))
            if not all(0 < v < float("inf") for v in values) or any(
                t in series and series[t] != v for t, v in zip(row["tau_s"], row["values"], strict=True)
            ):
                raise ValueError(f"Inconsistent {stream} whole-second deviations")
            ####
            dense[sensor][axis] = [v * scale * conversion for v in values]
            # One-based source rows, in the original column units. The full
            # CSV replay independently verifies the two bounding chains.
            indices, ordinates = row["white_walk_rows"], row["white_walk_values"]
            overlap = dict(zip(ROWS, row["values"], strict=True))
            overlap.update({10 * t: v for t, v in series.items()})
            if (
                not indices
                or indices[0] != 1
                or indices[-1] != 9999
                or indices != sorted(set(indices))
                or any(
                    type(i) is not int or not 0 < v < float("inf") or overlap.get(i, v) != v
                    for i, v in zip(indices, ordinates, strict=True)
                )
            ):
                raise ValueError(f"Invalid white and walk support for {stream}")
            ####
            support[sensor][axis] = Support(
                rows=tuple(indices), tau_s=tuple(i * 0.1 for i in indices),
                deviation_si=tuple(v * scale * conversion for v in ordinates),
            )
        ####
        for name in coefficients:
            if name.endswith("density"):
                field, slope, t = "white_log_stats", -0.5, 1.0
            else:
                field, slope, t = "drive_log_stats", 0.5, 3.0
            ####
            # The authors export the maximum of the three regressions. Keep each axis separately.
            per_axis = {a: intercept(r[field], slope, t) * scale for a, r in rows.items()}
            original = files.fit.fields.value(name)
            si_unit = coefficient_unit(name)
            parameters.append(
                Calibration(
                    stream=stream,
                    field=name,
                    conditional_scale=conditional,
                    original_to_si=conversion,
                    converted_original_si=original * conversion,
                    reconstructed_axes=per_axis,
                    reconstructed_axes_si={a: value * conversion for a, value in per_axis.items()},
                    reported_unit=coefficient_unit(name, in_g=conditional),
                    si_unit=si_unit,
                    reported=original,
                    later_setting=revision.fields.value(name) if revision else None,
                    later_unit=si_unit if revision else None,
                    fit_sha256=files.fit.sha256,
                    later_sha256=revision.sha256 if revision else None,
                )
            )
        ####
    ####
    return Stream(
        devices=first["devices"],
        family=first.get("family"),
        conditions={r["sensor"]: r["condition"] for r in lines},
        stream=stream,
        event_panel=EventPanel(tau_s=EVENT_TIMES, deviation_si=dense),
        white_walk_support=support,
        source_count=9999,
        url=first["url"],
        sha256=first["sha256"],
        setup_sha256=files.setup.sha256,
        files=files,
        sample_hz=int(config.measure_rate),
        acceleration_scale=float(driver["printed"]) if stream == "livox" else 1.0,
        sequence_setting_s=int(config.sequence_time),
        record_s=None,
        tau_s=first["tau_s"],
        deviation_si=axes,
        parameters=tuple(parameters),
    )
####




def digitize() -> FieldData:
    """Return the two HG1700 lag plots, four dated IMU streams and excluded system-level result."""
    notes, traces = observations("boxi_sources"), observations("boxi")
    if {r["software"] for r in notes if "software" in r} != {
        "livox-driver",
        "livox-packet",
        "protocol",
        "calc",
        "method",
    }:
        raise ValueError("Missing data-processing evidence")
    ####
    if {r["stream"] for r in traces} != set(STREAMS):
        raise ValueError("Missing or unexpected Boxi data")
    ####
    remarks = {r["topic"]: r for r in notes if "comment" in r}
    if remarks.keys() != {"calibration", "anomaly", "release", "duration", "coefficients"}:
        raise ValueError("Missing calibration context")
    ####
    (original,) = (r["fields"] for r in notes if r.get("stream") == "cpt7" and r["kind"] == "fit")
    if original != remarks["coefficients"]["fields"]:
        raise ValueError("CPT7 settings differ from the public clarification")
    ####
    figures = [correlation(r) for r in observations("nassar")]
    return FieldData(
        nassar=tuple(figures),
        boxi={k: _stream(k, traces, notes) for k in STREAMS},
        study_context=tuple(r for r in notes if "stream" not in r),
        system_only=tuple(SystemResult.model_validate(item) for item in observations("stellar")),
    )
####
