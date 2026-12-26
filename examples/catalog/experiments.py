"""Offline figures for the reading guide. All gyro inputs are SI before display."""

from collections.abc import Mapping
from numpy.typing import ArrayLike
from functools import lru_cache
from itertools import product

import numpy as np
from pydantic import BaseModel

from imu_error_model import AxisCalibration, AxisConfig, ImuConfig, ImuModel
from imu_error_model.analysis import analyze_rates
from imu_error_model.distortions import apply_distortions, clip, quantize
from imu_error_model.processes import flicker_component_parameters, white_noise
from imu_error_model.thermal import LinearThermalModel, ThermalState


class Plot(BaseModel):
    x: list[float]
    xlabel: str
    unit: str
    lines: dict[str, list[float]]
    log: bool = False
    scatter: bool = False
    references: list[str] = []
    extra_x: dict[str, list[float]] = {}
####


def plot(
    *,
    x: ArrayLike,
    xlabel: str,
    unit: str,
    lines: Mapping[str, ArrayLike],
    log: bool = False,
    scatter: bool = False,
    references: list[str] | None = None,
    extra_x: Mapping[str, ArrayLike] | None = None,
) -> Plot:
    return Plot(
        x=np.asarray(x).tolist(),
        xlabel=xlabel,
        unit=unit,
        lines={k: np.asarray(v).tolist() for k, v in lines.items()},
        log=log,
        scatter=scatter,
        references=references or [],
        extra_x={k: np.asarray(v).tolist() for k, v in (extra_x or {}).items()},
    )
####


class Example(BaseModel):
    reference_config: ImuConfig | None = None
    settings: dict[str, str]
    paper: str
    caption: str
    plots: list[Plot]
    mount_outline: list[list[float]] | None = None
    arrow_angles: list[float] | None = None
    seed: int | None = None
    dt: float | None = None
    samples: int | None = None
    disjoint_windows: int | None = None
####


def rotation(angle: float) -> np.ndarray:
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
####


def frames(angle: int, offset: int) -> Example:
    start = rotation(angle)
    cfg = ImuConfig(
        accelerometer=AxisConfig(
            misalignment_covariance=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, np.radians(offset) ** 2))
        )
    )
    model = ImuModel(cfg, rng=np.random.default_rng(42))
    model.measure(0.0, np.zeros(3), start)
    result = model.measure(0.1, np.array([0.1, 0.0, 0.0]), rotation(angle + 1))
    body = start.T @ np.array([1.0, 0.0, 0.0])
    matrix = np.array(model.snapshot().accelerometer_misalignment)
    tilt = np.degrees(np.arctan2(matrix[1, 0], matrix[0, 0]))
    # Normalized plan view with the positive-X edge chamfered for orientation.
    outline = np.array([[-0.46, -0.32], [0.33, -0.32], [0.46, -0.19], [0.46, 0.32], [-0.46, 0.32], [-0.46, -0.32]])
    basis = {"World X": np.eye(3), "Body X": start, "Sensor X": start @ matrix.T}
    return Example(
        settings={"Body yaw": f"{angle}°", "Mount σ": f"{offset}°"},
        paper="2.1–2.2, 3.4",
        mount_outline=(outline @ basis["Sensor X"][:2, :2].T).tolist(),
        # ECharts draws an unrotated arrow pointing up.
        arrow_angles=[float(np.degrees(np.arctan2(v[1, 0], v[0, 0])) - 90) for v in basis.values()],
        seed=42,
        dt=0.1,
        samples=1,
        caption=f"Body acceleration ({body[0]:.3f}, {body[1]:.3f}) m/s² → sensor ({result.acceleration[0]:.3f}, {result.acceleration[1]:.3f}) m/s². Run rotation of components {tilt:+.2f}°. Δθ about Z is 1° in 0.1 s, or {np.degrees(result.angular_rate[2]):.1f} °/s.",
        plots=[
            plot(
                x=[0, 1],
                xlabel="World X",
                unit="World Y",
                extra_x={k: [0, v[0, 0]] for k, v in basis.items()},
                lines={k: [0, v[1, 0]] for k, v in basis.items()},
            )
        ],
    )
####


