"""Cross-panel diagnostics for four physical devices with repeated characterization.

Learn from earlier observations on one panel. Check *all* the later readings
on that panel and on a distinct panel. Runs, averaging windows and readings
from the same paper need not be independent. No pooled coefficient becomes
a hardware setting, and we never assign axis identities to unnamed lines.
"""

from dataclasses import dataclass

import numpy as np

from imu_error_model import AxisConfig
from imu_error_model.qualification import AxisTrace, figure_comparison, profile_scope, repeated_studies
from imu_error_model.qualification.comparison import LOG_TOLERANCE
from research.allan.models.growth import candidate, components, solve
from research.allan.horizons import OUT, write


@dataclass(frozen=True)
class Panel:
    name: str
    source: str
    sha256: str
    traces: dict[str, AxisTrace]


@dataclass(frozen=True)
class Pair:
    device: str
    sensor: str
    axis: str
    training: Panel
    evaluation: Panel
    comparison: str

    @property
    def density(self):
        values = getattr(profile_scope(self.device), self.sensor).density_si
        if self.axis == "pooled":
            if len(set(values)) != 1:
                raise ValueError("Cannot compare an anisotropic prediction to unnamed axes")
            return values[0]
        return values["XYZ".index(self.axis)]


def supplementary(name):
    return {s.group: Panel(s.group, s.url, s.source_sha256, s.traces) for s in repeated_studies(name)}


def pairs():
    sensors = supplementary("ADIS16470")
    yield Pair(
        "ADIS16470",
        "gyro",
        "X",
        sensors["runs_X"],
        sensors["devices_X"],
        "20 runs on one unit to 12 units. Overlap of the first unit unknown.",
    )
    groups = supplementary("ICM-42688-P")
    yield Pair(
        "ICM-42688-P",
        "gyro",
        "pooled",
        groups["group1"],
        groups["group2"],
        "Devices 1–4 to 5–8 in one array, axis unspecified.",
    )
    for name, sensor, key in (
        ("bmi088", "accel", "poster"),
        ("icm_20948", "gyro", "gyro"),
        ("icm_20948", "accel", "accel"),
    ):
        fig = figure_comparison(name, sensor=sensor)
        pooled = name == "icm_20948"
        first = Panel(fig.title, fig.url, fig.source_sha256, fig.axes if pooled else {"X": fig.axes["X"]})
        yield Pair(
            name,
            sensor,
            "pooled" if pooled else "X",
            first,
            supplementary(name)[key],
            "XYZ at 100 Hz to a separate unlabeled triad at 1,800 Hz."
            if pooled
            else "X on one 100 Hz board to a different X-axis study.",
        )


def calibrate(traces, density, stop, model):
    """Fit only the time prefix. Refitting N explicitly replaces the selected white density."""
    points = sorted(
        (t, y) for line in traces.values() for t, y in zip(line.tau_s, line.observed_si, strict=True) if t <= stop
    )
    tau, obs = np.array(points).T
    if len(tau) < 6 or tau[-1] < 10 * tau[0]:
        raise ValueError("Insufficient training data")
    white = np.zeros_like(tau) if "N" in model else density**2 / tau
    fit = solve(tau, white[None, :], obs[None, :], np.ones(len(tau), dtype=bool), model)
    params = fit["amplitudes"]
    axis = candidate(AxisConfig(white_noise_density=params.get("N", density)), params, 1.0, fit["time"])
    # Reconstruct the whole prediction with the implementation's actual
    # flicker normalization and random-walk semantics, independent of the solver.
    expected = np.sqrt(sum(components(axis, tau).values()))[0]
    np.testing.assert_allclose(expected, fit["prediction"][0], rtol=1e-11, atol=0)
    return axis, {
        "train_points": len(tau),
        "train_first_s": tau[0],
        "train_last_s": tau[-1],
        "train_log_rms": fit["train"],
        "source_white_si": density,
        "white_si": axis.white_noise_density,
        "n_ratio": axis.white_noise_density / density,
        "flicker_target_si": params.get("F"),
        "bias_walk_si": params.get("R"),
        "stationary_drift_si": params.get("G"),
        "correlation_s": fit["time"],
        "at_grid_limit": fit["edge"],
    }


def scores(pair, stop, model):
    cfg, fit = calibrate(pair.training.traces, pair.density, stop, model)
    common = dict(
        device=pair.device,
        sensor=pair.sensor,
        axis=pair.axis,
        model=model,
        cutoff_s=stop,
        training=pair.training.name,
        training_source=pair.training.source,
        training_sha256=pair.training.sha256,
        **fit,
        comparison=pair.comparison,
    )
    for target, panel in (("later", pair.training), ("other", pair.evaluation)):
        for label, trace in panel.traces.items():
            tau = np.asarray(trace.tau_s)
            mask = tau > stop
            if not np.any(mask):
                continue
            obs = np.asarray(trace.observed_si)[mask]
            pred = np.sqrt(sum(components(cfg, tau[mask]).values()))[0]
            original = np.asarray(trace.predicted_si)[mask]
            err = np.log10(obs / pred)
            allowance = trace.reading_allowance_decades
            yield {
                **common,
                "check": target,
                "panel": panel.name,
                "source": panel.source,
                "source_sha256": panel.sha256,
                "trace": label,
                "held_out_s": tau[mask].tolist(),
                "measured_si": obs.tolist(),
                "predicted_si": pred.tolist(),
                "baseline_si": original.tolist(),
                "held_points": len(pred),
                "original_log_rms": float(np.sqrt(np.mean(np.log10(obs / original) ** 2))),
                "log_rms": float(np.sqrt(np.mean(err**2))),
                "max_abs_log_error": max(abs(err)),
                "all_later_points_close": bool(max(abs(err)) + allowance <= LOG_TOLERANCE),
                "measured_over_fit_min": float(min(obs / pred)),
                "measured_over_fit_max": float(max(obs / pred)),
                "allowance_decades": allowance,
            }


def aggregate(rows):
    for target in ("later", "other"):
        subset = [s for s in rows if s["check"] == target]
        if not subset:
            continue
        first = subset[0]
        log_rms = np.array([r["log_rms"] for r in subset])
        yield dict(
            device=first["device"],
            sensor=first["sensor"],
            axis=first["axis"],
            model=first["model"],
            cutoff_s=first["cutoff_s"],
            check=target,
            lines=len(subset),
            n_ratio=first["n_ratio"],
            original_median_log_rms=np.median([r["original_log_rms"] for r in subset]),
            median_log_rms=np.median(log_rms),
            worst_log_rms=max(log_rms),
            lines_close=sum(s["all_later_points_close"] for s in subset),
            measured_over_fit_min=min(s["measured_over_fit_min"] for s in subset),
            measured_over_fit_max=max(s["measured_over_fit_max"] for s in subset),
        )


def main():
    rows, summary = [], []
    for pair in pairs():
        for stop in (100, 700):
            for model in ("W", "F", "R", "G", "FR", "FG", "GR", "FGR", "N", "NF", "NFR", "NFGR"):
                batch = list(scores(pair, stop, model))
                rows.extend(batch)
                summary.extend(aggregate(batch))
    OUT.mkdir(parents=True, exist_ok=True)
    write(rows, OUT / "transfer.csv")
    write(summary, OUT / "transfer_summary.csv")
    print(f"{len(rows)} line comparisons in {len(summary)} groups.")


if __name__ == "__main__":
    main()
