"""Offline, exploratory identification at actual source points. No qualification writes."""

import csv
from dataclasses import asdict
import json
from pathlib import Path
from zlib import crc32

import numpy as np

from examples.catalog.allan import block_samples, density_covariance
from examples.catalog.cases import components, scores, residual_metrics as metrics
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import (
    AxisTrace,
    figure_comparison,
    horizon_evidence,
    profile_scope,
    repeated_studies,
)
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.audit import audit
from research.allan.models.growth import MODELS, candidate, solve


def weights(trace: AxisTrace, record_s: float | None) -> np.ndarray:
    """Balance occupied log decades. Spread and finite record penalties are heuristic, not confidence."""
    t = np.asarray(trace.tau_s)
    _, group, counts = np.unique(np.floor(np.log10(t)), return_inverse=True, return_counts=True)
    w = 1.0 / counts[group]
    if trace.source_interval_si:
        low, high = np.asarray(trace.source_interval_si).T
        w /= 1 + (np.log10(high / low) / (2 * LOG_TOLERANCE)) ** 2
    if record_s:
        w *= np.minimum(1.0, record_s / (10 * t))
    return w


def simulate(cfg: AxisConfig, t: np.ndarray, dt: float, seed: int) -> list[dict]:
    """Independent adjacent block pairs at native integer factors, prior to output electronics."""
    rng = np.random.default_rng(seed)
    results = []
    for size in np.unique(2 ** np.maximum(0, np.rint(np.log2(t / dt)).astype(int))):
        tau = float(size * dt)
        if not t[0] <= tau <= t[-1]:
            continue
        y = block_samples(cfg, dt, int(size), rng, 2, 2048)
        empirical = np.sqrt(np.mean((y[1] - y[0]) ** 2) / 2)
        expected = np.sqrt(sum(components(cfg, np.array([tau])).values())[0, 0])
        results.append(dict(tau_s=tau, empirical_si=empirical, analytical_si=expected, ratio=empirical / expected))
    return results


def identify(trace: AxisTrace, white: np.ndarray, record: float | None, dt: float, seed: int, *, free=False) -> dict:
    """Screen one axis. A free white input replaces the specification only in a sensitivity run."""
    t = np.array(trace.tau_s)
    y = np.array([trace.observed_si])
    w = weights(trace, record)
    original = ~np.isin(t, trace.supplemental_s)
    order = np.cumsum(original)
    train = original & (order % 2 == 1)
    prefix = original & (order <= int(0.75 * original.sum()))
    if original.sum() < 8 or np.log10(t[original][-1] / t[original][0]) < 1:
        return dict(reason="Insufficient original readings")
    results = {}
    for code in MODELS:
        if free:
            code = "N" if code == "W" else "N" + code
        trial = solve(t, white, y, train, code, weights=w)
        cut = solve(t, white, y, prefix, code, weights=w)
        ratio = (trial.prediction / y)[0]
        hold = metrics(ratio[original & ~train])
        tail = metrics((cut.prediction / y)[0, original & ~prefix])
        extra = metrics(ratio[~original]) if (~original).any() else None
        results[code] = dict(
            supplemental=extra,
            **scores(t, ratio),
            held_out=hold,
            tail=tail,
            amplitudes_si=trial.amplitudes,
            correlation_s=trial.time,
            prefix_amplitudes_si=cut.amplitudes,
            prefix_correlation_s=cut.time,
            grid_boundary=trial.edge or cut.edge,
            score=max(hold["rms_decades"], tail["rms_decades"], extra["rms_decades"] if extra else 0.0),
        )
    # Do not resolve differences smaller than the reading precision. Avoid grid-edge times.
    valid = [
        k
        for k, r in results.items()
        if not r["grid_boundary"] and r["score"] + trace.reading_allowance_decades <= LOG_TOLERANCE
    ]
    report = dict(
        candidates=results, seed=seed, training_s=t[train].tolist(), prefix_s=t[prefix].tolist(), weights=w.tolist()
    )
    if not valid:
        return dict(**report, reason="No robust held-out match")
    best = min(results[k]["score"] for k in valid)
    contenders = [k for k in valid if results[k]["score"] <= best + trace.reading_allowance_decades]

    def complexity(k):
        return (0 if k in ("W", "N") else len(k) + int("G" in k), results[k]["score"])

    key = min(contenders, key=complexity)
    result = results[key]
    cfg = candidate(
        AxisConfig(white_noise_density=result["amplitudes_si"].get("N", float(np.sqrt(white[0, 0] * t[0])))),
        result["amplitudes_si"],
        1.0,
        result["correlation_s"],
    )
    pred = np.sqrt(sum(components(cfg, t).values()))[0]
    np.testing.assert_allclose(pred / y[0], result["predicted_over_reading"], rtol=1e-9)
    sample = t[np.unique(np.linspace(0, len(t) - 1, 9).astype(int))]
    return dict(
        **report,
        exploratory_choice=key,
        competing_shapes=contenders,
        isolated_config=cfg.model_dump(mode="json"),
        simulation=simulate(cfg, sample, dt, seed),
        sample_period_s=dt,
    )


