"""Compare slow Allan processes without modifying any catalog parameters.

Run python -m research.allan.models.growth after research.allan.models.fit (requires SciPy).
"""

import csv
import json
from hashlib import sha256
from zlib import crc32

import numpy as np


from examples.catalog.allan import ensemble
from examples.catalog.cases import components as components
from examples.catalog.experiments import ou_variance
from imu_error_model import AxisConfig, ImuConfig, catalog
from imu_error_model.processes import flicker_component_parameters
from research.allan.models.fit import HERE, UNITS, rms

# For the original study white is fixed. Only the transfer study refits N.
MODELS = ("W", "F", "G", "R", "FR", "FG", "GR", "FGR")


def bank(level, upper=10000.0):
    return AxisConfig(
        flicker_bias_std=level,
        flicker_min_correlation_time=1.0,
        flicker_max_correlation_time=upper,
        flicker_components=16,
    )


def flicker(tau, upper=10000.0):
    return sum(ou_variance(tau, t, s) for t, s in zip(*flicker_component_parameters(bank(1.0, upper)), strict=True))


def solve(tau, white, y, training, code, upper=10000.0):
    """Positive amplitudes in source units. Profile GM time on a logarithmic grid.

    Training on a prefix may omit validation ordinates entirely. Optional N
    estimates an effective white amplitude and replaces the fixed input.
    """
    from scipy.optimize import least_squares

    code = "" if code == "W" else code
    selected = tau[training]
    target = y[:, training]
    if "N" in code and np.any(white):
        raise ValueError("Cannot fit a second white coefficient over a fixed white input")
    scale = np.median(target[:, -3:])
    shapes = {"F": flicker(tau, upper), "R": tau / 3, "N": 1 / tau}
    grid = np.geomspace(max(1.0, selected[0]), 10 * selected[-1], 25) if "G" in code else [None]
    best = None
    for time in grid:
        if time is not None:
            shapes["G"] = ou_variance(tau, time, 1.0)
        kernels = np.array([shapes[k] for k in code]).reshape(len(code), len(tau))
        # Scale each variance kernel to unit peak in the training window.
        if code:
            normal = scale / np.sqrt(kernels[:, training].max(axis=1))
            if "N" in code:
                # Fit N on the scale of the earliest observations. Using the
                # late-time scale here could unintentionally clip white noise.
                normal[code.index("N")] = np.median(target[:, :3] * np.sqrt(selected[:3]))
            basis = kernels[:, training] * normal[:, None] ** 2

            def objective(x):
                parts = np.exp(2 * x[:, None]) * basis
                total = white[:, training] + parts.sum(axis=0)
                return np.log(total / target**2).ravel() / 2

            def jac(x):
                parts = np.exp(2 * x[:, None]) * basis
                total = white[:, training] + parts.sum(axis=0)
                return (parts[:, None, :] / total).reshape(len(code), -1).T

            fit = least_squares(objective, np.full(len(code), -0.5), jac=jac, bounds=(-16.0, np.log(10.0)))
            if not fit.success:
                raise RuntimeError(fit.message)
            amps = normal * np.exp(fit.x)
        else:
            amps = np.empty(0)
        pred = np.sqrt(white + (amps**2 @ kernels))
        loss = rms(pred[:, training] / target)
        if best is None or loss < best["train"]:
            best = dict(
                train=loss,
                test=rms(pred[:, ~training] / y[:, ~training]) if np.any(~training) else None,
                amplitudes=dict(zip(code, amps, strict=True)),
                time=time,
                edge=bool(time is not None and time in (grid[0], grid[-1])),
                prediction=pred,
            )
    if best is None:
        raise ValueError("Empty correlation grid")
    return best


def observations(figure):
    values = figure["values"]
    keys = ("unspecified",) if "unspecified" in values else ("X", "Y", "Z")
    return np.asarray([values[k] for k in keys])


def investigate(axis, figure):
    tau = np.array(figure["tau_s"])
    unit = UNITS[figure["unit"]]
    y = observations(figure)
    white = components(axis, tau)["W"] / unit**2
    if len(y) == 1:
        assert np.all(white == white[0])
        white = white[:1]
    train = np.arange(len(tau)) % 2 == 0
    early = np.arange(len(tau)) < int(0.75 * len(tau))
    results = {}
    for code in MODELS:
        full = solve(tau, white, y, train, code)
        cut = solve(tau, white, y, early, code)
        results[code] = dict(**full, tail=cut["test"], early_amplitudes=cut["amplitudes"], early_time=cut["time"])
    return results


