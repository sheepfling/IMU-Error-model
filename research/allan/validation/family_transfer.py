"""Can an unnamed instrument explain another study without guessing its grade or axis alignment?"""

from collections.abc import Mapping, Sequence
from itertools import permutations

import numpy as np

from examples.catalog.family_studies import family_data
from imu_error_model import AxisConfig
from imu_catalog.qualification.analytical import components, ou_variance
from research.allan.models.adis_paths import Candidate, PathData, candidate, configure
from research.allan.models.growth import flicker
from research.allan.models.sparse_figures import SparseData, family_paths, grade_models, score


def pooled(paths: dict[str, SparseData]) -> tuple[AxisConfig, dict]:
    """Fit one isotropic study proxy. Use only original training coordinates and no target ordinates."""
    if set(paths) != set("XYZ") or len({len(p.tau) for p in paths.values()}) != 1:
        raise ValueError("Expected three equally sampled source axes")
    ####
    tau = np.concatenate([p.tau for p in paths.values()])
    y = np.concatenate([p.observed for p in paths.values()])
    path = PathData(tau, y, 0.0, max(p.allowance for p in paths.values()), float(tau.max()))
    mask = np.ones(len(tau), dtype=bool)
    kernels = {"N": 1 / tau, "F": flicker(tau)}
    # At most one slow mode beyond the fixed flicker bank. Only test a
    # growing term when two axes show a rise larger than the reading allowance.
    rising = sum(np.log10(min(p.observed[-2:]) / min(p.observed)) > 2 * p.allowance for p in paths.values())
    trials: list[tuple[float | None, Candidate]] = [(None, candidate(path, mask, {"N": kernels["N"]})), (None, candidate(path, mask, kernels))]
    if rising >= 2:
        for basis in ({"N": kernels["N"]}, kernels):
            trials.append((None, candidate(path, mask, basis | {"R": tau / 3})))
        ####
    ####
    for t in np.geomspace(tau.min(), tau.max() / 2, 33):
        gm = ou_variance(tau, t, 1.0)
        for basis in ({"N": kernels["N"]}, kernels):
            trials.append((float(t), candidate(path, mask, basis | {"G": gm})))
        ####
    ####
    # Apply the sparse-figure complexity penalty once per added term.
    time, selected = trials[0]
    for size in (2, 3):
        best_time, best = min((r for r in trials if len(r[1].code) == size), key=lambda r: r[1].train_l4)
        if best.train_l4 < 0.8 ** (size - len(selected.code)) * selected.train_l4:
            time, selected = best_time, best
        ####
    ####
    base = AxisConfig(white_noise_density=selected.amplitudes_si["N"])
    axis = configure(base, {"unspecified": path}, time, {"unspecified": selected.amplitudes_si})
    return axis, dict(selected.export(), correlation_s=time, trials=[dict(row.export(), correlation_s=t) for t, row in trials])
####


def assess(axis: AxisConfig, paths: dict[str, SparseData]) -> dict:
    """Return per-source-axis errors for an isotropic hypothesis, keeping failed readings."""
    results = {}
    for label, path in paths.items():
        prediction = np.sqrt(sum(components(axis, path.tau).values()))
        if not np.all(prediction == prediction[0]):
            raise ValueError("An unidentified mounting cannot register asymmetric model axes")
        ####
        results[label] = dict(
            score(path, prediction[0]).model_dump(mode="json"), tau_s=path.tau.tolist(), observed_si=path.observed.tolist(),
            predicted_si=prediction[0].tolist(), allowance_decades=path.allowance,
        )
    ####
    return dict(
        axes=results,
        rms_decades=float(np.sqrt(np.mean([r["rms"] ** 2 for r in results.values()]))),
        clear=all(not r["failures"] and not r["sensitive"] for r in results.values()),
    )
####