def transfer(row: dict, trace: AxisTrace) -> dict | None:
    """Test an existing choice against another recording only within occupied source intervals."""
    if not row.get("isolated_config"):
        return None
    original = AxisTrace(**row["trace"])
    t = np.array([v for v in trace.tau_s if original.at(v).observed_over_model])
    if not t.size:
        return None
    cfg = AxisConfig.model_validate(row["isolated_config"])
    pred = np.sqrt(sum(components(cfg, t).values()))[0]
    observed = np.asarray(trace.observed_si)[np.isin(trace.tau_s, t)]
    return dict(key=row["key"], tau_s=t.tolist(), **scores(t, pred / observed))


def report() -> dict:
    rows = []
    for channel in audit():
        d, p, s = channel.device, channel.profile, channel.channel
        source = figure_comparison(d, p, sensor=s)
        if not source:
            continue
        horizon = horizon_evidence(d, p)
        dt = catalog[d].resolve(p, seed=channel.seed).sample_period_s
        for a, tr in source.axes.items():
            if not tr.predicted_si:
                continue
            t = np.array(tr.tau_s)
            i = 0 if a == "unspecified" else "XYZ".index(a)
            curves = {k: np.broadcast_to(v, (3, len(t)))[i] for k, v in components(channel.inputs, t).items()}
            pred = np.sqrt(sum(curves.values()))
            np.testing.assert_allclose(pred, tr.predicted_si, rtol=1e-7, atol=0)
            key = f"{d}/{p}/{s}/{a}"
            row = dict(
                key=key,
                source=source.title,
                url=source.url,
                sha256=source.source_sha256,
                condition=source.condition,
                shared_devices=source.shared_devices,
                provisional=source.provisional,
                trace=asdict(tr),
                process_basis=channel.terms,
                parameters=channel.inputs.model_dump(mode="json"),
                component_variances_si={k: v.tolist() for k, v in curves.items()},
                record_s=horizon.source_record_s,
                baseline=scores(t, pred / tr.observed_si),
            )
            row["noise_input"] = profile_scope(d, p, seed=channel.seed).noise_input
            row["source_revision"] = channel.source_revision
            row["source_inputs"] = channel.source_inputs
            row["gap_indices"] = tr.gap_indices()
            if p == "nominal" and not source.provisional:
                row.update(identify(tr, curves["W"][None, :], horizon.source_record_s, dt, crc32(key.encode())))
                if "exploratory_choice" not in row:
                    row["free_white_sensitivity"] = identify(
                        tr,
                        np.zeros((1, len(t))),
                        horizon.source_record_s,
                        dt,
                        crc32((key + "/free").encode()),
                        free=True,
                    )
            else:
                row["reason"] = (
                    "Provisional interpretation" if source.provisional else "Alternative profile comparison only"
                )
            rows.append(row)
    repeats = []
    for d in catalog:
        for panel in repeated_studies(d):
            for name, tr in panel.traces.items():
                related = [
                    row
                    for row in rows
                    if row["key"]
                    in (f"{d}/nominal/{panel.sensor}/{panel.axis}", f"{d}/nominal/{panel.sensor}/unspecified")
                ]
                check = transfer(related[0], tr) if related else None
                screen = None
                if not related and d != "iphone_4" and tr.predicted_si:
                    # Do not pool different devices, unidentified axes or incompatible conditions.
                    profile = catalog[d].resolve()
                    axis = profile.config.gyroscope if panel.sensor == "gyro" else profile.config.accelerometer
                    density = density_covariance(axis).diagonal()
                    if panel.axis != "unspecified" or np.all(density == density[0]):
                        i = 0 if panel.axis == "unspecified" else "XYZ".index(panel.axis)
                        white = density[i] / np.array([tr.tau_s])
                        screen = identify(
                            tr,
                            white,
                            panel.record_s,
                            profile.sample_period_s,
                            crc32(f"{d}/{panel.group}/{name}".encode()),
                        )
                repeats.append(
                    dict(
                        record_s=panel.record_s,
                        sample_hz=panel.sample_hz,
                        url=panel.url,
                        separate_screen=screen,
                        transfer=check,
                        device=d,
                        title=panel.title,
                        sha256=panel.source_sha256,
                        condition=panel.condition,
                        group=panel.group,
                        axis=panel.axis,
                        sensor=panel.sensor,
                        name=name,
                        trace=asdict(tr),
                        comparison=scores(np.array(tr.tau_s), np.array(tr.predicted_si) / tr.observed_si)
                        if tr.predicted_si
                        else None,
                    )
                )
    return dict(
        primary=rows,
        separate_recordings=repeats,
        design=dict(
            version=1,
            si_units={"gyro": "rad/s", "accel": "m/s²"},
            flicker_band_s=[1, 10000],
            flicker_components=16,
            tolerance_decades=LOG_TOLERANCE,
            pairs_per_axis=2048,
            scope="Single-axis exploratory shapes only. No profile or duration approval.",
        ),
    )