def transfer(scale: int, bias: float, radial: int, transverse: int) -> Example:
    cfg = AxisConfig(
        scale_factor=scale / 100, nonlinear_factor=radial / 100, measurement_range=np.radians(5.0), apply_clipping=False
    )
    x = np.linspace(-5, 5, 101)
    y = np.array(
        [np.degrees(apply_distortions(np.radians([i, transverse, 0]), cfg, ThermalState())[0]) + bias for i in x]
    )
    return Example(
        settings={
            "Gain error": f"{scale}%",
            "Fixed X offset": f"{bias} °/s",
            "Radial factor": f"{radial}%",
            "Y input": f"{transverse} °/s",
        },
        paper="3.3–3.5",
        caption=f"At zero X the output is {y[50]:g} °/s. At +5 °/s the residual is {y[-1] - 5:+.3g} °/s. The normalization range is 5 °/s even with clipping off.",
        plots=[
            plot(x=x, xlabel="Input X (°/s)", unit="°/s", lines={"Ideal": x, "Output": y}),
            plot(x=x, xlabel="Input X (°/s)", unit="Residual (°/s)", lines={"Output − ideal": y - x}),
        ],
    )
####


def triad(effect: str, seed: int = 31) -> Example:
    """Single-axis sweep from the production increment sampler."""
    options = {
        "Axis angle": AxisCalibration(nonorthogonality_rad=(float(np.deg2rad(3)), 0, 0)),
        "Run gain": AxisCalibration(scale_factor_std=(0.05, 0, 0)),
        "Quadratic": AxisCalibration(quadratic_factor=(0.1, 0, 0)),
        "Cubic": AxisCalibration(cubic_factor=(0.1, 0, 0)),
    }
    cfg = AxisConfig(calibration=options[effect], measurement_range=4, apply_clipping=False)
    model = ImuModel(ImuConfig(accelerometer=cfg), np.random.default_rng(seed))
    x = np.linspace(-4, 4, 65)
    dt = 0.125
    velocity = np.zeros(3)
    model.measure(0, velocity, np.eye(3))
    output = []
    for k, value in enumerate(x, start=1):
        velocity[0] += value * dt
        output.append(model.measure(k * dt, velocity, np.eye(3)).delta_v / dt)
    ####
    measured = np.asarray(output)
    settings = {"Calibration": effect}
    if effect == "Run gain":
        settings["Reset seed"] = str(seed)
    ####
    explanation = {
        "Axis angle": "A 93° X–Y separation sends part of X into Y. The Y input stays zero.",
        "Run gain": f"The same X gain error ({measured[-1,0]/4 - 1:+.2%}) applies to every sample. Reset spread is 5%.",
        "Quadratic": "The +0.1 quadratic coefficient produces a positive X residual for both input signs.",
        "Cubic": "The +0.1 cubic coefficient reverses the X residual when the input changes sign.",
    }
    return Example(
        settings=settings, seed=seed, samples=len(x), dt=dt, paper="3.3–3.4", caption=explanation[effect],
        plots=[
            plot(x=x, xlabel="Input X (m/s²)", unit="m/s²", lines={"Ideal": x, "Output X": measured[:,0]}),
            plot(x=x, xlabel="Input X (m/s²)", unit="Error (m/s²)",
                 lines={"X error": measured[:,0]-x, "Y error": measured[:,1]}),
        ],
    )
####


def electronics(amplitude: int, limit: int, step: float, enabled: bool) -> Example:
    x = np.linspace(-amplitude, amplitude, 161)
    capped = clip(x, limit if enabled else None)
    y = quantize(capped, step or None)
    return Example(
        settings={
            "Ramp peak": f"{amplitude} rad/s",
            "Range": f"±{limit} rad/s",
            "Step": f"{step} rad/s" if step else "Off",
            "Clipping": "On" if enabled else "Off",
        },
        paper="3.6–3.7",
        caption=f"Peak rounding error relative to the limiter output is {max(abs(y - capped)):.3g} rad/s. Peak total error is {max(abs(y - x)):.3g} rad/s.",
        plots=[
            plot(
                x=x,
                xlabel="Ramp input (rad/s)",
                unit="rad/s",
                lines={"Ideal": x, "After limiter": capped, "Reported": y},
            ),
            plot(
                x=x, xlabel="Ramp input (rad/s)", unit="Error (rad/s)", lines={"Total": y - x, "Rounding": y - capped}
            ),
        ],
    )
####


