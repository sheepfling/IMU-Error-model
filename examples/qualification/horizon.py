"""Two-hour native checks and additive error propagation through 24 hours. Run python -m examples.qualification.horizon."""

import argparse
import hashlib
import csv
import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import NotRequired, TypedDict
from zlib import crc32

import numpy as np

from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.analysis import allan_variance
from imu_catalog.qualification.transitions import (
    NativeMoments, NativeWindow, process_moments, processes, transition,
)
from examples.catalog.allan import CHANNELS, density_covariance as density_covariance
from examples.catalog.experiments import ou_variance
from examples.qualification.horizon_native import ENGINE, continuous, fingerprint
from examples.qualification.horizon_native import TIMES as NATIVE_TIMES

# Keep the native checkpoint schedule independent of the aggregate projection grid.
TIMES = (*NATIVE_TIMES, 14400, 28800, 43200, 86400)

RUNS = 512
WINDOWS = 16
OUTPUT = Path("artifacts/horizon")


def root(cov: np.ndarray) -> np.ndarray:
    # Normalize mixed physical dimensions before factoring a possibly singular covariance.
    scale = np.sqrt(np.diag(cov))
    scale[scale == 0] = 1
    normal = cov / np.outer(scale, scale)
    w, v = np.linalg.eigh((normal + normal.T) / 2)
    if min(w) < -1e-9:
        raise ValueError("Invalid aggregate covariance")
    ####
    return scale[:, None] * v * np.sqrt(w.clip(min=0))
####




def walk_sensitivity(windows: Mapping[int, "EnsembleWindow"], dt: float) -> dict | None:
    """Counterfactual only. Match omitted walk variance to configured Allan variance at two hours."""
    anchor = windows[7200]
    if "walk" in anchor.variance or not any(anchor.allan_deviation):
        return None
    ####

    def unit_variance(w: EnsembleWindow) -> np.ndarray:
        # Post-update walk. Adjacent Allan means give triangular innovation weights.
        count = w.native_samples
        _, cov = transition(dt, count, None)
        return np.array([dt * (2 * count**2 + 1) / (6 * count), cov[1, 1], cov[2, 2]])
    ####

    power = np.square(anchor.allan_deviation) / unit_variance(anchor)[0]
    return dict(
        scope="Illustrative independent bias walk, zero initial state. Not fitted, a bound or a confidence interval.",
        anchor_s=anchor.tau_s,
        driving_density_si_per_sqrt_s=np.sqrt(power).tolist(),
        windows=[
            dict(
                requested_s=requested,
                tau_s=w.tau_s,
                sigma=np.sqrt(np.square(w.sigma) + np.outer(unit_variance(w), power)).tolist(),
            )
            for requested, w in windows.items() if requested >= 7200
        ],
    )
####


class TimingTrial(TypedDict):
    """XYZ projections under one drift time. Ratios are absent for axes without stationary bias."""

    correlation_s: int
    stationary_rms_si: list[float]
    allan_si: list[float]
    integral_si: list[float]
    allan_ratio: list[float | None]
    integral_ratio: list[float | None]
####


class WindowReport(NativeWindow):
    """Simulated moments. Quantile rows are P10, median and P90 in XYZ order."""

    record_s: float
    rms: list[list[float]]
    continuous_deviation: list[float]
    allan_quantiles: list[list[float]]
    integral_quantiles: list[list[float]]
    position_quantiles: list[list[float]]
    requested_s: NotRequired[int]
    stationary_timing: NotRequired[list[TimingTrial]]
####


def timing_study(axis: AxisConfig, dt: float, block: NativeMoments) -> list[TimingTrial]:
    """Replace only the stationary modes with one equally strong OU process per axis.

    These are two fixed illustrative correlation times for sensitivity to
    drift persistence. Do not combine rows or treat them as hardware limits.
    Each result contains the stationary rate RMS, total Allan deviation and
    total first-integral standard deviation, all in XYZ order and SI units.
    """
    stationary = ("drift", "flicker")
    terms = block.variance
    if not any(name in terms for name in stationary):
        return []
    ####
    variance = np.zeros(3)
    for key, _, covariance in processes(axis):
        if key in stationary:
            variance += np.diag(covariance)
        ####
    ####
    if not variance.any():
        return []
    ####
    # Keep the actual startup, white and walk terms, even when walk
    # and stationary drift coexist. No new independent variance is added.
    other = sum((np.asarray(v)[:2] for k, v in terms.items() if k not in stationary), np.zeros((2, 3)))
    cases = []
    for time in (3600, 43200):
        unit = process_moments(dt, block.native_samples, time).variance
        sigma = np.sqrt(other + np.outer(unit[:2], variance))
        ratios = [
            [float(x / y) if y > 0 and v > 0 else None for x, y, v in zip(row, ref, variance, strict=True)]
            for row, ref in zip(sigma, block.sigma[:2], strict=True)
        ]
        cases.append(TimingTrial(correlation_s=time, stationary_rms_si=np.sqrt(variance).tolist(),
                          allan_si=sigma[0].tolist(), integral_si=sigma[1].tolist(),
                          allan_ratio=ratios[0], integral_ratio=ratios[1]))
    ####
    return cases
