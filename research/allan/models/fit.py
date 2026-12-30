"""Constrained candidates from printed figures. Run python -m research.allan.models.fit."""

from typing import NamedTuple
import csv
from zlib import crc32
import numpy as np
from pydantic import BaseModel, ConfigDict
from research.allan.capture import figure_paths
from research import captures
from research.allan.capture.pulse_records import PulseFigure as PulseFigure
from examples.catalog.allan import density_covariance, ensemble, predictions
from examples.catalog.experiments import ou_variance
from imu_error_model import AxisConfig, ImuConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument, ProfileSource
from imu_error_model.processes import flicker_component_parameters

HERE = captures.DATA.parent
UNITS = {"°/h": np.pi / 648000, "µg": 9.80665e-6, "µm/s²": 1e-6}


class Figure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    devices: list[str]
    sensor: str
    sha256: str
    page: int
    revision: str
    figure: int
    condition: str
    unit: str
    frame_pt: tuple[float, float, float, float]
    log10_bounds: tuple[float, float, float, float]
    tau_s: list[float]
    values: dict[str, list[float]]
####


class Fit(BaseModel):
    figure: Figure | PulseFigure
    process: str
    sigma_si: float
    white_si: list[float]
    correlation_s: float | None
    train_tau_s: list[float]
    validation_tau_s: list[float]
    baseline_error: float
    white_error: float
    validation_error: float
    empirical_error: float | None = None
    simulation_vs_prediction: float | None = None
    boundary: bool
    accepted: bool
    analytical: dict[str, list[float]]
    simulation_tau_s: list[float] = []
    median: dict[str, list[float]] = {}
####


class Candidate(NamedTuple):
    loss: float
    correlation_s: float | None
    sigma_si: float
    deviation: np.ndarray
####


class FittedAxis(NamedTuple):
    config: AxisConfig
    diagnostics: Fit
####


def rms(ratio: np.ndarray | list[float]) -> float:
    """Log RMS in decades. Equal weights across axes and log-time samples."""
    return float(np.mean(np.log10(ratio) ** 2) ** 0.5)
####


def reference(axis: AxisConfig, tau: np.ndarray) -> np.ndarray:
    result = density_covariance(axis).diagonal()[:, None] / tau
    for time, std in zip(*flicker_component_parameters(axis), strict=True):
        result += ou_variance(tau, time, std[:, None] if np.ndim(std) else std)
    ####
    if np.any(axis.bias_random_walk_density):
        result += np.broadcast_to(axis.bias_random_walk_density, (3,))[:, None] ** 2 * tau / 3
    ####
    if np.any(axis.bias_std):
        v = np.broadcast_to(axis.bias_std, (3,))[:, None] ** 2
        result += v * (ou_variance(tau, axis.bias_correlation_time, 1.0) if axis.bias_correlation_time else tau / 3)
    ####
    return result
####