def thermal(rate: int) -> Example:
    model = LinearThermalModel(
        AxisConfig(
            thermal_bias_coefficient=0.001, thermal_scale_factor_coefficient=0.002, thermal_noise_coefficient=0.01
        )
    )
    curved = LinearThermalModel(
        AxisConfig(thermal_bias_coefficient=0.001, thermal_bias_quadratic_coefficient=0.00002)
    )
    x = np.arange(-15, 66)
    states = [model.evaluate(float(t)) for t in x]
    return Example(
        settings={"Input": f"{rate} rad/s"},
        paper="3.2, 3.8",
        caption="Both bias alternatives vanish at 25 °C. Adding 0.00002 rad/s/°C² bends the response upward on both sides. Only gain error changes with input rate.",
        plots=[
            plot(
                x=x,
                xlabel="Temperature (°C)",
                unit="Error (rad/s)",
                lines={
                    "Linear bias": [np.asarray(s.bias_offset).item(0) for s in states],
                    "Linear + quadratic bias": [np.asarray(curved.evaluate(float(t)).bias_offset).item(0) for t in x],
                    "Gain × input": [np.asarray(s.scale_factor_offset).item(0) * rate for s in states],
                },
            ),
            plot(
                x=x,
                xlabel="Temperature (°C)",
                unit="Multiplier",
                lines={"Noise amplitude": [np.asarray(s.noise_multiplier).item(0) for s in states]},
            ),
        ],
    )
####


def covariance(rho: float) -> Example:
    dt = 0.01
    cov = np.array([[1, rho, 0], [rho, 1, 0], [0, 0, 1]])
    rng = np.random.default_rng(17)
    xy = np.array([white_noise(0, dt, rng, cov * dt) for _ in range(300)])
    a = np.linspace(0, 2 * np.pi, 121)
    ellipse = 2 * np.linalg.cholesky(cov[:2, :2]) @ np.array([np.cos(a), np.sin(a)])
    return Example(
        settings={"Correlation": str(rho)},
        paper="4.4, 8.5",
        seed=17,
        dt=dt,
        samples=len(xy),
        caption=f"Rate covariance [[1, {rho}], [{rho}, 1]] (rad/s)². The ellipse is two standard deviations along each principal axis.",
        plots=[
            plot(
                x=xy[:, 0],
                xlabel="X (rad/s)",
                unit="Y (rad/s)",
                scatter=True,
                lines={"White draws": xy[:, 1], "Ellipse": ellipse[1]},
                extra_x={"Ellipse": ellipse[0]},
            )
        ],
    )
####


def growth(case: str, factor: int, duration: int) -> Example:
    t = np.linspace(0, duration, 101)
    b = factor * 0.001
    n = factor * 0.002
    if case == "Acceleration":
        values = [("Velocity (m/s)", b * t, n * np.sqrt(t)), ("Position (m)", b * t * t / 2, n * np.sqrt(t**3 / 3))]
        description = f"Bias {b:g} m/s² · N {n:g} m/s²/√Hz."
    else:
        values = [
            ("Tilt (°)", b * t, n * np.sqrt(t)),
            ("Horizontal position (m)", 9.80665 * np.radians(b) * t**3 / 6, None),
        ]
        description = f"Tilt-axis bias {b:g} °/s · N {n:g} °/s/√Hz. Horizontal displacement uses bias alone."
    ####
    plots = []
    for unit, drift, sigma in values:
        lines = {"Constant bias": drift}
        if sigma is not None:
            lines["White noise σ"] = sigma
        ####
        plots.append(plot(x=t, xlabel="Time (s)", unit=unit, lines=lines))
    ####
    return Example(
        settings={"Source": case, "Magnitude": f"×{factor}", "Elapsed": f"{duration} s"},
        caption=description + f" At {duration} s the bias produces {values[-1][1][-1]:.4g} m of displacement.",
        plots=plots,
        paper="7.2–7.3",
    )
####


def ou_variance(tau: np.ndarray, time: float, sigma: float) -> np.ndarray:
    """Eq. 6, OU block difference. Series avoids cancellation near zero."""
    x = tau / time
    d = -np.expm1(-x)
    return sigma**2 * np.where(x < 0.001, x * (2 / 3 + x * (-0.5 + x * 7 / 30)), (2 * (x - d) - d * d) / x**2)
####


def flicker(level: float) -> AxisConfig:
    return AxisConfig(flicker_bias_std=level, flicker_min_correlation_time=0.25, flicker_max_correlation_time=16.0)