####


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class EnsembleWindow(NativeMoments):
    """Exact model moments and sampled results for independent paths on the same native grid.

    RMS matrices have Allan, integral and double integral rows. Quantiles have
    10th, 50th and 90th percentile rows, with axes in XYZ order throughout.
    """

    record_s: float
    rms: np.ndarray
    continuous_deviation: np.ndarray
    allan_quantiles: np.ndarray
    integral_quantiles: np.ndarray
    position_quantiles: np.ndarray
####


def simulate_window(axis: AxisConfig, dt: float, count: int, rng: np.random.Generator,
                    runs: int = RUNS) -> EnsembleWindow:
    """Simulate adjacent exact native blocks and check empirical second moments against theory."""
    if count < 1 or runs < 1 or not np.isfinite(dt) or dt <= 0:
        raise ValueError("Expected positive sample count, runs and finite sample period")
    ####
    tau = dt * count
    rates = np.zeros((WINDOWS, runs, 3))
    startup = np.broadcast_to(axis.turn_on_bias_std, 3)
    offset = rng.normal(size=(runs, 3)) * startup
    position = offset * (tau**2 / 2)
    components = {"startup": np.outer([0.0, tau**2, tau**4 / 4], startup**2)}
    continuous_var = np.zeros(3)
    for key, time, spatial in processes(axis):
        col, q, moments = process_moments(dt, count, time)
        stationary = float(bool(time))
        var = np.diag(spatial)
        components.setdefault(key, np.zeros((3, 3)))[:] += np.outer(moments, var)
        factor = tau / 3 if time is None else 1 / tau if time == 0 else ou_variance(np.array([tau]), time, 1.0)[0]
        continuous_var += var * factor
        # Independent paths, retaining the endpoint between successive windows.
        spatial_root = root(spatial)
        start = (rng.standard_normal((runs, 3)) @ spatial_root.T) * stationary
        draws = rng.standard_normal((WINDOWS, runs, 3, 3))
        jumps = (root(q) @ draws) @ spatial_root.T
        for i, jump in enumerate(jumps):
            rates[i] += (col[1] * start + jump[:, 1]) / tau
            if not i:
                position += col[2] * start + jump[:, 2]
            ####
            start = col[0] * start + jump[:, 0]
        ####
    ####
    _, av = allan_variance(rates.reshape(WINDOWS, -1), tau, [1])
    allan = av.reshape(runs, 3)
    accumulated = (rates[0] + offset) * tau
    theory = np.sqrt(sum(components.values()))
    empirical = np.sqrt([allan.mean(axis=0), (accumulated**2).mean(axis=0), (position**2).mean(axis=0)])
    # Each path's squared outputs are Gaussian quadratic forms. The rank-one
    # case bounds their relative variance by 2 even with correlated differences.
    relative = np.divide(empirical**2 - theory**2, theory**2, out=np.zeros_like(theory), where=theory > 0)
    if np.any((theory == 0) & (empirical != 0)) or np.max(np.abs(relative)) > 6 * np.sqrt(2 / runs):
        raise ValueError("Ensemble versus analytical variance outside regression tolerance")
    ####
    return EnsembleWindow(
        tau_s=tau, native_samples=count, record_s=tau * WINDOWS, sigma=theory, rms=empirical, variance=components,
        continuous_deviation=np.sqrt(continuous_var),
        allan_quantiles=np.quantile(np.sqrt(allan), [0.1, 0.5, 0.9], axis=0),
        integral_quantiles=np.quantile(accumulated, [0.1, 0.5, 0.9], axis=0),
        position_quantiles=np.quantile(position, [0.1, 0.5, 0.9], axis=0),
    )
####


def window(axis: AxisConfig, dt: float, count: int, rng: np.random.Generator, runs: int = RUNS) -> WindowReport:
    """Return the established JSON fields for a simulated window.

    Each matrix lists Allan, integral and double integral by XYZ. Variance keys identify
    included processes. Quantile rows give the 10th, 50th and 90th percentiles.
    """
    return export_window(simulate_window(axis, dt, count, rng, runs))
