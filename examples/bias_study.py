"""Screen one-channel thermal bias models against signed mean traces."""

import json
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np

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


def screen(row: dict) -> dict:
    """Hold the 25 °C calibration point fixed in all temperature partitions."""
    unit = row["unit"]
    if unit not in SI or (unit == "°/s") != (row["channel"] == "Gyroscope") or row["x_unit"] != "°C" or row["log_axes"]:
        raise ValueError("Unsupported bias units or axes")
    ####
    x, y = np.array(row["series"]["Mean"]).T
    if x[0] > x[-1]:
        x, y = x[::-1], y[::-1]
    ####
    low = -5 if row["device"] == "ADIS16470" else -20
    grid = np.arange(low, 61, 5)
    if not np.isfinite([x, y]).all() or not np.all(np.diff(x) > 0) or x[0] > grid[0] or x[-1] < grid[-1]:
        raise ValueError("Bias trace must cover the study interval without extrapolation")
    ####
    reference = float(np.interp(REFERENCE, x, y))
    t = grid[grid != REFERENCE]
    delta = t - REFERENCE
    b = np.interp(t, x, y) - reference
    slope = float(delta @ b / (delta @ delta))
    scores = {}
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
    elif improvement <= row["half_stroke"]["y"]:
        status = "Improvement below plot resolution"
    else:
        status = "Experimental"
    ####
    coefficient = float(slope * SI[unit])
    # The reference is added back only for display in the source coordinates.
    axis = AxisConfig(thermal_bias_coefficient=coefficient, reference_temperature_celsius=REFERENCE)
    model = LinearThermalModel(axis)
    curve = [[int(v), float(reference + np.asarray(model.evaluate(float(v)).bias_offset)[0] / SI[unit])] for v in grid]
    return dict(
        status=status,
        reference_at_25=reference,
        domain_c=[low, 60],
        step_c=5,
        slope=slope,
        coefficient_si=coefficient,
        baseline_rms=baseline,
        blocked_rms=scores,
        worst_improvement=improvement,
        curve=curve,
    )
####




def experiment(name: str, row: dict, fit: dict, *, quadratic: bool = False) -> dict:
    parent = catalog[name].resolve("nominal")
    if not any(row["url"].split("#")[0] in map(str, s.archive_urls) for s in parent.metadata.sources):
        raise ValueError(f"Missing archived figure source for {name}")
    ####
    sensor = row["channel"].lower()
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
    linear, curvature_si = row["curvature"]["coefficients_si"] if quadratic else (fit["coefficient_si"], 0.0)
    channels[sensor] = AxisConfig.model_validate(
        dict(axis.model_dump(), thermal_bias_coefficient=linear, thermal_bias_quadratic_coefficient=curvature_si)
    )
    meta = parent.metadata.model_dump()
    label = row["sweep"] or "Mean"
    low, high = fit["domain_c"]
    kind = "quadratic " if quadratic else ""
    meta.update(
        active=False,
        source_date="2026-12-25",
        revision=f"{parent.metadata.revision} + {kind}thermal bias v1 · {row['edition']} Fig. {row['figure']} · {label}",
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
    ).model_dump(mode="json")
####