def fit(axis: AxisConfig, f: Figure | PulseFigure, *, prefix: int | None = None, span: float = 1.0) -> FittedAxis:
    """Use alternating samples by default or hold out a contiguous tail for sensitivity checks."""
    tau = np.array(f.tau_s)
    # No claim of axis-specific behavior for unlabeled ADIS16470 traces.
    y = np.array([f.values.get(a, f.values.get("unspecified")) for a in "XYZ"]) * UNITS[f.unit]
    q = density_covariance(axis).diagonal()
    white = q[:, None] / tau
    train = np.arange(len(tau)) % 2 == 0 if prefix is None else np.arange(len(tau)) < prefix
    # Keep the same time grid across splits. No held-out amplitudes enter the fit.
    lower = max(1.0, min(tau))
    upper = max(tau) / 2
    times = np.geomspace(lower, upper, 25)
    if span > 1:
        times = np.concatenate((times, np.geomspace(upper, upper * span, 25)[1:]))
    ####
    valid = ~train
    # Preserve published walk. Compare single additional stationary components.
    # Broad band is a fixed hypothesis, not an estimate of sensor bandwidth.
    bank = AxisConfig(
        flicker_bias_std=1.0,
        flicker_min_correlation_time=1.0,
        flicker_max_correlation_time=10000.0,
        flicker_components=16,
    )
    flicker = sum(ou_variance(tau, t, s) for t, s in zip(*flicker_component_parameters(bank), strict=True))
    best: Candidate | None = None
    for time in [None, *times]:
        shape = flicker if time is None else ou_variance(tau, time, 1.0)
        levels = np.geomspace(y[:, train].min() / 10, 10 * np.median(y[:, train][:, -3:]), 201)
        trials = white + levels[:, None, None] ** 2 * shape
        loss = np.mean(np.log10(trials[:, :, train] / y[:, train] ** 2) ** 2, axis=(1, 2))
        i = np.argmin(loss)
        if best is None or loss[i] < best.loss:
            best = Candidate(loss[i], time, levels[i], np.sqrt(trials[i]))
        ####
    ####
    if best is None:
        raise ValueError("No candidate coefficient grid")
    ####
    _, time, level, pred = best
    score = rms(pred[:, valid] / y[:, valid])
    base = rms(np.sqrt(reference(axis, tau))[:, valid] / y[:, valid])
    noise = rms(np.sqrt(white[:, valid]) / y[:, valid])
    # Screen on held-out points. Reject large residuals or marginal improvements.
    boundary = time in (lower, upper * span)
    accept = not boundary and score < 0.15 and score < 0.8 * min(noise, base)
    calibration = dict(
        white_noise_density=axis.white_noise_density,
        noise_covariance=axis.noise_covariance,
        measurement_range=axis.measurement_range,
        apply_clipping=False,
    )
    if time:
        calibration.update(bias_std=level, bias_correlation_time=time)
    else:
        calibration.update(
            flicker_min_correlation_time=bank.flicker_min_correlation_time,
            flicker_max_correlation_time=bank.flicker_max_correlation_time,
            flicker_components=bank.flicker_components,
            flicker_bias_std=level,
        )
    ####
    fitted = AxisConfig.model_validate(calibration)
    diagnostics = Fit(
        figure=f,
        process="Gauss–Markov" if time else "Finite-band flicker",
        sigma_si=level,
        white_si=np.sqrt(q).tolist(),
        correlation_s=time,
        train_tau_s=tau[train].tolist(),
        validation_tau_s=tau[valid].tolist(),
        baseline_error=base,
        white_error=noise,
        validation_error=score,
        boundary=boundary,
        accepted=accept,
        analytical={a: v.tolist() for a, v in zip("XYZ", pred / UNITS[f.unit], strict=True)},
    )
    return FittedAxis(fitted, diagnostics)
####


def frozen_figures() -> list[Figure | PulseFigure]:
    """Use the same original-scale readings for initial fits and subsequent qualification."""
    figures: list[Figure | PulseFigure] = [Figure.model_validate(f) for f in figure_paths.frozen_points()]
    figures.extend(PulseFigure.model_validate(f) for f in captures.read(HERE / "data/pulse_points.json"))
    return figures
####


