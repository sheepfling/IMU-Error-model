"""Assemble exploratory six-axis comparisons from the fixed-white search, never production defaults."""

from pathlib import Path
import json

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, window
from examples.catalog.cases import components, residual_metrics
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import figure_comparison, run_scenario
from research.allan.models.scenario_channels import with_dynamics


class IncompatibleTimes(ValueError):
    """The current AxisConfig shares one correlation time across a triad."""


def compare_windows(channels: dict[str, AxisConfig], dt: float) -> dict:
    """Check accumulated error and Allan deviation separately on the actual sample grid."""
    rng = np.random.default_rng(37419)
    records = {}
    for name, axis in channels.items():
        samples = []
        for seconds in (1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400):
            block = window(axis, dt, round(seconds / dt), rng)
            samples.append(
                dict(
                    seconds=block["tau_s"],
                    samples=block["native_samples"],
                    allan_deviation_si=block["sigma"][0],
                    empirical_deviation_si=block["rms"][0],
                    integral_sigma_si=block["sigma"][1],
                    empirical_integral_rms_si=block["rms"][1],
                )
            )
        records[name] = samples
    return dict(seed=37419, runs=RUNS, windows=WINDOWS, records=records)


def combine(base: AxisConfig, rows: list[dict]) -> AxisConfig:
    """Preserve the original white covariance. XYZ must share one representable drift time."""
    chosen = [r["candidates"][r["exploratory_choice"]] for r in rows]
    times = {r["correlation_s"] for r in chosen if r["correlation_s"] is not None}
    if len(times) > 1:
        raise IncompatibleTimes("Different GM correlation times across axes")

    def amplitudes(key):
        return tuple(r["amplitudes_si"].get(key, 0.0) for r in chosen)

    config = with_dynamics(
        base, flicker=amplitudes("F"), stationary=amplitudes("G"),
        correlation_s=next(iter(times), None), walk=amplitudes("R"),
    )
    for i, (r, trial) in enumerate(zip(rows, chosen, strict=True)):
        t = np.array(r["trace"]["tau_s"])
        prediction = np.sqrt(sum(components(config, t).values()))[i]
        np.testing.assert_allclose(prediction / r["trace"]["observed_si"], trial["predicted_over_reading"], rtol=1e-9)
    return config


def triads(data: dict) -> dict:
    """Return models keyed by exact device, with original study and screened residuals."""
    if data["design"]["version"] != 1:
        raise ValueError("Unexpected agreement study version")
    groups = {}
    for row in data["primary"]:
        device, profile, sensor, axis = row["key"].split("/")
        if (
            profile == "nominal"
            and axis in ("X", "Y", "Z")
            and not row["provisional"]
            and row.get("exploratory_choice")
        ):
            groups.setdefault(device, {})[sensor, axis] = row
    result = {}
    for device, records in groups.items():
        if len(records) != 6:
            continue
        p = catalog[device].resolve()
        old = run_scenario(device)
        channels = {}
        evidence = {}
        for key, name in (("gyro", "gyroscope"), ("accel", "accelerometer")):
            rows = [records[key, a] for a in "XYZ"]
            source = figure_comparison(device, sensor="gyro" if key == "gyro" else "accel")
            base = getattr(p.config, name)
            if (
                source is None
                or source.provisional
                or any(
                    np.any(v)
                    for v in (
                        base.bias_std,
                        base.bias_random_walk_density,
                        base.flicker_bias_std,
                        base.turn_on_bias_std,
                    )
                )
            ):
                raise ValueError("Recheck source and baseline dynamics")
            for a, row in zip("XYZ", rows, strict=True):
                tr = source.axes[a]
                if (
                    row["sha256"] != source.source_sha256
                    or AxisConfig.model_validate(row["parameters"]) != base
                    or tuple(row["trace"]["observed_si"]) != tr.observed_si
                    or tuple(row["trace"]["tau_s"]) != tr.tau_s
                    or row["sample_period_s"] != p.sample_period_s
                ):
                    raise ValueError("Stale figure or configuration")
            try:
                channels[name] = combine(base, rows)
            except IncompatibleTimes as exc:
                result[device] = {"withheld": str(exc)}
                break
            for i, row in enumerate(rows):
                t = np.asarray(row["trace"]["tau_s"])
                trial = row["candidates"][row["exploratory_choice"]]
                previous = None
                if old:
                    y = np.sqrt(sum(components(getattr(old.config, name), t).values()))[i]
                    previous = residual_metrics(y / row["trace"]["observed_si"])
                evidence[row["key"]] = dict(
                    url=source.url,
                    sha256=source.source_sha256,
                    condition=source.condition,
                    shared=source.shared_devices,
                    tau_s=t.tolist(),
                    gap_indices=row["gap_indices"],
                    shape=row["exploratory_choice"],
                    competing=row["competing_shapes"],
                    test=trial["held_out"],
                    tail=trial["tail"],
                    overall=trial["overall"],
                    existing_case=previous,
                    control=row["baseline"]["overall"],
                )
        else:
            metadata = p.metadata.model_dump()
            metadata.update(
                active=False,
                grade="Experimental comparison only",
                revision=f"{device} · fixed-white axis study v1",
                tags=["unqualified_run", "experimental", *(t for t in p.metadata.tags if "_technology_" in t)],
            )
            doc = ProfileDocument.model_validate(
                dict(
                    model_name=f"{device} · exploratory XYZ fit",
                    sample_period_s=p.sample_period_s,
                    metadata=metadata,
                    **channels,
                )
            )
            result[device] = dict(
                document=doc.model_dump(mode="json"),
                evidence=evidence,
                numerical_check=compare_windows(channels, p.sample_period_s),
                physical_run_limit_s=None,
                warning="Retrospective shape selection. No startup estimate. No independent duration validation. Outside sampled points the slow dynamics are assumptions.",
            )
    return result


if __name__ == "__main__":
    folder = Path("artifacts")
    result = triads(json.loads((folder / "curve-agreement.json").read_text()))
    (folder / "engineering-triads.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    for device, row in result.items():
        print(device, row.get("withheld", "experimental"))
