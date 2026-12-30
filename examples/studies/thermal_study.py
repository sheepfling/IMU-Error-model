"""Build inactive, single-sweep gain experiments from signed ADI percent curves."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np

from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_error_model.distortions import apply_distortions
from imu_error_model.thermal import LinearThermalModel

ROOT = Path(__file__).resolve().parents[2]
GRID = np.arange(-20, 61, 5)
REFERENCE = 25
# Explicit mapping prevents applying a shared figure to future, unreviewed suffixes.
TARGETS = {
    "ADIS16500": ("ADIS16500",),
    "ADIS16501": ("ADIS16501",),
    **{name: tuple(f"{name}-{i}" for i in (1, 2, 3)) for name in ("ADIS16505", "ADIS16507")},
    **{f"{family}-{i}": (f"{family}-{i}",) for family in ("ADIS16475", "ADIS16477") for i in (1, 2, 3)},
}


def sample(row: dict) -> np.ndarray:
    x, y = np.asarray(row["series"]["Mean"]).T
    if x[0] > x[-1]:
        x, y = x[::-1], y[::-1]
    ####
    if (
        row["unit"] != "%"
        or row["x_unit"] != "°C"
        or row["log_axes"]
        or not np.isfinite([x, y]).all()
        or not np.all(np.diff(x) > 0)
        or x[0] > GRID[0]
        or x[-1] < GRID[-1]
    ):
        raise ValueError("Expected a continuous signed percent trace spanning the study interval")
    ####
    return np.interp(GRID, x, y) * 1e4
####




def fit(temperature: np.ndarray, values: np.ndarray, mode: str) -> tuple[np.ndarray, np.ndarray]:
    """One column per sweep. Both directions use identical temperature samples."""
    slope, offset = np.polyfit(temperature - REFERENCE, values, 1)
    if mode in ("pooled", "parallel"):
        slope.fill(slope.mean())
    ####
    if mode == "pooled":
        offset.fill(offset.mean())
    ####
    return slope, offset
####




def rms(values: np.ndarray) -> float:
    return float(np.sqrt(np.mean(values**2)))
####




def blocked_errors(values: np.ndarray, folds: int) -> dict[str, float]:
    """Hold out contiguous temperature blocks in every sweep together."""
    errors = {}
    for mode in ("pooled", "parallel", "separate") if values.shape[1] == 2 else ("pooled",):
        residuals = np.empty_like(values)
        for test in np.array_split(np.arange(len(GRID)), folds):
            train = np.ones(len(GRID), dtype=bool)
            train[test] = False
            m, b = fit(GRID[train], values[train], mode)
            residuals[test] = values[test] - ((GRID[test, None] - REFERENCE) * m + b)
        ####
        errors[mode] = rms(residuals)
    ####
    return errors
####




def document(name: str, rows: list[dict], label: str, slope: float, offset: float) -> ProfileDocument:
    baseline = catalog[name].resolve("nominal")
    if not all(
        any(row["url"].split("#")[0] in map(str, source.archive_urls) for source in baseline.metadata.sources)
        for row in rows
    ):
        raise ValueError(f"Missing archived figure source for {name}")
    ####
    channel = rows[0]["channel"].lower()
    config = baseline.config
    axis = getattr(config, channel)
    if (
        np.any(axis.scale_factor)
        or np.any(axis.thermal_scale_factor_coefficient)
        or axis.reference_temperature_celsius != REFERENCE
        or axis.nonlinear_factor
        or axis.calibration
        or config.output_scale_accelerometer != 1
        or config.output_scale_gyroscope != 1
    ):
        raise ValueError(f"Review existing calibration before applying thermal study to {name}")
    ####
    channels = {"accelerometer": config.accelerometer, "gyroscope": config.gyroscope}
    channels[channel] = AxisConfig.model_validate(
        dict(axis.model_dump(), scale_factor=float(offset) * 1e-6, thermal_scale_factor_coefficient=float(slope) * 1e-6)
    )
    meta = baseline.metadata.model_dump()
    tags = [t for t in meta["tags"] if t != "white_noise_only"]
    tags.extend(
        [
            "experimental",
            "thermal_gain",
            "nominal_parent",
            "assumed_common_xyz",
            "minus20_to_plus60_c",
            label.replace(" ", "_").lower(),
        ]
    )
    figures = ", ".join(str(r["figure"]) for r in rows)
    meta.update(
        active=False,
        tags=tags,
        revision=f"{baseline.metadata.revision} + thermal v1 · {rows[0]['edition']} Fig. {figures} · {label}",
        source_date="2026-12-25",
    )
    return ProfileDocument.model_validate(
        dict(
            model_name=f"{name} experimental {channel} gain · {label} · −20 to +60 °C",
            sample_period_s=baseline.sample_period_s,
            metadata=meta,
            **channels,
        )
    )
####




def predict(axis: AxisConfig) -> np.ndarray:
    """Isolate gain at unit input before stochastic and output effects."""
    thermal = LinearThermalModel(axis)
    return np.array([(apply_distortions(np.ones(3), axis, thermal.evaluate(float(t)))[0] - 1) * 1e6 for t in GRID])
####




def studies(traces: list[dict]) -> dict:
    result = {}
    for target, names in TARGETS.items():
        rows = [r for r in traces if r["device"] == target and r["unit"] == "%"]
        expected = [None] if target.startswith("ADIS164") else ["Cold to hot", "Hot to cold"]
        sensor = "Gyroscope" if len(expected) == 1 else "Accelerometer"
        if [r["sweep"] for r in rows] != expected or any(r["channel"] != sensor for r in rows):
            raise ValueError(f"Unexpected sweep data for {target}")
        ####
        values = np.column_stack([sample(row) for row in rows])
        scores = {str(k): blocked_errors(values, k) for k in (3, 4, 5)}
        mode = "parallel" if len(rows) == 2 else "pooled"
        if mode == "parallel" and any(
            score[mode] >= min(score["pooled"], score["separate"]) for score in scores.values()
        ):
            raise ValueError(f"Reassess temperature separation for {target}")
        ####
        slopes, offsets = fit(GRID, values, mode)
        for name in names:
            trials = []
            for i, row in enumerate(rows):
                label = row["sweep"] or "Linear"
                profile = document(name, rows, label, slopes[i], offsets[i])
                prediction = predict(getattr(profile, sensor.lower()))
                trials.append(
                    dict(
                        label=label,
                        document=profile.model_dump(mode="json"),
                        slope_ppm_per_c=float(slopes[i]),
                        gain_ppm_at_25=float(offsets[i]),
                        rms_ppm=rms(prediction - values[:, i]),
                        curve=np.column_stack([GRID, prediction / 1e4]).tolist(),
                    )
                )
            ####
            result[name] = dict(
                sensor=sensor,
                trials=trials,
                blocked_rms_ppm=scores,
                single_value_floor_ppm=rms(values - values.mean(axis=1, keepdims=True)) if len(rows) == 2 else None,
                sweep_offset_ppm=float(offsets[0] - offsets[1]) if len(rows) == 2 else None,
            )
        ####
    ####
    return result
####




if __name__ == "__main__":
    traces = json.loads((ROOT / "research/evidence/data/traces.json").read_text(encoding="utf-8"))
    directory = ROOT / "artifacts/thermal-study"
    directory.mkdir(parents=True, exist_ok=True)
    data = studies(traces)
    profiles = []
    for name, entry in data.items():
        for trial in entry["trials"]:
            slug = trial["label"].lower().replace(" ", "-")
            profiles.append(directory / f"{name}-{slug}.json")
            profiles[-1].write_text(
                json.dumps(trial["document"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        ####
    ####
    (directory.parent / "thermal-study.json").write_text(
        json.dumps(dict(studies=data, traces=[r for r in traces if r["unit"] == "%"]), indent=2, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    with ZipFile(directory.parent / "thermal-study.zip", "w", compression=ZIP_DEFLATED) as bundle:
        for path in [*profiles, directory.parent / "thermal-study.json", ROOT / "research/evidence/docs/thermal.md"]:
            bundle.write(path, path.name)
        ####
    ####
####