####


def export_window(values: EnsembleWindow) -> WindowReport:
    """Serialize native moments, ensemble RMS and quantiles in the same XYZ order."""
    return WindowReport(
        tau_s=values.tau_s, native_samples=values.native_samples, record_s=values.record_s,
        sigma=values.sigma.tolist(), rms=values.rms.tolist(),
        variance={k: v.tolist() for k, v in values.variance.items()},
        continuous_deviation=values.continuous_deviation.tolist(),
        allan_quantiles=values.allan_quantiles.tolist(), integral_quantiles=values.integral_quantiles.tolist(),
        position_quantiles=values.position_quantiles.tolist(),
    )
####


@lru_cache(maxsize=1)
def studies() -> dict:
    return json.loads((Path(__file__).resolve().parents[2] / "research/allan/reviewed/fits.json").read_bytes())
####




def support(name: str, sensor: str, cfg: AxisConfig) -> dict | None:
    """Compare only actual digitized readings, never extend a trace to two hours."""
    if name not in studies():
        return None
    ####
    f = studies()[name]["fits"][sensor]["figure"]
    tau = np.array(f["tau_s"])
    use = (tau >= 300) & (tau <= 7200)
    t = tau[use]
    if t.size < 2:
        return None
    ####
    variance = np.zeros((len(t), 3))
    for kind, time, cov in processes(cfg):
        shape = t / 3 if time is None else 1 / t if time == 0 else ou_variance(t, time, 1.0)
        variance += np.outer(shape, np.diag(cov))
    ####
    unit = {"°/h": np.pi / 648000, "µg": 9.80665e-6, "µm/s²": 1e-6}[f["unit"]]
    axes = {}
    for label, values in f["values"].items():
        y = np.array(values)[use] * unit
        if label == "unspecified" and not np.all(variance == variance[:, 0, None]):
            continue
        ####
        prediction = np.sqrt(variance[:, 0 if label == "unspecified" else "XYZ".index(label)])
        if np.all(prediction > 0):
            axes[label] = {
                "figure_over_prediction": float(y[-1] / prediction[-1]),
                "figure_ratio": float(y[-1] / y[0]),
                "model_ratio": float(prediction[-1] / prediction[0]),
                "log_rms": float(np.sqrt(np.mean(np.log10(prediction / y) ** 2))),
            }
        ####
    ####
    return dict(
        axes=axes,
        first_s=t[0],
        last_s=t[-1],
        points=len(t),
        max_s=tau[-1],
        sha256=f["sha256"],
        condition=f["condition"],
        devices=f["devices"],
    )
####




def qualify(index, offering, cache: bool) -> dict:
    name, profile = offering.device, offering.profile
    draw = 117 if offering.requires_seed else None
    resolved = index[name].resolve(profile, seed=draw)
    dt, cfg = resolved.sample_period_s, resolved.config
    seed = crc32((name + "/" + profile).encode())
    path = Path("artifacts/native-horizon") / f"{name}-{profile}.json"
    native = json.loads(path.read_bytes()) if cache and path.exists() else {}
    if native.get("config_key") != fingerprint(cfg, dt, seed):
        native = continuous(cfg, dt, seed)
    ####
    data, sensitivity = {}, {}
    for i, (sensor, c) in enumerate([("accel", cfg.accelerometer), ("gyro", cfg.gyroscope)]):
        windows = {
            t: simulate_window(c, dt, round(t / dt), np.random.default_rng([seed, i, t]))
            for t in TIMES
        }
        hardware = index[name].identity.kind == "hardware"
        if hardware:
            sensitivity[sensor] = walk_sensitivity(windows, dt)
        ####
        data[sensor] = []
        for requested, values in windows.items():
            row = export_window(values)
            row["requested_s"] = requested
            if hardware and (trials := timing_study(c, dt, values)):
                row["stationary_timing"] = trials
            ####
            data[sensor].append(row)
        ####
    ####
    candidate = None
    study = studies().get(name)
    if profile == "nominal" and study and study["document"] and study["baseline"] == cfg.model_dump(mode="json"):
        # Keep experimental alternatives separate. No startup or full-chain claim.
        candidate = {}
        for i, (sensor, field) in enumerate([("accel", "accelerometer"), ("gyro", "gyroscope")]):
            fitted = AxisConfig.model_validate(study["document"][field])
            candidate[sensor] = dict(
                support=support(name, sensor, fitted),
                config=fitted.model_dump(mode="json"),
                two_hour=window(fitted, dt, round(7200 / dt), np.random.default_rng([seed, i, 7200, 1])),
            )
        ####
    ####
    # Q3 covers numerical behavior under this protocol only.
    return dict(
        qualification="Q3 · zero-input simulation",
        engine_sha256=ENGINE,
        numpy_version=np.__version__,
        source_revision=resolved.metadata.revision,
        sources=[str(s.url) for s in resolved.metadata.sources],
        candidate=candidate,
        version=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        support={
            sensor: support(name, sensor, c) for sensor, c in (("gyro", cfg.gyroscope), ("accel", cfg.accelerometer))
        },
        device=name,
        profile=profile,
        draw_seed=draw,
        sample_period_s=dt,
        noise_basis=offering.noise_evidence.value,
        native=native,
        windows=data,
        walk_sensitivity=sensitivity,
        runs=RUNS,
        blocks=WINDOWS,
        config=cfg.model_dump(mode="json"),
        scope="Zero input, no thermal stimulus. Native SI outputs include startup and electronics. Ensembles precede clipping and quantization. Per-axis results, no navigation solution.",
        order=["Allan deviation (SI rate)", "Integrated error (m/s or rad)", "Double integral (m or rad s)"],
        quantiles=[0.1, 0.5, 0.9],
        seed_rule="NumPy default_rng([native seed, sensor index accel=0 gyro=1, nominal seconds]). Append 1 for the inactive figure fit.",
    )
