"""Two-hour native checks and additive error propagation through 24 hours. Run python -m examples.qualification.horizon."""

import argparse
import hashlib
import csv
import json
from functools import lru_cache
from pathlib import Path
from zlib import crc32

import numpy as np

from imu_error_model import AxisConfig, catalog
from imu_error_model.analysis import allan_variance
from imu_error_model.processes import flicker_component_parameters, gauss_markov_parameters
from examples.catalog.allan import CHANNELS, density_covariance
from examples.catalog.experiments import ou_variance
from examples.qualification.horizon_native import ENGINE, continuous, fingerprint
from examples.qualification.horizon_native import TIMES as NATIVE_TIMES

# Keep the native checkpoint schedule independent of the aggregate projection grid.
TIMES = (*NATIVE_TIMES, 14400, 28800, 43200, 86400)

RUNS = 512
WINDOWS = 16
OUTPUT = Path("artifacts/horizon")


@lru_cache(maxsize=4096)
def transition(dt: float, count: int, time: float | None) -> tuple[np.ndarray, np.ndarray]:
    """Joint endpoint, integral and double integral for one unit-strength process.

    Zero time means independent white rate samples, None a free walk.
    Integrate each post-update sample as a constant rate over its interval.
    """
    if count < 1:
        raise ValueError("Empty interval")
    ####
    phi, q = (0.0, 1 / dt) if time == 0 else gauss_markov_parameters(1.0, time, dt)
    step = np.array([[phi, 0, 0], [dt * phi, 1, 0], [dt**2 * phi / 2, dt, 1]])
    gain = np.array([1.0, dt, dt**2 / 2])
    noise = np.outer(gain, gain) * q
    a, cov = np.eye(3), np.zeros((3, 3))
    while count:
        if count & 1:
            a, cov = step @ a, step @ cov @ step.T + noise
        ####
        count //= 2
        step, noise = step @ step, step @ noise @ step.T + noise
    ####
    return a, cov
####




def processes(axis: AxisConfig):
    white = density_covariance(axis)
    if white.any():
        yield "white", 0.0, white
    ####
    if np.any(axis.bias_std):
        yield (
            "drift" if axis.bias_correlation_time else "walk",
            axis.bias_correlation_time,
            np.diag(np.broadcast_to(axis.bias_std, 3) ** 2),
        )
    ####
    if np.any(axis.bias_random_walk_density):
        yield "walk", None, np.diag(np.broadcast_to(axis.bias_random_walk_density, 3) ** 2)
    ####
    for t, s in zip(*flicker_component_parameters(axis), strict=True):
        yield "flicker", float(t), np.eye(3) * s**2
    ####
####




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




def walk_sensitivity(windows: list[dict], dt: float) -> dict | None:
    """Counterfactual only. Match omitted walk variance to configured Allan variance at two hours."""
    anchor = next(w for w in windows if w["requested_s"] == 7200)
    if "walk" in anchor["variance"] or not any(anchor["sigma"][0]):
        return None
    ####

    def unit_variance(w: dict) -> np.ndarray:
        # Post-update walk. Adjacent Allan means give triangular innovation weights.
        count = w["native_samples"]
        _, cov = transition(dt, count, None)
        return np.array([dt * (2 * count**2 + 1) / (6 * count), cov[1, 1], cov[2, 2]])
    ####

    power = np.square(anchor["sigma"][0]) / unit_variance(anchor)[0]
    return dict(
        scope="Illustrative independent bias walk, zero initial state. Not fitted, a bound or a confidence interval.",
        anchor_s=anchor["tau_s"],
        driving_density_si_per_sqrt_s=np.sqrt(power).tolist(),
        windows=[
            dict(
                requested_s=w["requested_s"],
                tau_s=w["tau_s"],
                sigma=np.sqrt(np.square(w["sigma"]) + np.outer(unit_variance(w), power)).tolist(),
            )
            for w in windows if w["requested_s"] >= 7200
        ],
    )
####


