"""Rolling-origin diagnostic on held-out figure points. No configurations are written.

This is a test of what an earlier part of a trace predicts. The points come
from the same publication. They are not independent hardware measurements.
"""

from collections import defaultdict
from functools import lru_cache
from math import log10, sqrt

import numpy as np

from examples.qualification.horizon import TIMES
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import AxisTrace, figure_comparison, profile_scope
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.growth import components, solve, candidate
from research.allan.horizons import OUT, write


def response(params, white_n, targets):
    cfg = candidate(AxisConfig(white_noise_density=white_n), params, 1.0)
    predicted = np.sqrt(sum(components(cfg, np.asarray(targets)).values()))[0]
    return tuple(predicted.tolist())


@lru_cache(maxsize=4096)
def predict(times, values, white_n, targets, model):
    """The solver never sees a later ordinate, even during initialization."""
    if not max(times) < min(targets):
        raise ValueError("Training overlaps the held-out readings")
    tau = np.asarray(times)
    white = np.square(white_n) / tau[None, :]
    fitted = solve(tau, white, np.asarray([values]), np.ones(len(tau), dtype=bool), model)
    return fitted.amplitudes, response(fitted.amplitudes, white_n, targets)


def prefix_indices(trace, requested, lag, first_target):
    return tuple(
        i
        for i, t in enumerate(trace.tau_s)
        if not (trace.edge_position_decades and t in trace.supplemental_s)
        and t <= requested / lag
        and t < first_target
    )


def score(params, prediction, measured, local, allowance):
    ratios = [m / p for m, p in zip(measured, prediction, strict=True)]
    errors = [log10(v) for v in ratios]
    return dict(
        flicker_target_si=float(params["F"]),
        bias_walk_driver_si=float(params["R"]) if "R" in params else None,
        prediction_si=prediction,
        observed_over_forecast=ratios,
        observed_over_original=local.observed_over_model,
        original_close=local.status == "close",
        log_rms=sqrt(sum(x * x for x in errors) / len(errors)),
        reading_allowance_decades=allowance,
        central_close=max(map(abs, errors)) <= LOG_TOLERANCE,
        forecast_close=max(map(abs, errors)) <= LOG_TOLERANCE - allowance,
    )


def forecasts(trace: AxisTrace, n: float, requested: int):
    local = trace.at(requested)
    if not local.observed_over_model or local.edge_sensitive:
        return
    measured = tuple(trace.observed_si[trace.tau_s.index(t)] for t in local.times_s)
    edge_height = trace.edge_height_decades if any(t in trace.supplemental_s for t in local.times_s) else 0.0
    allowance = max(trace.reading_allowance_decades, edge_height)
    for lag in (2, 4):
        train = prefix_indices(trace, requested, lag, local.times_s[0])
        if len(train) < 6 or trace.tau_s[train[-1]] / trace.tau_s[0] < 10:
            continue
        times = tuple(trace.tau_s[j] for j in train)
        values = tuple(trace.observed_si[j] for j in train)
        for model in ("F", "FR"):
            params, prediction = predict(times, values, n, local.times_s, model)
            yield dict(
                averaging_s=requested,
                lag_factor=lag,
                model=model,
                train_first_s=times[0],
                train_last_s=times[-1],
                train_count=len(times),
                held_out_s=list(local.times_s),
                held_out_si=measured,
                fixed_white_n_si=n,
                **score(params, prediction, measured, local, allowance),
            )


def audit():
    for row in catalog.offerings():
        use = profile_scope(row.device, row.profile, seed=117 if row.requires_seed else None)
        for sensor in ("gyro", "accel"):
            f = figure_comparison(row.device, row.profile, sensor=sensor)
            if not f:
                continue
            for axis, trace in f.axes.items():
                n = getattr(use, sensor).white_input_si(axis)
                if n is None:
                    continue
                for t in TIMES:
                    for record in forecasts(trace, n, t):
                        yield dict(
                            device=row.device,
                            profile=row.profile,
                            sensor=sensor,
                            axis=axis,
                            source_sha256=f.source_sha256,
                            source=f.title,
                            provisional=f.provisional,
                            **record,
                        )


