"""Reproduce the offline numerical qualification for every advertised estimate."""

import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from zlib import crc32

import numpy as np
from pydantic import BaseModel

from imu_error_model import AxisConfig, ImuConfig, ImuModel
from imu_catalog import catalog
from imu_error_model.analysis import allan_deviation
from imu_error_model.processes import flicker_component_parameters

COUNT = 16384
CLUSTERS = (1, 4, 16)
OUTPUT = Path("artifacts/qualification")


class BiasCheck(BaseModel):
    resets: int
    worst_std_error: float
    worst_correlation_error: float
####


def check_bias(config: ImuConfig, seed: int) -> BiasCheck | None:
    """Exercise the two run-level draws and a finite-lag transition for each axis."""
    a, g = config.accelerometer, config.gyroscope
    target = np.repeat([a.turn_on_bias_std, g.turn_on_bias_std, a.bias_std, g.bias_std], 3)
    if not target.any():
        return None
    ####
    if not a.bias_correlation_time or not g.bias_correlation_time:
        raise ValueError("need finite OU times for both triads")
    ####
    lag = min(a.bias_correlation_time, g.bias_correlation_time)
    rho = np.exp(-lag / np.repeat([a.bias_correlation_time, g.bias_correlation_time], 3))
    model = ImuModel(config, rng=np.random.default_rng([seed, 1]))
    count = 2048
    draws = np.empty((count, 12))
    later = np.empty((count, 6))
    for index in range(count):
        model.reset()
        model.measure(0.0, np.zeros(3), np.eye(3))
        before = model.snapshot()
        model.measure(lag, np.zeros(3), np.eye(3))
        after = model.snapshot()
        draws[index] = (
            *before.accelerometer_turn_on_bias,
            *before.gyroscope_turn_on_bias,
            *before.accelerometer_bias,
            *before.gyroscope_bias,
        )
        later[index] = (*after.accelerometer_bias, *after.gyroscope_bias)
        if (
            before.accelerometer_turn_on_bias != after.accelerometer_turn_on_bias
            or before.gyroscope_turn_on_bias != after.gyroscope_turn_on_bias
        ):
            raise ValueError("turn-on offsets changed within a run")
        ####
    ####
    np.testing.assert_allclose(draws.std(axis=0), target, rtol=0.10)
    np.testing.assert_allclose(later.std(axis=0), target[6:], rtol=0.10)
    normalized = draws / target
    np.testing.assert_allclose(normalized.mean(axis=0), 0, atol=0.11)
    correlation = np.corrcoef(np.column_stack((draws, later)), rowvar=False)
    expected = np.eye(18)
    expected[6:12, 12:] = expected[12:, 6:12] = np.diag(rho)
    np.testing.assert_allclose(correlation, expected, atol=0.12)
    return BiasCheck(
        resets=count,
        worst_std_error=float(
            max(np.max(abs(normalized.std(axis=0) - 1)), np.max(abs(later.std(axis=0) / target[6:] - 1)))
        ),
        worst_correlation_error=float(np.max(abs(correlation - expected))),
    )
####


class Run(BaseModel):
    config: ImuConfig
    sample_count: int
    cluster_sizes: tuple[int, ...]
    bias: BiasCheck | None
    device: str
    profile: str
    period_s: float
    seed: int
    expected_combined: list[list[float]]
    combined_error: float
    density_si: list[float]
    white_deviation: list[list[float]]
    combined_deviation: list[list[float]]
    combined_mean: list[float]
    worst_relative_error: float
####


def density(axis: AxisConfig) -> np.ndarray:
    """Return marginal XYZ densities in SI. Cross-axis terms remain in the simulated covariance."""
    if axis.noise_covariance is None:
        return np.full(3, axis.white_noise_density)
    ####
    return np.sqrt(np.maximum(np.diag(axis.noise_covariance), 0.0))
####


def isolate(axis: AxisConfig) -> AxisConfig:
    return AxisConfig(white_noise_density=axis.white_noise_density, noise_covariance=axis.noise_covariance)
####


def theoretical(axis: AxisConfig, dt: float) -> np.ndarray:
    """Adjacent cluster means for sampled OU states and end-of-step walks."""
    times, scales = flicker_component_parameters(axis)
    components = list(zip(times, scales))
    walk = np.asarray(axis.bias_random_walk_density)
    if axis.bias_correlation_time is not None:
        components.append((axis.bias_correlation_time, np.asarray(axis.bias_std)))
    elif np.any(axis.bias_std):
        walk = np.asarray(axis.bias_std)
    ####
    estimates = []
    for size in CLUSTERS:
        lag = np.abs(np.subtract.outer(np.arange(size), np.arange(size)))
        variance = density(axis) ** 2 / (size * dt)
        # Sum squared triangular innovation weights of adjacent means.
        variance += walk**2 * dt * (2 * size**2 + 1) / (6 * size)
        for time, scale in components:
            # Symmetry permits averaging both cross-block directions.
            corr = np.exp(-np.arange(2 * size) * dt / time)
            variance += scale**2 * np.mean(corr[lag] - (corr[size + lag] + corr[size - lag]) / 2)
        ####
        estimates.append(np.sqrt(variance))
    ####
    return np.asarray(estimates)
