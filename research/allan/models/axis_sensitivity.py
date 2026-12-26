"""Compare gyro flicker and walk constraints on the same withheld readings.

Run python -m research.allan.models.axis_sensitivity with SciPy. Research only.
"""

import csv
from zlib import crc32

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, studies, window
from imu_error_model import catalog
from research.allan.models.growth import HERE, UNITS, candidate, components, flicker, observations, solve

DEVICES = ("ADIS16500", "ADIS16501", "ADIS16507-2", "ADIS16507-3")
HORIZON = 7200


def split_masks(t):
    """Reserve both neighbors of the requested horizon in the last split."""
    index = np.arange(len(t))
    upper = np.searchsorted(t, HORIZON)
    if not 1 <= upper < len(t) or t[upper] == HORIZON:
        raise ValueError("Expected two readings bracketing 7200 s")
    return {
        "alternating": index % 2 == 0,
        "last_quarter": index < int(0.75 * len(t)),
        "from_lower_neighbor": index < upper - 1,
    }


def fit_axes(t, white, measured, train, model):
    """Return XYZ amplitudes in figure units and prediction at each figure tick."""
    from scipy.optimize import least_squares

    shape = flicker(t)
    if model == "shared_F_axis_R":

        def residual(x):
            variance = white + shape * x[0] ** 2 + (t / 3) * np.square(x[1:, None])
            return np.log10(variance[:, train] / measured[:, train] ** 2).ravel() / 2

        fit = least_squares(residual, [2, 0.01, 0.01, 0.01], bounds=(0, np.inf))
        if not fit.success:
            raise ValueError(fit.message)
        f, r = np.repeat(fit.x[0], 3), fit.x[1:]
    elif model in ("axis_F", "axis_F_axis_R"):
        code = "F" if model == "axis_F" else "FR"
        amps = [solve(t, white[i : i + 1], measured[i : i + 1], train, code)["amplitudes"] for i in range(3)]
        f = np.array([a["F"] for a in amps])
        r = np.array([a.get("R", 0.0) for a in amps])
    else:
        raise ValueError(model)
    return f, r, np.sqrt(white + shape * f[:, None] ** 2 + (t / 3) * r[:, None] ** 2)


def results(name):
    figure = studies()[name]["fits"]["gyro"]["figure"]
    t = np.array(figure["tau_s"])
    profile = catalog[name].resolve()
    gyro = profile.config.gyroscope
    unit = UNITS["°/h"]
    if figure["unit"] != "°/h" or set(figure["values"]) != set("XYZ"):
        raise ValueError("Expected axis-resolved gyroscope data in °/h")
    white = components(gyro, t)["W"] / unit**2
    measured = observations(figure)
    upper = np.searchsorted(t, HORIZON)
    for split, train in split_masks(t).items():
        for model in ("shared_F_axis_R", "axis_F", "axis_F_axis_R"):
            f, r, pred = fit_axes(t, white, measured, train, model)
            ratio = pred / measured
            if model == "axis_F_axis_R":
                cfg = candidate(gyro, {"F": f, "R": r}, unit)
                dt = profile.sample_period_s
                seed = crc32(f"{name}/{split}/XYZ".encode())
                check = window(cfg, dt, round(HORIZON / dt), np.random.default_rng(seed))
                np.testing.assert_allclose(np.sqrt(sum(components(cfg, t).values())) / unit, pred, rtol=1e-10)
            for i, axis in enumerate("XYZ"):
                row = dict(
                    device=name,
                    split=split,
                    model=model,
                    axis=axis,
                    train_max_s=t[train][-1],
                    held_out=int(sum(~train)),
                    held_out_log_rms=np.sqrt(np.mean(np.log10(ratio[i, ~train]) ** 2)),
                    flicker_deg_h=f[i],
                    walk_deg_h_per_sqrt_s=r[i],
                    lower_s=t[upper - 1],
                    upper_s=t[upper],
                    lower_fit_over_figure=ratio[i, upper - 1],
                    upper_fit_over_figure=ratio[i, upper],
                    both_withheld=not train[upper - 1] and not train[upper],
                    source_sha256=figure["sha256"],
                )
                if model == "axis_F_axis_R":
                    expected = check["sigma"][0][i] / unit
                    simulated = check["rms"][0][i] / unit
                    np.testing.assert_allclose(simulated, expected, rtol=0.08)
                    row.update(
                        seed=seed,
                        runs=RUNS,
                        windows=WINDOWS,
                        tau_s=check["tau_s"],
                        predicted_deg_h=expected,
                        simulated_deg_h=simulated,
                    )
                yield row


if __name__ == "__main__":
    rows = [row for name in DEVICES for row in results(name)]
    with (HERE / "results/axis_sensitivity.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)
    for name in DEVICES:
        for split in ("last_quarter", "from_lower_neighbor"):
            scores = [row["held_out_log_rms"] for row in rows if row["device"] == name and row["split"] == split]
            print(name, split, np.array(scores).reshape(3, 3).round(3))