def candidate(axis, coefficients, unit, time=None):
    """Keep legacy walk-only draws and use an independent walk alongside GM."""
    return AxisConfig(
        white_noise_density=axis.white_noise_density,
        noise_covariance=axis.noise_covariance,
        measurement_range=axis.measurement_range,
        apply_clipping=False,
        bias_std=(coefficients.get("R", 0.0) if time is None else coefficients["G"]) * unit,
        bias_correlation_time=time,
        bias_random_walk_density=coefficients.get("R", 0.0) * unit if time is not None else 0.0,
        flicker_bias_std=coefficients.get("F", 0.0) * unit,
        flicker_min_correlation_time=1.0,
        flicker_max_correlation_time=10000.0,
        flicker_components=16,
    )


def assess(axis, figure):
    results = investigate(axis, figure)
    fit = results["FR"]
    # This is a screen for a useful interpolation, not a process identification.
    simple = min(results[k]["test"] for k in ("W", "F", "G", "R"))
    tail = min(results[k]["tail"] for k in ("W", "F", "G", "R"))
    screen = bool(fit["test"] < min(0.15, 0.8 * simple) and fit["tail"] <= min(0.15, tail))
    cfg = candidate(axis, fit["amplitudes"], UNITS[figure["unit"]])
    return cfg, results, screen


def simulate_scores(cfg, fig, runs, sensor):
    unit = UNITS[fig["unit"]]
    tau = np.array(fig["tau_s"])
    # Score simulations only at the observed ticks inside their common domain.
    sim = np.asarray(runs.tau)
    use = (sim >= tau[0]) & (sim <= tau[-1])
    ticks = (tau >= sim[0]) & (tau <= sim[-1])
    factor = unit * (180 / np.pi if sensor == "gyro" else 1.0)
    quantiles = np.array([runs.deviation[sensor.title() + " " + k] for k in "XYZ"]) / factor
    samples = quantiles[:, 1, :]
    expected = np.sqrt(sum(components(cfg, sim[use]).values())) / unit
    median_error = rms(samples[:, use] / expected)
    interpolated = np.array([np.exp(np.interp(np.log(tau[ticks]), np.log(sim), np.log(v))) for v in samples])
    observed = observations(fig)
    return dict(
        simulation_tau_s=sim[use].tolist(),
        simulation_quantiles=quantiles[:, :, use].tolist(),
        simulation_vs_prediction=median_error,
        simulation_vs_figure=rms(interpolated / observed[:, ticks]),
        simulation_ticks=int(sum(ticks)),
        duration_s=np.asarray(runs.duration_s)[use].tolist(),
        block_size=np.asarray(runs.block_size)[use].tolist(),
    )


def validation(original, cfg, results, fig, runs, sensor, screen):
    unit = UNITS[fig["unit"]]
    tau = np.array(fig["tau_s"])
    observed = observations(fig)
    simulation = simulate_scores(cfg, fig, runs, sensor)
    median_error = simulation["simulation_vs_prediction"]
    original_terms = components(original, tau)
    prediction = np.sqrt(sum(original_terms.values())) / unit
    validation_ticks = np.arange(1, len(tau), 2)
    score = rms(prediction[:, validation_ticks] / observed[:, validation_ticks])
    # Hold the published white term fixed and perturb the assumed flicker band.
    white = original_terms["W"][: len(observed)] / unit**2
    alt = solve(tau, white, observed, np.arange(len(tau)) % 2 == 0, "FR", 1000.0)

    def curves(terms):
        return {k: (np.sqrt(np.broadcast_to(v, (3, len(tau)))) / unit).tolist() for k, v in terms.items()}

    # Reconstruct from AxisConfig independently of the solver.
    fitted = components(cfg, tau)
    predicted = np.sqrt(sum(fitted.values())) / unit
    np.testing.assert_allclose(predicted[: len(observed)], results["FR"]["prediction"], rtol=1e-10)
    return dict(
        source_sha256=fig["sha256"],
        unit=fig["unit"],
        tau_s=tau.tolist(),
        baseline_test=score,
        baseline_terms=curves(original_terms),
        candidate_terms=curves(fitted),
        candidate=predicted.tolist(),
        stationary_alternative=results["FG"]["prediction"].tolist(),
        screen=bool(screen and results["FR"]["test"] < 0.8 * score and median_error < 0.06),
        shorter_band=dict(test=alt["test"], amplitudes=alt["amplitudes"]),
        early_max_s=tau[int(0.75 * len(tau)) - 1],
        models={k: {key: val for key, val in row.items() if key != "prediction"} for k, row in results.items()},
        **simulation,
    )