####


def record(config: ImuConfig, dt: float, seed: int, count: int = COUNT) -> np.ndarray:
    model = ImuModel(config, rng=np.random.default_rng(seed))
    rotation = np.eye(3)
    model.measure(0.0, np.zeros(3), rotation)
    samples = np.empty((count, 6))
    for i in range(count):
        t = (i + 1) * dt
        output = model.measure(t, np.array([0.0, 0.0, 9.80665 * t]), rotation).to_si(config)
        samples[i, :3] = output.acceleration
        samples[i, 3:] = output.angular_rate
    ####
    np.testing.assert_equal(np.isfinite(samples).all(), True)
    return samples
####


def run(key: tuple[str, str]) -> Run:
    name, profile = key
    device = catalog[name]
    resolved = device.resolve(profile, seed=117 if profile == "stochastic" else None)
    dt, config = resolved.sample_period_s, resolved.config
    accel, gyro = config.accelerometer, config.gyroscope
    white = ImuConfig(accelerometer=isolate(accel), gyroscope=isolate(gyro))
    expected = np.concatenate((density(accel), density(gyro)))
    seed = crc32(name.encode())
    samples = record(config, dt, seed)
    _, combined = allan_deviation(samples, dt, CLUSTERS, overlapping=True)
    isolated = samples if config == white else record(white, dt, seed)
    tau, deviation = allan_deviation(isolated, dt, CLUSTERS, overlapping=True)
    target = expected / np.sqrt(tau[:, None])
    error = np.abs(deviation - target)
    np.testing.assert_allclose(deviation, target, rtol=0.12, atol=1e-9, err_msg=str(key))
    predicted = np.column_stack((theoretical(accel, dt), theoretical(gyro, dt)))
    np.testing.assert_allclose(combined, predicted, rtol=0.12, atol=1e-9, err_msg=str(key))
    relative = np.divide(abs(combined - predicted), predicted, where=predicted > 0, out=np.zeros_like(predicted))
    if name == "ideal":
        np.testing.assert_allclose(samples, np.broadcast_to([0, 0, 9.80665, 0, 0, 0], samples.shape), atol=1e-9)
    ####
    return Run(
        config=config, sample_count=COUNT, cluster_sizes=CLUSTERS,
        bias=check_bias(config, seed),
        device=name,
        profile=profile,
        period_s=dt,
        seed=seed,
        expected_combined=predicted.tolist(),
        combined_error=float(np.max(relative)),
        density_si=expected.tolist(),
        white_deviation=deviation.tolist(),
        combined_deviation=combined.tolist(),
        combined_mean=samples.mean(axis=0).tolist(),
        worst_relative_error=float(np.max(np.divide(error, target, where=target > 0, out=np.zeros_like(error)))),
    )
####


def basis(name: str, profile: str) -> str:
    """Describe what a passing run can establish about the source row."""
    device = catalog[name]
    if device.identity.family == "iphone" or "lidar_research" in device.resolve().metadata.tags:
        return device.estimates[profile].description
    ####
    if profile == "random_walk" or (name == "ICM-42688-P" and profile == "band_density"):
        return catalog[name].estimates[profile].description
    ####
    if name.startswith("ADIS"):
        if name.startswith("ADIS16505"):
            return "Typical walk only. Rev C p4 gyro density rows misaligned."
        ####
        if name == "ADIS16470":
            return "Combined scenario. Temperature errors used for startup. Drift and flicker assumed."
        ####
        return "Typical walk" if profile == "nominal" else "Band density sensitivity"
    ####
    if name.startswith("sbg_"):
        if name == "sbg_pulse_40" and profile == "nominal":
            return "V1 support-table densities and calibration magnitudes. Accelerometer startup unresolved."
        ####
        return "Support table by generation. No ordering code verified."
    ####
    if name.startswith("hg1700"):
        if name == "hg1700ag58":
            return "NovAtel D10152 v15, p. 2. Equal share of combined bias variance per process."
        ####
        return "Maximum walks. Equal share of combined bias variance per process. Mode unverified."
    ####
    if name.startswith("hg5700"):
        return "Grade row. Bias values used as startup and stationary sigma proxies."
    ####
    if name == "hg9900":
        return "Product-page walks, repeatability and stability proxies. Scale limits as stress points. Suffix unverified."
    ####
    if name.startswith("hg"):
        return "Grade row. White only."
    ####
    if name == "ICM-42688-P":
        return "Rev 1.8 Tables 1–2, XYZ densities at 10 Hz. Assumed drift."
    ####
    if name == "trimble_gs520":
        return "Documented ranges. Assumed stochastic envelope."
    ####
    if name.startswith(("trimble_", "cat_")):
        return "GS520 proxy. No verified device-specific noise."
    ####
    if name in {"ideal", "human"}:
        return "Nonhardware reference"
    ####
    raise ValueError(f"Review new model {name}")