def challenge(devices: Mapping[str, Sequence[str]]) -> list[dict]:
    """Map family IDs to the exact baseline names to challenge. Never assign a study to a grade."""
    panels = {}
    for study in family_data():
        for fig in study["figures"]:
            sensor = {"Gyroscope": "gyro", "Accelerometer": "accel"}[fig["channel"]]
            group = panels.setdefault((study["family"], sensor), {})
            if study["label"] in group or fig["sha256"] in {f["sha256"] for f, _ in group.values()}:
                raise ValueError("Duplicate study or document cannot be held out")
            ####
            group[study["label"]] = fig, family_paths(study, fig, sensor)
        ####
    ####
    results = []
    for (family, sensor), group in panels.items():
        for train, test in permutations(group, 2):
            source, paths = group[train]
            target, withheld = group[test]
            axis, fit = pooled(paths)
            # Evaluate on the common interval only, excluding out-of-range samples.
            lo, hi = max(p.tau[0] for p in paths.values()), min(p.tau[-1] for p in paths.values())
            overlap = {}
            for label, path in withheld.items():
                keep = (path.tau >= lo) & (path.tau <= hi)
                if keep.sum() < 6:
                    raise ValueError("Insufficient shared averaging times")
                ####
                overlap[label] = SparseData(path.tau[keep], path.observed[keep], 0., path.allowance, hi)
            ####
            grades = {}
            for device in devices[family]:
                model = grade_models(device, sensor)["nominal"]
                grades[device] = assess(model, overlap)
            ####
            results.append(dict(
                family=family, sensor=sensor, training=train, withheld=test,
                source_sha256=source["sha256"], target_sha256=target["sha256"],
                source_url=source["url"], target_url=target["url"],
                config=axis.model_dump(mode="json"), selection=fit, calibration=assess(axis, paths),
                transfer=assess(axis, overlap), grade_baselines=grades, tested_suffix=None,
                physical_run_limit_s=None,
            ))
        ####
    ####
    return results
####


def white_floor(axis: AxisConfig, path: SparseData) -> dict:
    """Return a necessary condition for an unfiltered additive fit, allowing any fixed sensor rotation."""
    from imu_catalog.qualification.comparison import LOG_TOLERANCE
    from imu_catalog.qualification.transitions import density_covariance

    # The smallest eigenvalue bounds the white variance on every unit direction.
    # Even the most favorable rotation cannot subtract independent variance.
    n = float(np.sqrt(max(0., np.linalg.eigvalsh(density_covariance(axis))[0])))
    ratios = n / (np.sqrt(path.tau) * path.observed)
    peak = int(np.argmax(ratios))
    limit = 10 ** (LOG_TOLERANCE + path.allowance)
    return dict(
        min_density_si=n, worst_s=float(path.tau[peak]), min_white_over_reading=float(ratios[peak]),
        allowance_decades=path.allowance, threshold_ratio=limit,
        incompatible_samples=int(np.count_nonzero(ratios > limit)), samples=len(ratios),
    )
####


def family_floors(profiles: dict) -> list[dict]:
    """Apply the rotation-independent bound to each profile with an unassigned family study."""
    rows = []
    for study in family_data():
        for fig in study["figures"]:
            sensor, field = {"Gyroscope": ("gyro", "gyroscope"), "Accelerometer": ("accel", "accelerometer")}[fig["channel"]]
            paths = family_paths(study, fig, sensor)
            for (device, profile), record in sorted(profiles.items()):
                if record.identity.family != study["family"]:
                    continue
                ####
                for label, path in paths.items():
                    rows.append(dict(
                        device=device, profile=profile, study=study["label"], tested_grade="unknown",
                        source_sha256=fig["sha256"], url=fig["url"], condition=study["description"],
                        sensor=sensor, study_axis=label, unit="rad/s/√Hz" if sensor == "gyro" else "m/s²/√Hz",
                        **white_floor(getattr(record.model.config, field), path),
                    ))
                ####
            ####
        ####
    ####
    return rows
####