def run() -> None:
    figures = frozen_figures()
    results = {}
    for name in sorted({n for f in figures for n in f.devices}):
        p = catalog[name].resolve()
        fits = {}
        axes = {}
        for f in figures:
            if name not in f.devices:
                continue
            ####
            attr = "gyroscope" if f.sensor == "gyro" else "accelerometer"
            axis, trial = fit(getattr(p.config, attr), f)
            fits[f.sensor] = trial
            axes[attr] = axis
        ####
        cfg = ImuConfig(**axes)
        dt = p.sample_period_s
        seed = crc32((name + "/figure-fit").encode())
        runs = ensemble(cfg, dt, seed)
        dev, _ = predictions(cfg, dt)
        for sensor, trial in fits.items():
            f = trial.figure
            factor = UNITS[f.unit] * (180 / np.pi if sensor == "gyro" else 1)
            ix = np.flatnonzero((np.array(runs.tau) >= min(f.tau_s)) & (np.array(runs.tau) <= max(f.tau_s)))
            trial.simulation_tau_s = np.array(runs.tau)[ix].tolist()
            residuals = []
            validation = []
            for a in "XYZ":
                channel = sensor.title() + " " + a
                median = np.array(runs.deviation[channel][1]) / factor
                trial.median[a] = median[ix].tolist()
                expected = np.interp(np.log(runs.tau)[ix], np.log(dev.tau), np.log(dev.values[channel])) - np.log(
                    factor
                )
                residuals.extend(median[ix] / np.exp(expected))
                if isinstance(f, PulseFigure):
                    # Interpolate simulation medians to observed ticks, never across missing pixels.
                    observed = np.array(f.tau_s)
                    use = (observed >= runs.tau[0]) & (observed <= runs.tau[-1])
                    estimated = np.exp(np.interp(np.log(observed[use]), np.log(runs.tau), np.log(median)))
                    validation.extend(estimated / np.asarray(f.values[a])[use])
                    continue
                ####
                # Evaluate the printed curve at empirical times only inside its support.
                validation.extend(
                    median[ix]
                    / np.exp(
                        np.interp(
                            np.log(runs.tau)[ix], np.log(f.tau_s), np.log(f.values.get(a, f.values.get("unspecified")))
                        )
                    )
                )
            ####
            trial.empirical_error = rms(validation)
            trial.simulation_vs_prediction = rms(residuals)
        ####
        image_sources = tuple(
            ProfileSource.model_validate({"url": t.figure.image_url, "date": "2026-12-25"})
            for t in fits.values()
            if isinstance(t.figure, PulseFigure)
        )
        document = ProfileDocument(
            model_name=p.model_name + "_FIGURE_FIT",
            sample_period_s=dt,
            metadata=p.metadata.model_copy(
                update={
                    "revision": "figure-fit-v1",
                    "sources": p.metadata.sources + image_sources,
                    "active": False,
                    "tags": (*(tag for tag in p.metadata.tags if tag != "white_noise_only"), "experimental_fit"),
                }
            ),
            **axes,
        )
        print(
            name,
            [
                (k, round(f.baseline_error, 3), round(f.validation_error, 3), f.process, f.accepted)
                for k, f in fits.items()
            ],
            flush=True,
        )
        results[name] = dict(
            baseline=p.config.model_dump(mode="json"),
            sample_period_s=dt,
            fits={k: v.model_dump() for k, v in fits.items()},
            seed=seed,
            runs=runs.runs,
            document=document.model_dump(mode="json") if all(v.accepted for v in fits.values()) else None,
        )
    ####
    from research.records import diagnostic_bytes, proposal

    proposal("fits.json").write_bytes(diagnostic_bytes(results))
####


def score_csv(results: dict) -> str:
    """Export the exact stationary screen from a reviewed or proposed fit."""
    from io import StringIO

    with StringIO() as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "device",
                "sensor",
                "figure",
                "min_s",
                "max_s",
                "process",
                "sigma_si",
                "correlation_s",
                "boundary",
                "baseline_log_rms",
                "white_log_rms",
                "fit_log_rms",
                "simulation_vs_figure_log_rms",
                "simulation_vs_fit_log_rms",
                "screen_pass",
                "exportable",
            ]
        )
        for name, data in results.items():
            for sensor, t in data["fits"].items():
                f = t["figure"]
                writer.writerow(
                    [
                        name,
                        sensor,
                        f.get("figure", f.get("image_url")),
                        min(f["tau_s"]),
                        max(f["tau_s"]),
                        t["process"],
                        t["sigma_si"],
                        t["correlation_s"],
                        t["boundary"],
                        t["baseline_error"],
                        t["white_error"],
                        t["validation_error"],
                        t["empirical_error"],
                        t["simulation_vs_prediction"],
                        t["accepted"],
                        bool(data["document"]),
                    ]
                )
            ####
        ####
        return stream.getvalue()
    ####
####


if __name__ == "__main__":
    run()
####