####


def summary(results: list[Run], path: Path) -> None:
    """Export human-readable provenance and the measured worst axis for every run."""
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "Device",
                "Profile",
                "Model",
                "Identifiers (see evidence)",
                "Condition",
                "Revision",
                "Basis",
                "Hz",
                "Accel range m/s²",
                "Gyro range deg/s",
                "Accel noise SI XYZ",
                "Gyro noise SI XYZ",
                "Accel startup mg",
                "Gyro startup deg/h",
                "Accel GM µg",
                "Gyro GM deg/h",
                "Accel tau s",
                "Gyro tau s",
                "Seed",
                "White error %",
                "Combined error %",
                "Reset count",
                "Max SD error %",
                "Max correlation error",
                "Public reference",
                "Dated PDF (may differ)",
            ]
        )
        for result in results:
            name, profile = result.device, result.profile
            device = catalog[name]
            resolved = device.resolve(profile, seed=117 if profile == "stochastic" else None)
            a, g = resolved.config.accelerometer, resolved.config.gyroscope
            spec = device.estimates.get(profile, device.estimates["nominal"]).published or device.published
            source = spec.source if spec else None
            original = spec.original if spec else None
            condition = "Stationary simulation"
            if original:
                condition = f"{original.condition.value}, {original.walk_statistic}"
                if original.temperature_bounds_c:
                    condition += f" {original.temperature_bounds_c} °C"
                ####
            elif name.startswith("ADIS"):
                condition = "10–40 Hz sensitivity" if profile == "band_density" else "Typical 1σ"
            elif name in {"iphone_4", "iphone_13_pro"}:
                condition = "Eight-hour static phone study"
            elif name == "iphone_xr":
                condition = "Four-hour static phone study"
            elif profile == "huang_experimental":
                condition = "Huang et al., Table III. 12 h stationary board study at 100 Hz"
            elif name.startswith("sbg_"):
                condition = (
                    "Constant temperature Allan"
                    if profile == "random_walk" or (profile == "nominal" and name != "sbg_pulse_40")
                    else "Density sensitivity"
                )
            elif name.startswith("hg5700"):
                condition = "Full temperature −54 to 85 °C"
            elif name.startswith("hg1700"):
                condition = "Walk maxima" if profile == "random_walk" else (
                    "UIMU, 100 Hz, combined bias 1σ" if name == "hg1700ag58" else "Walk maxima, combined bias 1σ"
                )
            elif name == "ICM-42688-P":
                condition = "25 °C, 10 Hz density"
            elif name == "hg9900":
                condition = "300 Hz configuration, product-page walks"
            ####
            study = device.identity.family == "iphone" or profile in ("m3dgr_experimental", "huang_experimental")
            documents = device.sources(profile) if study else device.documentation
            public = source or next(iter(documents), None)
            if name.startswith("hg1700") and profile == "random_walk":
                public = next(s for s in device.documentation if s.snapshot_url)
            ####
            if name == "hg1700ag58" and profile == "nominal":
                public = next(s for s in device.documentation if str(s.url).endswith("/HG1700-SPAN58.pdf"))
            ####
            archived = next((s.snapshot_url for s in documents if s.snapshot_url), None)
            bias = result.bias
            writer.writerow(
                [
                    name,
                    profile,
                    device.identity.model_name,
                    " / ".join(p.number for p in device.identity.part_numbers),
                    condition,
                    source.revision if source else resolved.metadata.revision,
                    basis(name, profile),
                    round(1 / result.period_s, 5),
                    a.measurement_range,
                    np.degrees(g.measurement_range) if g.measurement_range else None,
                    " ".join(f"{v:.10g}" for v in result.density_si[:3]),
                    " ".join(f"{v:.10g}" for v in result.density_si[3:]),
                    np.asarray(a.turn_on_bias_std) * 1000 / 9.80665,
                    np.degrees(g.turn_on_bias_std) * 3600,
                    np.asarray(a.bias_std) * 1e6 / 9.80665,
                    np.degrees(g.bias_std) * 3600,
                    a.bias_correlation_time,
                    g.bias_correlation_time,
                    result.seed,
                    round(100 * result.worst_relative_error, 5),
                    round(100 * result.combined_error, 5),
                    bias.resets if bias else 0,
                    round(100 * bias.worst_std_error, 5) if bias else None,
                    round(bias.worst_correlation_error, 6) if bias else None,
                    public.url if public else None,
                    archived,
                ]
            )
        ####
    ####
####


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    keys = [(d.name, p) for d in catalog.devices() for p in d.profiles]
    results: list[Run] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for result in pool.map(run, keys):
            results.append(result)
            path = OUTPUT / f"{result.device}-{result.profile}.json"
            path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
            print(result.device, result.profile, result.worst_relative_error, flush=True)
        ####
    ####
    summary(results, OUTPUT / "results.csv")
####
