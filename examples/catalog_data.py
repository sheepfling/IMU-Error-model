"""Build the offline chart datasets. No chart renderer or display rounding here."""

from typing import Literal

import numpy as np

from imu_error_model import LoadedProfile, PublishedPerformance
from imu_error_model.config import ImuConfig
from imu_error_model.analysis import analyze_rates
from imu_error_model.distortions import apply_distortions
from imu_error_model.quantities import Specification
from imu_error_model.processes import flicker_component_parameters
from imu_error_model.thermal import ThermalState

if __package__:
    from .catalog_experiments import ou_variance
    from .qualify_catalog import density, record
else:
    from catalog_experiments import ou_variance
    from qualify_catalog import density, record
####


class Curves(Specification):
    """Full numerical record in SI, acceleration XYZ followed by gyro XYZ."""

    samples: int
    seed: int
    segment: int
    tau: list[float]
    pairs: list[int]
    variance: list[list[float]]
    deviation: list[list[float]]
    frequency: list[float]
    psd: list[list[float]]
    asd: list[list[float]]
    residual: list[list[float]]
    drift: list[list[float]]
####




def simulate(profile: LoadedProfile, seed: int, samples: int) -> Curves:
    dt = profile.sample_period_s
    values = record(profile.config, dt, seed, samples)
    segment = min(samples // 8, 1024)
    sizes = np.unique(np.geomspace(1, samples // 16, 24).astype(int))
    result = analyze_rates(values, dt, sizes, overlapping=True, segment_length=segment)
    error = values - np.array([0, 0, 9.80665, 0, 0, 0])
    return Curves(
        samples=samples,
        seed=seed,
        segment=segment,
        tau=result.tau_s.tolist(),
        pairs=result.pair_count.tolist(),
        variance=result.allan_variance.tolist(),
        deviation=result.allan_deviation.tolist(),
        frequency=result.frequency_hz.tolist(),
        psd=result.psd.tolist(),
        asd=result.amplitude_spectral_density.tolist(),
        residual=error.tolist(),
        drift=(np.cumsum(error, axis=0) * dt).tolist(),
    )
####




class Trace(Specification):
    name: Literal["Simulated", "White model", "From published walk", "Cubic model", "Low assumption", "High assumption"]
    basis: str
    # Columns in XYZ order. Missing channels have no series.
    values: dict[str, list[float]]
####




class Prediction(Specification):
    tau: list[float]
    values: dict[str, list[float]]
####


class Figure(Specification):
    prediction: Prediction | None = None
    title: str
    x: list[float]
    xlabel: str
    xunit: str
    scale: Literal["linear", "log"]
    units: dict[str, str]
    traces: list[Trace]
    note: str
####




class ScenarioMetrics(Specification):
    """Scalar independent-axis envelope used by the paired GS520 study."""

    arw: float
    vrw: float
    white_sigma: tuple[float, float]
    startup_sigma: tuple[float, float]
    change_sigma: tuple[float, float]
    gain_error: float
####




def scenario_metrics(config: ImuConfig, dt: float) -> ScenarioMetrics:
    accel, gyro = config.accelerometer, config.gyroscope
    axes = (accel, gyro)
    change = []
    for axis in axes:
        if not axis.bias_correlation_time:
            raise ValueError("Expected a correlated bias for the sensitivity study")
        ####
        change.append(axis.bias_std * np.sqrt(-2 * np.expm1(-60 / axis.bias_correlation_time)))
    ####
    gravity = np.array([0.0, 0.0, 9.80665])
    signal = apply_distortions(gravity, accel, ThermalState())
    a, g = accel.white_noise_density, np.rad2deg(gyro.white_noise_density)
    return ScenarioMetrics(
        arw=60 * g,
        vrw=60 * a,
        white_sigma=(a / np.sqrt(dt), g / np.sqrt(dt)),
        startup_sigma=(np.asarray(accel.turn_on_bias_std).item(), np.rad2deg(np.asarray(gyro.turn_on_bias_std).item())),
        change_sigma=(change[0], np.rad2deg(change[1])),
        gain_error=signal[2] - gravity[2],
    )
####




class Channel(Specification):
    sensor: str
    axis: str
    walk: float
    density: float
    published_walk: float | None
####




class ChartData(Specification):
    device: str
    profile: str
    seed: int | None
    device_seed: int | None
    samples: int
    frequency_hz: float
    duration_s: float | None
    segment: int | None
    pairs: list[int]
    evidence: str
    proxy: bool
    channels: dict[str, Channel]
    figures: list[Figure]
####




def chart_data(
    profile: LoadedProfile,
    curves: Curves | None,
    published: PublishedPerformance | None,
    *,
    device: str,
    name: str,
    device_seed: int | None,
    evidence: str,
    proxy: bool,
    envelope: tuple[ImuConfig, ImuConfig] | None = None,
) -> ChartData:
    """Use display units throughout, preserving double precision including squared quantities."""
    dt = profile.sample_period_s
    tau = np.array(curves.tau) if curves else dt * 2 ** (np.arange(22) / 3)
    axes = {"Accel": profile.config.accelerometer, "Gyro": profile.config.gyroscope}
    factors = np.array([1.0] * 3 + [np.rad2deg(1.0)] * 3)
    noise = np.concatenate([density(axis) for axis in axes.values()]) * factors
    rate = {"Accel": "m/s²", "Gyro": "°/s"}
    channels: dict[str, Channel] = {}
    bounds = np.linspace(-100.0, 100.0, 81)
    nonlinear: dict[str, list[float]] = {}
    for sensor, axis in axes.items():
        walk = (published.arw_deg_sqrt_h if sensor == "Gyro" else published.vrw_m_s_sqrt_h) if published else None
        for i, letter in enumerate("XYZ"):
            key = f"{sensor} {letter}"
            n = noise[len(channels)]
            channels[key] = Channel(
                sensor=sensor,
                axis=letter,
                walk=60 * n,
                density=n if sensor == "Gyro" else n / 9.80665e-6,
                published_walk=walk[i] if walk is not None else None,
            )
        ####
        if axis.measurement_range is not None:
            # Evaluate the actual distortion operator on a single axis with other gains disabled.
            limit = axis.measurement_range
            inputs = bounds / 100 * limit
            residual = [
                (apply_distortions(np.array([x, 0.0, 0.0]), axis, ThermalState(), np.zeros(3))[0] - x) * 100 / limit
                for x in inputs
            ]
            for letter in "XYZ":
                nonlinear[f"{sensor} {letter}"] = residual
            ####
        ####
    ####
    figures: list[Figure] = []

    def simulated(values: np.ndarray) -> Trace:
        return Trace(
            name="Simulated",
            basis="Stationary seeded simulation at +1 g on acceleration Z",
            values={key: col.tolist() for key, col in zip(channels, values.T, strict=True)},
        )
    ####


    # Independent additive terms before saturation and rounding (paper §6.2–6.3).
    horizon = np.geomspace(dt, max(3600., tau[-1]), 96)
    total = noise[:, None] ** 2 / horizon
    for index, axis in enumerate(axes.values()):
        times, stds = flicker_component_parameters(axis)
        bias = np.broadcast_to(axis.bias_std, (3,))
        for j, sigma in enumerate(bias):
            i = index * 3 + j
            time = axis.bias_correlation_time
            drift = ou_variance(horizon, time, sigma) if time else sigma**2 * horizon / 3
            for t, std in zip(times, stds, strict=True):
                drift += ou_variance(horizon, t, std)
            ####
            total[i] += factors[i]**2 * drift
        ####
    ####
    for variance in (False, True):
        power = 2 if variance else 1
        traces = []
        if curves:
            matrix = np.array(curves.variance if variance else curves.deviation)
            traces.append(simulated(matrix * factors**power))
        ####
        traces.append(
            Trace(
                name="White model",
                basis="Configured density N divided by √τ, squared for variance",
                values={k: ((n / np.sqrt(tau)) ** power).tolist() for k, n in zip(channels, noise, strict=True)},
            )
        )
        predicted = {
            k: ((v.published_walk / (60 * np.sqrt(tau))) ** power).tolist()
            for k, v in channels.items()
            if v.published_walk is not None
        }
        if predicted:
            traces.append(
                Trace(
                    name="From published walk",
                    basis="White-noise prediction from published walk, not a measured curve",
                    values=predicted,
                )
            )
        ####
        if envelope:
            for label, endpoint in zip(("Low assumption", "High assumption"), envelope, strict=True):
                amplitudes = np.concatenate([density(endpoint.accelerometer), density(endpoint.gyroscope)]) * factors
                traces.append(
                    Trace(
                        name=label,
                        basis="White noise at the engineering sensitivity bounds. These are not confidence limits.",
                        values={
                            k: ((n / np.sqrt(tau)) ** power).tolist() for k, n in zip(channels, amplitudes, strict=True)
                        },
                    )
                )
            ####
        ####
        figures.append(
            Figure(
                title="Allan variance" if variance else "Allan deviation",
                prediction=Prediction(tau=horizon.tolist(), values={
                    key: (row if variance else np.sqrt(row)).tolist()
                    for key, row in zip(channels, total, strict=True) if row.any()
                }),
                x=tau.tolist(),
                xlabel="Averaging time",
                xunit="s",
                scale="log",
                traces=traces,
                units={k: f"({v})²" if variance else v for k, v in rate.items()},
                note="Overlapping clusters. Short records cannot establish long-term bias stability."
                if curves
                else "Analytical white-noise prediction only.",
            )
        )
    ####
    if curves:
        for psd in (False, True):
            matrix = np.array(curves.psd if psd else curves.asd)
            multiplier = np.full(len(curves.frequency), 2.0)
            multiplier[0] = 1.0
            if curves.segment % 2 == 0:
                multiplier[-1] = 1.0
            ####
            reference = multiplier[:, None] * noise**2
            white = reference if psd else np.sqrt(reference)
            figures.append(
                Figure(
                    title="Power spectral density" if psd else "Amplitude spectral density",
                    x=curves.frequency,
                    xlabel="Frequency",
                    xunit="Hz",
                    scale="log",
                    units={k: f"({v})²/Hz" if psd else v + "/√Hz" for k, v in rate.items()},
                    traces=[
                        simulated(matrix * factors ** (2 if psd else 1)),
                        Trace(
                            name="White model",
                            basis="One-sided white spectrum. DC and Nyquist are not doubled.",
                            values={k: col.tolist() for k, col in zip(channels, white.T, strict=True)},
                        ),
                    ],
                    note="Welch · periodic Hann window, segment means removed, 50% overlap. DC is omitted on logarithmic axes.",
                )
            )
        ####
        time = (np.arange(1, curves.samples + 1) * dt).tolist()
        residual = np.array(curves.residual) * factors
        figures.append(
            Figure(
                title="Rate error",
                xlabel="Time",
                xunit="s",
                x=time,
                scale="linear",
                units=rate,
                traces=[simulated(residual)],
                note="Simulated rate minus stationary truth.",
            )
        )
        figures.append(
            Figure(
                title="Integrated drift",
                xlabel="Time",
                xunit="s",
                x=time,
                scale="linear",
                units={"Gyro": "°", "Accel": "m/s"},
                traces=[simulated(np.array(curves.drift) * factors)],
                note="Cumulative rate error × sample period, without navigation or attitude propagation.",
            )
        )
        window = residual[:64]
        amplitude = np.abs(np.fft.rfft(window - window.mean(axis=0), axis=0))[1:] / len(window)
        amplitude[:-1] *= 2
        figures.append(
            Figure(
                title="FFT amplitude",
                xlabel="Frequency",
                xunit="Hz",
                scale="linear",
                units=rate,
                x=np.fft.rfftfreq(len(window), dt)[1:].tolist(),
                traces=[simulated(amplitude)],
                note="One-sided amplitude of the first 64 centered rate errors, rectangular window.",
            )
        )
    ####
    figures.append(
        Figure(
            title="Full-scale residual",
            xlabel="Input",
            xunit="% FS",
            x=bounds.tolist(),
            scale="linear",
            units=dict.fromkeys(rate, "% FS"),
            note="Single-axis radial gain before clipping. Other distortions excluded.",
            traces=[Trace(name="Cubic model", basis="Configured nonlinearity and measurement range", values=nonlinear)],
        )
    )
    return ChartData(
        device=device,
        profile=name,
        seed=curves.seed if curves else None,
        device_seed=device_seed,
        samples=curves.samples if curves else 0,
        frequency_hz=1 / dt,
        duration_s=curves.samples * dt if curves else None,
        segment=curves.segment if curves else None,
        pairs=curves.pairs if curves else [],
        evidence=evidence,
        proxy=proxy,
        channels=channels,
        figures=figures,
    )
####