def summary(data: dict, path: Path) -> None:
    """One line per configured comparison. Keep refitted noise strictly separate."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "device/profile/sensor/axis",
                "source",
                "noise_input",
                "provisional",
                "points",
                "first_tau_s",
                "last_tau_s",
                "gaps",
                "configured_rms_decades",
                "median_factor",
                "max_factor",
                "last_reading_over_configured",
                "fixed_white_screen",
                "test_rms_decades",
                "tail_rms_decades",
                "alternatives_within_resolution",
                "free_white_sensitivity",
                "url",
            ]
        )
        for row in data["primary"]:
            tau = row["trace"]["tau_s"]
            metrics = row["baseline"]["overall"]
            shape = row.get("exploratory_choice")
            choice = row.get("candidates", {}).get(shape)
            free = row.get("free_white_sensitivity", {})
            writer.writerow(
                [
                    row["key"],
                    row["source"],
                    row["noise_input"],
                    row["provisional"],
                    len(tau),
                    tau[0],
                    tau[-1],
                    len(row["gap_indices"]),
                    metrics["rms_decades"],
                    metrics["median_factor"],
                    metrics["max_factor"],
                    1 / row["baseline"]["predicted_over_reading"][-1],
                    shape or row["reason"],
                    choice and choice["held_out"]["rms_decades"],
                    choice and choice["tail"]["rms_decades"],
                    " ".join(k for k in row.get("competing_shapes", []) if k != shape),
                    free.get("exploratory_choice", free.get("reason")),
                    row["url"],
                ]
            )


if __name__ == "__main__":
    data = report()
    out = Path("artifacts/curve-agreement.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    summary(data, out.with_suffix(".csv"))
    print(out, len(data["primary"]), len(data["separate_recordings"]))