def curvature(row: dict) -> dict:
    """Challenge both constant and linear bias with one additional degree of freedom."""
    fit = row["fit"]
    x, y = np.asarray(sorted(row["series"]["Mean"]), dtype=float).T
    low, high = fit["domain_c"]
    scores = {}
    coefficients = []
    for step in (5, 10):
        grid = np.unique(np.append(np.arange(low, high + 1, step), high))
        t = grid[grid != REFERENCE]
        u = t - REFERENCE
        response = np.interp(t, x, y) - fit["reference_at_25"]
        design = np.column_stack((u, u**2))
        if step == 5:
            coefficients = np.linalg.lstsq(design, response, rcond=None)[0].tolist()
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
            scores[f"{step}C_{k}fold"] = dict(
                constant=constant, linear=line, quadratic=quadratic, improvement=min(constant, line) - quadratic
            )
        ####
    ####
    worst = min(s["improvement"] for s in scores.values())
    factor = SI[row["unit"]]
    a, b = [c * factor for c in coefficients]
    model = LinearThermalModel(
        AxisConfig(
            thermal_bias_coefficient=a, thermal_bias_quadratic_coefficient=b, reference_temperature_celsius=REFERENCE
        )
    )
    curve = [
        [t, float(fit["reference_at_25"] + np.asarray(model.evaluate(t).bias_offset)[0] / factor)]
        for t, _ in fit["curve"]
    ]
    return dict(
        coefficients=coefficients,
        coefficients_si=[a, b],
        curve=curve,
        scores=scores,
        worst_improvement=worst,
        clears_stroke=worst > row["half_stroke"]["y"],
    )
####




def sweep_gap(warm: dict, cool: dict) -> dict:
    """Compare absolute means before each branch is anchored at its own reference."""
    if any(warm[key] != cool[key] for key in ("device", "channel", "unit", "edition", "sha256")):
        raise ValueError("Incompatible sweep pair")
    ####
    if (warm["sweep"], cool["sweep"]) != ("Cold to hot", "Hot to cold"):
        raise ValueError("Expected heating followed by cooling")
    ####
    grid = np.arange(-20, 61, 5)
    traces = []
    for row in (warm, cool):
        x, y = np.asarray(sorted(row["series"]["Mean"]), dtype=float).T
        if x[0] > grid[0] or x[-1] < grid[-1]:
            raise ValueError("Incomplete sweep coverage")
        ####
        traces.append(np.interp(grid, x, y))
    ####
    gap = traces[1] - traces[0]
    ref = float(gap[grid == REFERENCE].item())
    return dict(
        figures=[warm["figure"], cool["figure"]],
        temperature_c=grid.tolist(),
        cooling_minus_warming=gap.tolist(),
        at_25=ref,
        minimum_possible_rms=rms(gap) / 2,
        centered_minimum_rms=rms(gap - ref) / 2,
        reading_scale=warm["half_stroke"]["y"] + cool["half_stroke"]["y"],
    )
####




def bias_studies() -> list[dict]:
    rows = json.loads((EVIDENCE / "bias_traces.json").read_text(encoding="utf-8"))
    for row in rows:
        target = row["device"]
        names = TARGETS.get(target, (target,))
        fit = screen(row)
        row["fit"] = fit
        row["curvature"] = curvature(row)
        row["quadratic_documents"] = {
            name: experiment(name, row, fit, quadratic=True) for name in names if row["curvature"]["clears_stroke"]
        }
        row["devices"] = names
        row["documents"] = {name: experiment(name, row, fit) for name in names if fit["status"] == "Experimental"}
    ####
    for warm in rows:
        if warm["sweep"] == "Cold to hot":
            (cool,) = [
                r
                for r in rows
                if r["device"] == warm["device"] and r["channel"] == warm["channel"] and r["sweep"] == "Hot to cold"
            ]
            warm["sweep_gap"] = sweep_gap(warm, cool)
        ####
    ####
    return rows
####




if __name__ == "__main__":
    directory = ROOT / "artifacts"
    directory.mkdir(exist_ok=True)
    data = bias_studies()
    with ZipFile(directory / "bias-study.zip", "w", compression=ZIP_DEFLATED) as bundle:
        for record in data:
            suffix = (record["sweep"] or "mean").lower().replace(" ", "-")
            for key, ending in (("documents", ""), ("quadratic_documents", "-quadratic")):
                for device, doc in record[key].items():
                    bundle.writestr(
                        f"{device}-{record['channel'].lower()}-{suffix}{ending}.json",
                        json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                    )
                ####
            ####
        ####
        bundle.writestr("bias-study.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        bundle.write(EVIDENCE / "bias.md", "bias.md")
    ####
####
