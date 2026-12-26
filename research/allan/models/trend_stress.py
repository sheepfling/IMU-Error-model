"""Stress tests from individual stationary figures. Never override the fit screens.

All training uses the original observed samples. Hold out the late quarter
by index in logarithmic bins. This only tests sensitivity to a shorter
fitting window since all the samples share one printed curve.
"""

import numpy as np

from imu_error_model.qualification import figure_comparison, horizon_evidence, repeated_studies

from research.allan.models.growth import solve


ADIS = tuple(f"ADIS1647{part}-{suffix}" for part in (5, 7) for suffix in (1, 2, 3))
DIRECT = (*ADIS, "bmi088", "iphone_4", "sbg_pulse_40_v2", "xsens_mti_630")


def panel_for(device, sensor, axis):
    """Do not pool the two phone studies or use the provisional Niu curve to tune a fit."""
    if device == "iphone_4":
        (panel,) = [r for r in repeated_studies(device) if r.sensor == sensor and axis in r.traces]
        return panel, panel.traces[axis], 10000.
    panel = figure_comparison(device, sensor=sensor)
    if not panel or panel.provisional or set(panel.axes) != set("XYZ"):
        raise ValueError(f"Review {device} {sensor}")
    return panel, panel.axes[axis], horizon_evidence(device).source_record_s


def bins(t, keep):
    """Select one actual sample nearest each log-bin center to limit path-density bias."""
    relative = 4 * np.log10(t)
    codes = np.floor(relative + .5).astype(int)
    result = np.full(len(t), False)
    for k in np.unique(codes[keep]):
        choices = np.flatnonzero(keep & (codes == k))
        result[choices[np.argmin(abs(relative[choices] - k))]] = True
    return result


def selected(candidate: dict, change: float, allowance: float, stop: float, hump: float) -> str:
    """Choose a simple shape for a stress comparison, without conferring fit status."""
    losses = {c: v["calibration_rms"] for c, v in candidate.items()}
    # Require a material improvement in RMS over simpler alternatives.
    # Do not permit extrapolated walk solely because the stationary model falls.
    limit = max(.08, 2 * allowance)
    result = "F" if losses["F"] < .8 * losses["W"] else "W"
    if change > limit:
        rising = "FR" if losses["FR"] < .8 * losses["R"] else "R"
        if losses[rising] < .8 * losses[result] and candidate[rising]["late_slope"] > 0:
            return rising
    gm = candidate["FG"]
    # Also allow a bounded shoulder with little net change. Require the
    # extra term to reduce error on the withheld quarter as well.
    shoulder = (abs(change) <= limit and hump > limit
                and gm["prefix"]["last_quarter"]["rms"] < .8 * candidate["F"]["prefix"]["last_quarter"]["rms"])
    if ((change < -limit or shoulder) and losses["FG"] < .8 * losses[result] and
            not gm["grid_edge"] and gm["time_s"] * 2 < stop and (shoulder or gm["late_slope"] < 0)):
        return "FG"
    return result


def investigate(device: str, sensor: str, axis: str, *, allow_shoulder: bool = True) -> dict:
    """Save positions, estimates, late direction and the failed checks for one axis."""
    panel, trace, duration = panel_for(device, sensor, axis)
    t, y = np.array(trace.tau_s), np.array(trace.observed_si)
    # Pulse X has no visible 0.1 to 1 s gyro points. Use the first cluster
    # across all three axes. No inference about the path in the missing gap.
    start = .009 if device == "sbg_pulse_40_v2" else .1
    use = (t >= start) & (t <= (duration / 10 if duration else t.max()))
    if t.ndim != 1 or not np.all(np.diff(t) > 0) or not np.all(y > 0):
        raise ValueError("Expected positive, ordered observations")
    short = use & (t <= 1)
    n = np.exp(np.mean(np.log(y[short]*np.sqrt(t[short]))))
    w = (n*n/t)[None, :]
    train = bins(t, use & (t > 1.))
    if short.sum() < 3 or train.sum() < 6:
        raise ValueError(f"Insufficient readings for {device} {sensor} {axis}")
    points = np.flatnonzero(train)
    prefix = train & (t <= t[points[int(.75*len(points))-1]])
    late = points[t[points] >= t[points[-1]]/10]
    if len(late) < 3:
        raise ValueError("Check late samples")

    def slope(values):
        return np.polyfit(np.log10(t[late]), np.log10(values[late]), 1)[0]

    def error_stats(ratios):
        log = np.log10(ratios)
        return dict(rms=float(np.sqrt(np.mean(log**2))), maximum=float(max(abs(log))))

    candidate = {}
    estimates = {}
    for code in ("W", "F", "R", "FR", "FG"):
        fit = solve(t, w, y[None, :], train, code)
        split = solve(t, w, y[None, :], prefix, code)
        output = estimates[code] = fit["prediction"][0]
        candidate[code] = dict(
            calibration_rms=fit["train"], all_observations=error_stats(output[use]/y[use]),
            late_slope=slope(output), time_s=fit["time"], grid_edge=fit["edge"], amplitudes=fit["amplitudes"],
            prefix=dict(amplitudes=split["amplitudes"], time_s=split["time"],
                        last_quarter=error_stats((split["prediction"][0]/y)[train & ~prefix])),
        )
    allowance = trace.reading_allowance_decades
    change = np.log10(y[late[-1]] / y[late[0]])
    last_two = y[points[t[points] >= t[points[-1]]/100]]
    peak = np.argmax(last_two)
    hump = np.log10(last_two[peak] / min(last_two[:peak+1])) if peak < len(last_two)-1 else 0.
    model = selected(candidate, change, allowance, t[points[-1]], hump if allow_shoulder else 0.)
    prediction = estimates[model]
    measured = np.array(trace.predicted_si)
    interval = (t >= t[short][0]) & (t <= t[train][-1])
    return dict(
        title=panel.title, url=panel.url, sha256=panel.source_sha256, condition=panel.condition,
        sensor=sensor, axis=axis, record_s=duration,
        reading_allowance_decades=allowance, white_si=n,
        white_from_s=t[short].tolist(), train_s=t[train].tolist(),
        last_quarter_s=t[train & ~prefix].tolist(), late_s=t[late].tolist(),
        start_s=t[short][0], stop_s=t[train][-1],
        change_log10=change, hump_log10=hump, observed_slope=slope(y), models=candidate, model=model,
        nominal_in_span=error_stats(measured[interval]/y[interval]),
        selected_in_span=error_stats(prediction[interval]/y[interval]),
        selected_outside=error_stats(prediction[~interval]/y[~interval]) if np.any(~interval) else None,
        samples=dict(tau_s=t.tolist(), observation_si=y.tolist(),
                     nominal_si=measured.tolist(), scenario_si=prediction.tolist()),
    )


