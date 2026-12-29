"""Sensitivity of the axis-by-axis two- and four-hour predictions to the fitting window and flicker band.

Research diagnostics only. Builds no new catalog profile or eligibility interval.
Use --native to also stream two hours of output with scalar checkpoint checks.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from zlib import crc32

import numpy as np

from examples.qualification.horizon import window, RUNS, WINDOWS
from examples.qualification.horizon_native import continuous, fingerprint
from imu_error_model import AxisConfig, ImuConfig
from imu_catalog import catalog
from imu_catalog.qualification import figure_comparison
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.forecast import audit, combined
from research.allan.models.growth import components, solve
from research.allan.horizons import OUT, write

FOLDER = OUT / "sensitivity"


def reconstruct(name, profile, requested, lag, upper):
    """Rebuild one fixed candidate and evaluate every ordinate, including the later endpoints."""
    base = catalog[name].resolve(profile)
    configs = {}
    records = []
    for sensor, field in (("gyro", "gyroscope"), ("accel", "accelerometer")):
        source = figure_comparison(name, profile, sensor=sensor)
        if not source or source.provisional or set(source.axes) != set("XYZ"):
            raise ValueError("Full non-provisional XYZ readings required")
        cfg = getattr(base.config, field)
        flicker, diffusion = [], []
        for j, axis in enumerate("XYZ"):
            trace = source.axes[axis]
            tau = np.asarray(trace.tau_s)
            obs = np.array([trace.observed_si])
            local = trace.at(requested)
            train = (tau <= requested / lag) & (tau < local.times_s[0])
            if trace.edge_height_decades:
                train &= ~np.isin(tau, trace.supplemental_s)
            white = components(cfg, tau)["W"][j : j + 1]
            solution = solve(tau, white, obs, train, "FR", upper=upper)
            flicker.append(solution.amplitudes["F"])
            diffusion.append(solution.amplitudes["R"])
            prediction = solution.prediction[0]
            delta = np.log10(prediction / obs[0])
            local_mask = np.isin(tau, local.times_s)
            upto = tau <= local.times_s[-1]
            height = np.maximum(
                trace.reading_allowance_decades,
                np.where(np.isin(tau, trace.supplemental_s), trace.edge_height_decades, 0),
            )
            worst = int(np.argmax(abs(delta)))
            records.append(
                dict(
                    device=name,
                    profile=profile,
                    requested_s=requested,
                    lag_factor=lag,
                    max_correlation_s=upper,
                    sensor=sensor,
                    axis=axis,
                    train_last_s=tau[train][-1],
                    held_out_s=local.times_s,
                    fit_flicker_si=flicker[-1],
                    fit_walk_si=diffusion[-1],
                    local_max_log_error=max(abs(delta[local_mask])),
                    reading_allowance_decades=max(height[local_mask]),
                    held_out_close=bool(np.all((np.abs(delta) + height)[local_mask] <= LOG_TOLERANCE)),
                    max_log_error_through_bracket=max(abs(delta[upto])),
                    all_readings_through_bracket_close=bool(np.all((np.abs(delta) + height)[upto] <= LOG_TOLERANCE)),
                    worst_time_s=tau[worst],
                    worst_prediction_over_figure=10 ** delta[worst],
                    all_readings_close=bool(np.all(np.abs(delta) + height <= LOG_TOLERANCE)),
                    full_log_rms=np.sqrt(np.mean(delta**2)),
                    source_sha256=source.source_sha256,
                )
            )
        # Replace, never layer the new fit on top of an existing drift term.
        configs[field] = AxisConfig.model_validate(
            dict(
                cfg.model_dump(),
                bias_std=0.0,
                bias_correlation_time=None,
                bias_random_walk_density=diffusion,
                flicker_bias_std=flicker,
                flicker_min_correlation_time=1.0,
                flicker_max_correlation_time=upper,
                flicker_components=16,
            )
        )
    return ImuConfig(**configs), base.sample_period_s, records


def check(task):
    name, profile, t, native = task
    tag = f"{name}-{profile}-{t}"
    seed = crc32(("sensitivity/" + tag).encode())
    rows = []
    for upper in (1000, 10000, 100000):
        for lag in (2, 4):
            cfg, dt, records = reconstruct(name, profile, t, lag, upper)
            rows.extend(records)
            if (upper, lag) == (10000, 2):
                chosen = cfg
    # The native test is a separate two-hour record. It cannot estimate ADEV at two hours.
    simulated = []
    for k, axis in enumerate((chosen.gyroscope, chosen.accelerometer)):
        rng = np.random.default_rng([seed, k, t])
        w = window(axis, dt, round(t / dt), rng)
        np.testing.assert_allclose(w["rms"][0], w["sigma"][0], rtol=0.08)
        expected = np.sqrt(sum(components(axis, np.array([w["tau_s"]])).values()))[:, 0]
        np.testing.assert_allclose(expected, w["continuous_deviation"], rtol=1e-10)
        for j, a in enumerate("XYZ"):
            simulated.append(
                dict(
                    device=name,
                    profile=profile,
                    sensor=("gyro", "accel")[k],
                    axis=a,
                    averaging_s=t,
                    seed_entropy=[seed, k, t],
                    lag_factor=2,
                    upper_correlation_s=10000,
                    dt_s=dt,
                    record_s=w["record_s"],
                    paths=RUNS,
                    blocks=WINDOWS,
                    continuous_adev_si=expected[j],
                    discrete_adev_si=w["sigma"][0][j],
                    empirical_adev_si=w["rms"][0][j],
                    simulated_adev_p10_p50_p90_si=np.array(w["allan_quantiles"])[:, j].tolist(),
                )
            )
    if native:
        path = FOLDER / (tag + ".native.json")
        data = json.loads(path.read_bytes()) if path.exists() else {}
        if data.get("config_key") != fingerprint(chosen, dt, seed):
            data = continuous(chosen, dt, seed)
            path.write_text(json.dumps(data, allow_nan=False))
    return rows, simulated


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    FOLDER.mkdir(exist_ok=True, parents=True)
    tasks = [
        (r["device"], r["profile"], r["averaging_s"], args.native)
        for r in combined(audit())
        # Keep the centerline cohort, including fits sensitive to plot coordinates.
        if r["model"] == "FR" and r["central_close"] and r["averaging_s"] in (7200, 14400)
    ]
    rows = []
    simulations = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        for task, (review, sim) in zip(tasks, pool.map(check, tasks), strict=True):
            rows.extend(review)
            simulations.extend(sim)
            print(task[:3], len(review), len(sim), flush=True)
    write(rows, FOLDER / "window_and_band.csv")
    write(simulations, FOLDER / "simulation.csv")