####


def stochastic_reference() -> AxisConfig:
    """Illustrative single-axis statistics shared by all three gyro axes, SI."""
    return AxisConfig(
        white_noise_density=0.004,
        turn_on_bias_std=0.01,
        bias_std=0.002,
        bias_correlation_time=4.0,
        bias_random_walk_density=0.00055,
        flicker_bias_std=0.002,
        flicker_min_correlation_time=0.05,
        flicker_max_correlation_time=80.0,
        apply_clipping=False,
    )
####


def signatures(tau: np.ndarray) -> dict[str, np.ndarray]:
    cfg = stochastic_reference()
    times, stds = flicker_component_parameters(cfg)
    assert cfg.bias_correlation_time and isinstance(cfg.bias_std, float)
    assert isinstance(cfg.bias_random_walk_density, float)
    terms = {
        "White": cfg.white_noise_density**2 / tau,
        "Gauss–Markov": ou_variance(tau, cfg.bias_correlation_time, cfg.bias_std),
        "Walk": cfg.bias_random_walk_density**2 * tau / 3,
        "Flicker": np.sum([ou_variance(tau, t, s) for t, s in zip(times, stds)], axis=0),
    }
    terms["Combined"] = np.sum(list(terms.values()), axis=0)
    return terms
####


def realization(cfg: AxisConfig, seed: int, hz: int, count: int) -> np.ndarray:
    model = ImuModel(ImuConfig(gyroscope=cfg), rng=np.random.default_rng(seed))
    zero, axes = np.zeros(3), np.eye(3)
    model.measure(0.0, zero, axes)
    return np.array([model.measure(i / hz, zero, axes).angular_rate[0] for i in range(1, count + 1)])
####


def noise(kind: str, seed: int, hz: int, factor: int, time: int = 4) -> Example:
    cfg = {
        "White": AxisConfig(white_noise_density=0.004 * factor),
        "Turn-on": AxisConfig(turn_on_bias_std=0.01 * factor),
        "Gauss–Markov": AxisConfig(bias_std=0.008 * factor, bias_correlation_time=float(time)),
        "Walk": AxisConfig(bias_std=0.001 * factor),
        "Flicker": flicker(0.002 * factor),
    }[kind]
    t = np.arange(1, 16 * hz + 1) / hz
    lines = {
        "Run " + str(j): realization(cfg, j, hz, len(t))
        for j in range(seed, seed + (3 if kind in ("Turn-on", "Walk") else 1))
    }
    sample = lines[f"Run {seed}"]
    plots = [plot(x=t, xlabel="Time (s)", unit="rad/s", lines=lines)]
    if kind == "White":
        sigma = cfg.white_noise_density * np.sqrt(hz)
        text = f"N = {cfg.white_noise_density:g} rad/s/√Hz. Expected / observed rate σ {sigma:.4g} / {sample.std():.4g} rad/s and increment σ {sigma / hz:.4g} / {sample.std() / hz:.4g} rad."
        plots.append(plot(x=t, xlabel="Time (s)", unit="rad", lines={"Increments": sample / hz}))
    elif kind == "Gauss–Markov":
        text = f"Stationary σ = {cfg.bias_std} rad/s. At lag {time} s the correlation falls to 1/e."
        plots.append(
            plot(x=t, xlabel="Lag (s)", unit="Correlation", lines={"Theory": np.exp(-t / time)}, references=["Theory"])
        )
    elif kind == "Walk":
        text = f"Driving coefficient {cfg.bias_std} rad/s/√s. The ensemble spreads even when all paths start at zero."
        plots[0].lines.update({f"{sign:+}σ": (sign * 0.001 * factor * np.sqrt(t)).tolist() for sign in (-1, 1)})
        plots[0].references = ["-1σ", "+1σ"]
    elif kind == "Flicker":
        text = f"Eight independent correlated terms from 0.25 to 16 s target {cfg.flicker_bias_std} rad/s Allan deviation at 2 s."
    else:
        text = f"Startup σ = {cfg.turn_on_bias_std} rad/s. Each line starts a new model. Waiting longer in a single run gives no new startup draws."
    ####
    settings = {"Process": kind, "Seed": str(seed), "Sampling": f"{hz} Hz", "Magnitude": f"×{factor}"}
    if kind == "Gauss–Markov":
        settings["Correlation time"] = f"{time} s"
    ####
    return Example(settings=settings, caption=text, plots=plots, seed=seed, dt=1 / hz, samples=len(t), paper="4.2–4.7")
