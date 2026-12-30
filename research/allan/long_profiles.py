"""Screen alternative bias models against digitized readings and simulate survivors."""

import csv
import json
from hashlib import sha256
from pathlib import Path
from typing import Literal
from zlib import crc32

import numpy as np

from examples.qualification import horizon
from examples.qualification.horizon import RUNS, TIMES, WINDOWS, support, window
from examples.qualification.horizon_native import continuous, fingerprint
from imu_error_model import AxisConfig, ImuConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument, ProfileSource
from research.allan.models.fit import HERE, UNITS
from research.allan.models.growth import components

OUT = Path("artifacts/long-profiles")
FIELDS: dict[Literal["gyro", "accel"], str] = {"gyro": "gyroscope", "accel": "accelerometer"}


def screen(name, sensor, axis, trial, figure):
    if (
        trial["source_sha256"] != figure["sha256"]
        or trial["tau_s"] != figure["tau_s"]
        or trial["unit"] != figure["unit"]
    ):
        raise ValueError("Mismatched source")
    code = "FR" if trial["screen"] else "F"
    model = trial["models"][code]
    unit = UNITS[trial["unit"]]
    amps = model["amplitudes"]
    fitted = AxisConfig.model_validate(
        dict(
            axis.model_dump(),
            bias_std=0.0,
            bias_correlation_time=None,
            bias_random_walk_density=amps.get("R", 0.0) * unit,
            flicker_bias_std=amps["F"] * unit,
            flicker_components=16,
            flicker_min_correlation_time=1.0,
            flicker_max_correlation_time=10000.0,
        )
    )
    baseline = support(name, sensor, axis)
    late = support(name, sensor, fitted)
    failures = []
    if model["test"] >= min(0.15, 0.8 * trial["baseline_test"]):
        failures.append("alternating ticks")
    if model["tail"] > 0.15:
        failures.append("last quarter")
    if not late or not baseline or set(late["axes"]) != set(figure["values"]):
        failures.append("missing late readings")
    else:
        for label, row in late["axes"].items():
            if row["log_rms"] > 0.15 or row["log_rms"] >= baseline["axes"][label]["log_rms"]:
                failures.append(f"{label} late residual")
    tau = np.array(figure["tau_s"])
    predicted = np.sqrt(sum(components(fitted, tau).values())) / unit
    # Check the reconstructed profile against the stored validation score.
    errors = [
        np.log10(predicted[0 if a == "unspecified" else "XYZ".index(a), 1::2] / np.array(y)[1::2])
        for a, y in figure["values"].items()
    ]
    np.testing.assert_allclose(np.sqrt(np.mean(np.square(errors))), model["test"], atol=1e-10)
    return fitted, dict(
        first_s=tau[0],
        code=code,
        failures=failures,
        baseline=baseline,
        late=late,
        validation=model["test"],
        tail=model["tail"],
        baseline_test=trial["baseline_test"],
    )


def prepare(name, study, trial):
    p = catalog[name].resolve()
    if p.config.model_dump(mode="json") != study["baseline"] or p.sample_period_s != study["sample_period_s"]:
        raise ValueError(f"Stale study for {name}")
    axes, scores = {}, {}
    sources = list(p.metadata.sources)
    for sensor, field in FIELDS.items():
        f = study["fits"][sensor]["figure"]
        axes[field], scores[sensor] = screen(name, sensor, getattr(p.config, field), trial["fits"][sensor], f)
        if f.get("image_url"):
            sources.append(ProfileSource.model_validate(dict(url=f["image_url"], date="2026-12-25")))
    if any(s["failures"] for s in scores.values()):
        return None, scores
    tags = [t for t in p.metadata.tags if t != "white_noise_only"]
    doc = ProfileDocument(
        model_name=p.model_name + "_LONG_FIT",
        sample_period_s=p.sample_period_s,
        metadata=p.metadata.model_copy(
            update=dict(revision="long-fit-v1", sources=tuple(sources), active=False, tags=(*tags, "experimental_fit"))
        ),
        **axes,
    )
    return doc, scores