def _moments(dt: float, count: int, time: float | None) -> tuple[np.ndarray, np.ndarray, list[float]]:
    """Return state loading, innovation covariance and unit Allan, integral and double-integral variances."""
    tau = dt * count
    a, q = transition(dt, count, time)
    # The OU state starts in stationarity. A walk starts at zero and its
    # starting level cancels between adjacent windows.
    col = a[:, 0]
    p = q + float(bool(time)) * np.outer(col, col)
    delta = col[1] * np.array([1.0, 0.0, 0.0]) - np.array([0.0, 1.0, 0.0])
    avar = (delta @ p @ delta + q[1, 1]) / (2 * tau**2)
    return col, q, [avar, p[1, 1], p[2, 2]]
####


def timing_study(axis: AxisConfig, dt: float, block: dict) -> list[dict]:
    """Replace only the stationary modes with one equally strong OU process per axis.

    These are two fixed illustrative correlation times for sensitivity to
    drift persistence. Do not combine rows or treat them as hardware limits.
    Each result contains the stationary rate RMS, total Allan deviation and
    total first-integral standard deviation, all in XYZ order and SI units.
    """
    stationary = ("drift", "flicker")
    terms = block["variance"]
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
        _, _, unit = _moments(dt, block["native_samples"], time)
        sigma = np.sqrt(other + np.outer(unit[:2], variance))
        ratios = [
            [float(x / y) if y > 0 and v > 0 else None for x, y, v in zip(row, ref, variance, strict=True)]
            for row, ref in zip(sigma, block["sigma"][:2], strict=True)
        ]
        cases.append(dict(correlation_s=time, stationary_rms_si=np.sqrt(variance).tolist(),
                          allan_si=sigma[0].tolist(), integral_si=sigma[1].tolist(),
                          allan_ratio=ratios[0], integral_ratio=ratios[1]))
    ####
    return cases
####


def window(axis: AxisConfig, dt: float, count: int, rng: np.random.Generator, runs: int = RUNS) -> dict:
    tau = dt * count
    rates = np.zeros((WINDOWS, runs, 3))
    startup = np.broadcast_to(axis.turn_on_bias_std, 3)
    offset = rng.normal(size=(runs, 3)) * startup
    position = offset * (tau**2 / 2)
    components = {"startup": np.outer([0.0, tau**2, tau**4 / 4], startup**2)}
    continuous_var = np.zeros(3)
    for key, time, spatial in processes(axis):
        col, q, moments = _moments(dt, count, time)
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
    return dict(
        tau_s=tau,
        native_samples=count,
        record_s=tau * WINDOWS,
        sigma=theory.tolist(),
        rms=empirical.tolist(),
        variance={k: v.tolist() for k, v in components.items()},
        continuous_deviation=np.sqrt(continuous_var).tolist(),
        allan_quantiles=np.quantile(np.sqrt(allan), [0.1, 0.5, 0.9], axis=0).tolist(),
        integral_quantiles=np.quantile(accumulated, [0.1, 0.5, 0.9], axis=0).tolist(),
        position_quantiles=np.quantile(position, [0.1, 0.5, 0.9], axis=0).tolist(),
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
    data = {}
    for i, (sensor, c) in enumerate([("accel", cfg.accelerometer), ("gyro", cfg.gyroscope)]):
        data[sensor] = [
            dict(window(c, dt, round(t / dt), np.random.default_rng([seed, i, t])), requested_s=t)
            for t in TIMES
        ]
        if index[name].identity.kind == "hardware":
            for block in data[sensor]:
                if sensitivity := timing_study(c, dt, block):
                    block["stationary_timing"] = sensitivity
                ####
            ####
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
        walk_sensitivity={
            sensor: walk_sensitivity(windows, dt) for sensor, windows in data.items()
        } if index[name].identity.kind == "hardware" else {},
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
    from imu_error_model.plugins import validate_catalog

    validate_catalog(index, website=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    summary = []
    comparisons = []
    for o in index.offerings():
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