####


def analysis_examples() -> list[Example]:
    hz = 16
    dt = 1 / hz
    cfg = stochastic_reference()
    path = realization(cfg, 81, hz, hz * 4096)
    tau = np.geomspace(dt, 1024, 141)
    theory = {k: np.sqrt(v) for k, v in signatures(tau).items()}
    results = []
    for duration in (4096, 32, 128, 512):
        n = duration * hz
        clusters = np.unique(np.geomspace(1, n // 4, 34).astype(int))
        values = path[:n]
        stats = analyze_rates(values, dt, clusters, overlapping=True, segment_length=256)
        allan = plot(
            x=tau,
            xlabel="Averaging time (s)",
            unit="Allan deviation (rad/s)",
            log=True,
            lines={**theory, "Simulation": stats.allan_deviation},
            extra_x={"Simulation": stats.tau_s},
            references=list(theory),
        )
        f = stats.frequency_hz[1:]
        weights = np.full_like(f, 2.0)
        weights[-1] = 1.0

        def spectrum(time: float, std: float) -> np.ndarray:
            # Fourier sum of the sampled stationary autocovariance (paper §4.5).
            phi = np.exp(-dt / time)
            return weights * dt * std**2 * (1 - phi**2) / ((1 - phi) ** 2 + 4 * phi * np.sin(np.pi * f * dt) ** 2)
        ####

        times, stds = flicker_component_parameters(cfg)
        assert cfg.bias_correlation_time and isinstance(cfg.bias_std, float)
        psd = {
            "White": weights * cfg.white_noise_density**2,
            "Gauss–Markov": spectrum(float(cfg.bias_correlation_time), float(cfg.bias_std)),
            "Flicker": np.sum([spectrum(t, s) for t, s in zip(times, stds)], axis=0),
            "Simulation": stats.psd[1:],
        }
        for view in ("PSD", "ASD"):
            spectral = plot(
                x=f,
                xlabel="Frequency (Hz)",
                unit="(rad/s)²/Hz" if view == "PSD" else "rad/s/√Hz",
                log=True,
                lines={k: v if view == "PSD" else np.sqrt(v) for k, v in psd.items()},
                references=["White", "Gauss–Markov", "Flicker"],
            )
            results.append(
                Example(
                    settings={"Record": f"{duration} s", "Spectrum": view},
                    paper="6.1–6.5",
                    seed=81,
                    reference_config=ImuConfig(gyroscope=cfg),
                    dt=dt,
                    samples=n,
                    disjoint_windows=n // int(clusters[-1]),
                    caption=f"Overlapping Allan estimates end at {stats.tau_s[-1]:g} s with {stats.pair_count[-1]} dependent pairs. Predictions cover 0.0625–1,024 s. The simulated {view} includes the wandering bias, which has no stationary reference here.",
                    plots=[allan, spectral],
                )
            )
        ####
    ####
    return results
####


@lru_cache(maxsize=1)
def experiments() -> dict[str, list[Example]]:
    return {
        "frames": [frames(*p) for p in product([45, 0, -45, 90], [15, 0, 30])],
        "transfer": [transfer(*p) for p in product([10, 0, -10], [0.4, 0.0, -0.4], [0, 10], [0, 3])],
        "triad": [triad("Axis angle"), triad("Quadratic"), triad("Cubic"), *[triad("Run gain", seed) for seed in (31, 32, 33)]],
        "thermal": [thermal(i) for i in (2, 0, -2)],
        "electronics": [electronics(*p) for p in product([5, 2], [3, 2], [0.5, 0.0, 0.8], [True, False])],
        "correlation": [covariance(i) for i in (0.8, 0.0, -0.8)],
        "signals": [
            noise(kind, *p, t)
            for kind in ("White", "Turn-on", "Gauss–Markov", "Walk", "Flicker")
            for p in product([11, 21], [16, 32], [1, 2])
            for t in ([4, 1, 8] if kind == "Gauss–Markov" else [4])
        ],
        "analysis": analysis_examples(),
        "growth": [growth(*p) for p in product(["Acceleration", "Gyroscope"], [1, 5], [60, 10, 120])],
    }
####