def run():
    source = (HERE / "reviewed/fits.json").read_text(encoding="utf-8").encode()
    studies = {}
    for name, study in json.loads(source).items():
        base = catalog[name].resolve()
        axes = {}
        stationary = {}
        pending = {}
        for sensor, t in study["fits"].items():
            attr = "gyroscope" if sensor == "gyro" else "accelerometer"
            axis = getattr(base.config, attr)
            cfg, results, screen = assess(axis, t["figure"])
            axes[attr] = cfg
            rival = results["FG"]
            stationary[attr] = candidate(axis, rival["amplitudes"], UNITS[t["figure"]["unit"]], rival["time"])
            pending[sensor] = (axis, cfg, results, t["figure"], screen)
        config = ImuConfig(**axes)
        seed = crc32((name + "/growth").encode())
        runs = ensemble(config, base.sample_period_s, seed)
        alternative = ImuConfig(**stationary)
        stationary_runs = ensemble(alternative, base.sample_period_s, seed)
        joint = {}
        for code in ("GR", "FGR"):
            trial = {}
            for sensor, (axis, _, results, figure, _) in pending.items():
                attr = "gyroscope" if sensor == "gyro" else "accelerometer"
                row = results[code]
                trial[attr] = candidate(axis, row["amplitudes"], UNITS[figure["unit"]], row["time"])
                expected = np.sqrt(sum(components(trial[attr], np.array(figure["tau_s"])).values()))
                np.testing.assert_allclose(
                    expected[:len(observations(figure))] / UNITS[figure["unit"]], row["prediction"], rtol=1e-10
                )
            joint[code] = (trial, ensemble(ImuConfig(**trial), base.sample_period_s, seed))
        fits = {}
        for sensor, (axis, cfg, results, figure, screen) in pending.items():
            report = validation(axis, cfg, results, figure, runs, sensor, screen)
            attr = "gyroscope" if sensor == "gyro" else "accelerometer"
            rival = simulate_scores(getattr(alternative, attr), figure, stationary_runs, sensor)
            report["stationary_simulation"] = rival
            fits[sensor] = report
            report["joint_simulation"] = {}
            for code, (trial, simulation) in joint.items():
                metrics = simulate_scores(trial[attr], figure, simulation, sensor)
                report["joint_simulation"][code] = {
                    k: metrics[k] for k in ("simulation_vs_prediction", "simulation_vs_figure")
                }
        studies[name] = dict(
            seed=seed,
            runs=runs.runs,
            estimator=runs.estimator,
            sample_period_s=base.sample_period_s,
            stationary_config=alternative.model_dump(mode="json"),
            config=config.model_dump(mode="json"),
            fits=fits,
        )
        print(name, [k for k, v in fits.items() if v["screen"]], flush=True)
    from research.records import diagnostic_bytes, proposal

    data = dict(fits_sha256=sha256(source).hexdigest(), studies=studies)
    proposal("growth.json").write_bytes(diagnostic_bytes(data))


def score_csv(studies):
    """Export the slow-process screens with their stored simulation residuals."""
    from io import StringIO

    scores = []
    for name, study in studies.items():
        for sensor, report in study["fits"].items():
            for_sim = {"FR": report, "FG": report["stationary_simulation"], **report["joint_simulation"]}
            for code, row in report["models"].items():
                scores.append(
                    dict(
                        device=name,
                        sensor=sensor,
                        unit=report["unit"],
                        model=code,
                        min_s=min(report["tau_s"]),
                        max_s=max(report["tau_s"]),
                        early_max_s=report["early_max_s"],
                        baseline_log_rms=report["baseline_test"],
                        training_log_rms=row["train"],
                        alternating_log_rms=row["test"],
                        tail_log_rms=row["tail"],
                        gm_edge=row["edge"],
                        gm_s=row["time"],
                        early_gm_s=row["early_time"],
                        **{k: row["amplitudes"].get(k) for k in "FGR"},
                        **{"early_" + k: row["early_amplitudes"].get(k) for k in "FGR"},
                        simulation_vs_prediction=for_sim.get(code, {}).get("simulation_vs_prediction"),
                        simulation_vs_figure=for_sim.get(code, {}).get("simulation_vs_figure"),
                        screen=report["screen"] if code == "FR" else None,
                    )
                )
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(scores[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(scores)
    return stream.getvalue()


if __name__ == "__main__":
    run()