def stress_channels(device: str, config, paths: list) -> tuple[dict, dict]:
    """Generate an opt-in SI profile. Check the complete stored ADI vectors separately."""
    from imu_error_model import AxisConfig
    from research.allan.models.fit import UNITS
    from research.allan.models.growth import components

    axes = {}
    records = {}
    for name, sensor in (("gyroscope", "gyro"), ("accelerometer", "accel")):
        records[sensor] = traces = {a: investigate(device, sensor, a) for a in "XYZ"}
        # The schema has one GM time per sensor. Preserve a well-resolved
        # turnover ahead of a possible shoulder. Do not force them to share
        # a clock or alter the physical simulator.
        if sum(r["model"] == "FG" for r in traces.values()) > 1:
            for axis, r in traces.items():
                if r["model"] == "FG" and abs(r["change_log10"]) <= max(.08, 2*r["reading_allowance_decades"]):
                    traces[axis] = investigate(device, sensor, axis, allow_shoulder=False)
                    traces[axis]["simplification"] = "Omit weaker shoulder, only one GM time per sensor."
        chosen = [r["models"][r["model"]] for r in traces.values()]
        times = {c["time_s"] for c in chosen if c["time_s"]}
        if len(times) > 1:
            raise ValueError(f"Need one common GM time per channel for {device} {sensor}")

        def strengths(term):
            return tuple(c["amplitudes"].get(term, 0.) for c in chosen)

        settings = getattr(config, name).model_dump()
        settings.update(
            white_noise_density=0.,
            noise_covariance=np.diag([r["white_si"]**2 for r in traces.values()]).tolist(),
            flicker_bias_std=strengths("F"), flicker_min_correlation_time=1.,
            flicker_max_correlation_time=10000., flicker_components=16,
            bias_std=strengths("G"), bias_correlation_time=next(iter(times), None),
            bias_random_walk_density=strengths("R"),
        )
        axes[name] = cfg = AxisConfig.model_validate(settings)
        for i, (axis, r) in enumerate(traces.items()):
            sample = r["samples"]
            output = np.sqrt(sum(components(cfg, np.asarray(sample["tau_s"])).values()))[i]
            np.testing.assert_allclose(output, sample["scenario_si"], rtol=1.e-12, atol=0.)
            if device in ADIS:
                (path,) = [p for p in paths if p.sensor == sensor and device in p.devices]
                if path.sha256 != r["sha256"]:
                    raise ValueError("Inconsistent path reference")
                x, y, _ = path.coordinates(axis)
                use = (x >= -1.)
                times_s = 10.**x[use]
                source = 10.**y[use]*UNITS[path.unit]
                estimated = np.sqrt(sum(components(cfg, times_s).values()))[i]
                errors = abs(np.log10(estimated/source))
                worst = np.argmax(errors)
                r["all_path_centers"] = dict(
                    n=len(errors), peak=errors[worst], worst_s=times_s[worst],
                    max_with_allowance=errors[worst]+r["reading_allowance_decades"],
                    observed_si=source[worst], predicted_si=estimated[worst],
                )
    return axes, records