def shared_fit(samples, first_target, code):
    """Fit a single slow response to three axes, keeping each point's white intensity."""
    times, values, densities = (np.array(column, dtype=float) for column in zip(*sorted(samples), strict=True))
    if times[-1] >= first_target:
        raise ValueError("Pooled training reaches a held-out reading")
    white = np.square(densities) / times
    fit = solve(times, white[None, :], values[None, :], np.ones(len(times), dtype=bool), code)
    return fit.amplitudes


def pooled(rows):
    """Compare with the independent fits on the very same earlier and later readings.

    Only complete XYZ panels enter the shared fit. Each observation keeps its
    original time and axis-specific white term. Combining the residuals avoids
    imposing an identical extraction grid or averaging the plotted ordinates.
    """
    groups = defaultdict(dict)
    for r in rows:
        if r["provisional"] or r["axis"] == "unspecified" or r["averaging_s"] < 7200:
            continue
        key = r["device"], r["profile"], r["sensor"], r["averaging_s"], r["lag_factor"], r["model"]
        if r["axis"] in groups[key]:
            raise ValueError("Duplicate axis in pooled forecast")
        groups[key][r["axis"]] = r
    for (device, profile, sensor, requested, lag, code), xyz in groups.items():
        if set(xyz) != set("XYZ"):
            continue
        panel = figure_comparison(device, profile, sensor=sensor)
        samples = []
        first_target = min(r["held_out_s"][0] for r in xyz.values())
        for axis, r in xyz.items():
            trace = panel.axes[axis]
            indices = prefix_indices(trace, requested, lag, r["held_out_s"][0])
            if len(indices) != r["train_count"] or trace.tau_s[indices[-1]] != r["train_last_s"]:
                raise ValueError("Mismatched forecast grids")
            samples.extend((trace.tau_s[j], trace.observed_si[j], r["fixed_white_n_si"]) for j in indices)
        if max(sample[0] for sample in samples) >= first_target:
            # A neighboring axis has already seen the beginning of the target interval.
            continue
        params = shared_fit(samples, first_target, code)
        for axis, r in xyz.items():
            y = response(params, r["fixed_white_n_si"], r["held_out_s"])
            local = panel.axes[axis].at(requested)
            yield {
                **r, **score(params, y, r["held_out_si"], local, r["reading_allowance_decades"]),
                "per_axis_prediction_si": r["prediction_si"], "per_axis_log_rms": r["log_rms"],
                "per_axis_close": r["forecast_close"],
            }


def combined(rows):
    """Require both channels and all named axes at both lookbacks, without cherry-picking."""
    groups = defaultdict(dict)
    for r in rows:
        if not r["provisional"]:
            groups[r["device"], r["profile"], r["averaging_s"], r["model"]][r["sensor"], r["axis"], r["lag_factor"]] = r
    for (name, key, t, model), group in groups.items():
        if set(group) != {(s, a, lag) for s in ("gyro", "accel") for a in "XYZ" for lag in (2, 4)}:
            continue
        yield dict(
            device=name,
            profile=key,
            averaging_s=t,
            model=model,
            original_close=all(r["original_close"] for r in group.values()),
            half_close=all(r["forecast_close"] for r in group.values() if r["lag_factor"] == 2),
            quarter_close=all(r["forecast_close"] for r in group.values() if r["lag_factor"] == 4),
            central_close=all(r["central_close"] for r in group.values()),
            both_close=all(r["forecast_close"] for r in group.values()),
            max_abs_log_error=max(abs(log10(x)) for r in group.values() for x in r["observed_over_forecast"]),
            max_prediction_change_factor=max(
                max(x / y, y / x)
                for (s, a, lag), r in group.items()
                if lag == 2
                for x, y in zip(r["prediction_si"], group[s, a, 4]["prediction_si"], strict=True)
            ),
        )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    rows = list(audit())
    pairs = list(combined(rows))
    write(rows, OUT / "forecast.csv")
    write(pairs, OUT / "forecast_both.csv")
    shared = list(pooled(rows))
    write(shared, OUT / "forecast_shared.csv")
    write(list(combined(shared)), OUT / "forecast_shared_both.csv")
    for time in TIMES:
        for code in ("F", "FR"):
            subset = [r for r in pairs if r["averaging_s"] == time and r["model"] == code]
            if subset:
                print(
                    time,
                    code,
                    len(subset),
                    *(
                        sum(r[k] for r in subset)
                        for k in ("original_close", "half_close", "quarter_close", "both_close")
                    ),
                )