def run(item):
    name, doc, scores = item
    dt = doc.sample_period_s
    cfg = ImuConfig(accelerometer=doc.accelerometer, gyroscope=doc.gyroscope)
    seed = crc32((name + "/long-fit-v1").encode())
    path = OUT / f"{name}.native.json"
    native = json.loads(path.read_bytes()) if path.exists() else {}
    if native.get("config_key") != fingerprint(cfg, dt, seed):
        native = continuous(cfg, dt, seed)
        path.write_text(json.dumps(native, allow_nan=False))
    for i, (sensor, field) in enumerate(FIELDS.items()):
        scores[sensor]["windows"] = [
            dict(window(getattr(cfg, field), dt, round(t / dt), np.random.default_rng([seed, i, t])), requested_s=t)
            for t in TIMES
        ]
        score = scores[sensor]
        # Limit the overlay to figure support. Report projections separately.
        t = np.geomspace(score["first_s"], score["late"]["max_s"], 150)
        factor = 180 / np.pi if sensor == "gyro" else 1
        v = np.asarray(sum(components(getattr(cfg, field), t).values()) * factor**2)
        score["curve"] = dict(tau=t.tolist(), values=[np.sqrt(v).tolist(), v.tolist()])
        points = [w for w in score["windows"] if t[0] <= w["tau_s"] <= t[-1]]
        empirical = np.array([w["rms"][0] for w in points]).T * factor
        score["simulation"] = dict(
            tau=[w["tau_s"] for w in points], values=[empirical.tolist(), (empirical**2).tolist()]
        )
        for w in score["windows"]:
            np.testing.assert_allclose(w["rms"][0], w["sigma"][0], rtol=0.08)
    (OUT / f"{name}.json").write_text(doc.model_dump_json(indent=2))
    print(name, "verified", flush=True)
    return name, dict(document=doc.model_dump(mode="json"), scores=scores, native=native, runs=RUNS, blocks=WINDOWS)


def score_csv(results) -> str:
    from io import StringIO

    with StringIO() as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "device sensor axis profile model baseline_test fit_test prefix_tail baseline_late fit_late first_late_s last_late_s source_end_s figure_ratio fit_ratio decision".split()
        )
        for name, result in sorted(results.items()):
            for sensor, s in result["scores"].items():
                late = s["late"]
                if not late:
                    continue
                for axis, row in late["axes"].items():
                    baseline = s["baseline"]["axes"][axis]
                    values = [
                        s["baseline_test"],
                        s["validation"],
                        s["tail"],
                        baseline["log_rms"],
                        row["log_rms"],
                        late["first_s"],
                        late["last_s"],
                        late["max_s"],
                        row["figure_ratio"],
                        row["model_ratio"],
                    ]
                    writer.writerow(
                        [
                            name,
                            sensor,
                            axis,
                            "experimental" if result["document"] else "withheld",
                            s["code"],
                            *[f"{v:.7g}" for v in values],
                            ", ".join(s["failures"]) or "sensor passes",
                        ]
                    )


        return stream.getvalue()


def review_candidates():
    """Review the candidate documents once, without requiring native simulation reports."""
    raw = (HERE / "reviewed/fits.json").read_text().encode()
    growth = (HERE / "reviewed/growth.json").read_bytes()
    data = json.loads(growth)
    if data["fits_sha256"] != sha256(raw).hexdigest():
        raise ValueError("Stale growth study")
    results = {}
    for name, study in json.loads(raw).items():
        doc, scores = prepare(name, study, data["studies"][name])
        results[name] = dict(document=doc, scores=scores)
    return results


def main():
    from concurrent.futures import ProcessPoolExecutor
    from research.records import destination

    OUT.mkdir(parents=True, exist_ok=True)
    results = review_candidates()
    jobs = [(name, r["document"], r["scores"]) for name, r in results.items() if r["document"]]
    print("Testing", [j[0] for j in jobs], flush=True)
    with ProcessPoolExecutor(max_workers=5) as pool:
        results.update(pool.map(run, jobs))
    destination("allan.long_profiles").write_text(score_csv(results), encoding="utf-8", newline="")
    versions = {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in (Path(__file__), Path(horizon.__file__), HERE / "reviewed/growth.json")
    }
    (OUT / "report.json").write_text(json.dumps(dict(versions=versions, results=results), allow_nan=False))


if __name__ == "__main__":
    main()
