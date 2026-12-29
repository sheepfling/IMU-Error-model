"""Compare source readings with predictions at the same τ and independent, native-grid simulations."""

from zlib import crc32

import numpy as np

from examples.qualification.horizon import WINDOWS, window
from imu_error_model import AxisConfig, ImuConfig
from imu_catalog.qualification.analytical import components


def ensemble(axis: AxisConfig, dt: float, times: list[float], runs: int, seed: int, scale: float) -> dict:
    """Return simulated and exact discrete deviations as time-major XYZ arrays in display units."""
    if runs < 128:
        raise ValueError("Use at least 128 independent paths per averaging time")
    ####
    rng = np.random.default_rng(seed)
    sizes = sorted({round(t / dt) for t in times if t >= dt})
    rows = [window(axis, dt, n, rng, runs) for n in sizes]
    return dict(
        runs=runs, seed=seed, windows=WINDOWS, sample_period_s=dt, factors=sizes,
        tau_s=[r["tau_s"] for r in rows], record_s=[r["record_s"] for r in rows],
        expected=(np.asarray([r["sigma"][0] for r in rows]) * scale).tolist(),
        simulated=(np.asarray([r["rms"][0] for r in rows]) * scale).tolist(),
        method="Independent paths per scale. RMS of non-overlapping Allan deviations from exact native "
               "block transitions for additive processes before clipping and rounding.",
    )
####


def reconcile(sources: dict, config: ImuConfig, dt: float, key: str, runs: int, board: dict | None) -> dict:
    """Map sensor names to configured and optional board simulations, keeping source coordinates intact."""
    result = {}
    for sensor, source in sources.items():
        field = "gyroscope" if sensor == "gyro" else "accelerometer"
        scale = 180 / np.pi if sensor == "gyro" else 1.
        traces = source["traces"]
        times = sorted({t for trace in traces.values() for t in trace["tau_s"]})
        if not times:
            continue
        ####
        grid = times + [t for t in (3600, 7200, 14400, 28800, 43200, 86400) if times[0] <= t <= times[-1]]
        panel = result[sensor] = {}
        if runs:
            panel["selected"] = ensemble(getattr(config, field), dt, grid, runs, crc32((key + sensor).encode()), scale)
        ####
        if board:
            if source["source_sha256"] != board["source_sha256"] or key != board["device"] + "/nominal":
                raise ValueError("Board fit and digitization must refer to the same study and device")
            ####
            fit = getattr(ImuConfig.model_validate(board["config"]), field)
            for i, name in enumerate("XYZ"):
                trace = traces[name]
                tau = np.asarray(trace["tau_s"])
                terms = components(fit, tau)
                trace["board_deviation"] = (np.sqrt(np.asarray(sum(terms.values()))[i]) * scale).tolist()
                trace["board_variances"] = {k: (v[i] * scale**2).tolist() for k, v in terms.items()}
            ####
            if runs:
                panel["board"] = ensemble(fit, board["sample_period_s"], grid, runs,
                                          crc32((key + sensor + "board").encode()), scale)
            ####
        ####
    ####
    return result
####