####




def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include", action="append", type=Path, default=[])
    parser.add_argument("--plugin", action="append", default=[])
    parser.add_argument("--reuse-native", action="store_true")
    args = parser.parse_args()
    index = catalog
    for package in args.include:
        index = index.with_package(package)
    ####
    index = index.with_plugins(*args.plugin)
    from imu_catalog.plugins import validate_catalog

    validate_catalog(index, website=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    summary = []
    comparisons = []
    for o in index.configured_offerings():
        doc = qualify(index, o, args.reuse_native)
        (OUTPUT / f"{o.device}-{o.profile}.json").write_text(json.dumps(doc, allow_nan=False), encoding="utf-8")
        for sensor, trace in doc["support"].items():
            if not trace:
                continue
            ####
            for axis, reading in trace["axes"].items():
                j = 0 if axis == "unspecified" else "XYZ".index(axis)
                alternative = doc["candidate"][sensor] if doc["candidate"] else None
                final = doc["windows"][sensor][TIMES.index(7200)]
                comparisons.append(
                    [
                        o.device,
                        o.profile,
                        sensor,
                        axis,
                        trace["sha256"],
                        trace["first_s"],
                        trace["last_s"],
                        trace["max_s"],
                        trace["max_s"] >= 7200,
                        reading["figure_ratio"],
                        reading["model_ratio"],
                        reading["log_rms"],
                        final["sigma"][0][j],
                        final["rms"][0][j],
                        alternative["two_hour"]["sigma"][0][j] if alternative else "",
                    ]
                )
            ####
        ####
        for i, channel in enumerate(CHANNELS):
            j = i % 3
            for w in doc["windows"]["gyro" if i >= 3 else "accel"]:
                summary.append(
                    [
                        o.device,
                        o.profile,
                        channel,
                        w["tau_s"],
                        w["sigma"][0][j],
                        w["rms"][0][j],
                        w["sigma"][1][j],
                        w["rms"][1][j],
                        w["sigma"][2][j] if i < 3 else "",
                        w["rms"][2][j] if i < 3 else "",
                    ]
                )
            ####
        ####
    ####
    with (OUTPUT / "summary.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "device",
                "profile",
                "channel",
                "tau_s",
                "allan_si",
                "mc_allan_si",
                "integral_sigma_si",
                "mc_integral_rms_si",
                "position_sigma_m",
                "mc_position_rms_m",
            ]
        )
        writer.writerows(summary)
    ####
    with (OUTPUT / "figure-comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "device",
                "profile",
                "sensor",
                "axis",
                "figure_sha256",
                "compare_from_s",
                "compare_to_s",
                "figure_max_s",
                "figure_spans_2h",
                "figure_end_over_start",
                "model_end_over_start",
                "log10_rms",
                "predicted_2h_si",
                "simulated_2h_si",
                "experimental_2h_si",
            ]
        )
        writer.writerows(comparisons)
    ####
    print(len(summary), "axis-horizon checks")
####




if __name__ == "__main__":
    main()
####
