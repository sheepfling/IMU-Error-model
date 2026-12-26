"""Test published, unidentified HG1700 coefficients without treating them as grade data.

Hou reports a rising acceleration term. Yi's Allan analysis estimates a
larger one, but the final model omits it. Test all three hypotheses on the
original drawings. Keep grade-specific coefficients in the ordinary profiles.
"""
from __future__ import annotations

import json
from pathlib import Path
from research import captures

import numpy as np

from research.records import diagnostic_bytes

from examples.catalog.family_studies import DATA, decoded
from imu_error_model import AxisConfig, catalog
from research.allan.capture import tabulated
from research.allan.models.growth import components
from research.allan.models.run_scenarios import CHANNELS, check_technology, flicker_settings, freeze, remove_reversion

GRADES = ("hg1700ag58", "hg1700ag59", "hg1700ag60", "hg1700ag61", "hg1700ag71")
REPORT = (Path(__file__).parents[1] / "results/hg1700_checks.json")
SCALES = {"°/h": np.deg2rad(1.)/3600, "m/s/h": 1/3600, "m/s²": 1., "rad/s": 1.}
FACTOR = np.sqrt(2*np.log(2)/np.pi)


def inputs() -> dict:
    """Return per-axis SI values by study, keeping absent terms out of the reconstruction."""
    hou = tabulated.load()["Hou-5.4"]["cells"]
    def original(field, which="value"):
        return np.array([hou[axis][field][which] for axis in "XYZ"])
    def yi(key, sensor, term):
        cells = tabulated.load()[key]["cells"]
        return np.array([cells[f"{sensor}_{a}"][term]["value"] for a in "XYZ"])
    final = tabulated.load()["Yi-B.15"]["cells"]
    return {
        "Hou": {
            "gyro": dict(Q=np.deg2rad(original("gyro_Q")/3600), N=np.deg2rad(original("gyro_N"))/60),
            "accel": dict(Q=original("accel_Q")/3600, K=original("accel_K")/216000),
        },
        "Yi_Allan": {
            "gyro": dict(N=yi("Yi-B.7", "gyro", "N")),
            "accel": {k: yi("Yi-B.7", "accel", k) for k in "QNBK"},
        },
        "Yi_PSD": {
            "gyro": {k: yi("Yi-B.12", "gyro", k) for k in "QN"},
            "accel": {k: yi("Yi-B.12", "accel", k) for k in "QNB"},
        },
        "Yi_adopted": {
            name: {k: np.full(3, row[k]["value"]) for k in tabulated.FIELDS if row[k]}
            for name,row in final.items()
        },
    }


def candidate(device: str, p) -> dict[str, AxisConfig]:
    """One inactive comparison using the median Hou accelerometer drive and frozen initial offsets."""
    if device not in GRADES or catalog[device].identity.family != "hg1700":
        raise ValueError("Unknown HG1700 grade")
    expected = catalog[device].resolve()
    if (p.model_name, p.sample_period_s, p.config) != (expected.model_name, expected.sample_period_s, expected.config):
        raise ValueError("HG1700 grade and nominal input disagree")
    check_technology("hg1700", p.metadata.tags)
    k = float(np.median(inputs()["Hou"]["accel"]["K"]))
    axes = {}
    for name, sensor in CHANNELS:
        base = getattr(p.config, name)
        if np.any(base.bias_random_walk_density) or np.any(base.flicker_bias_std):
            raise ValueError("No stacking of drift assumptions")
        # Match the existing constant-bias test. Do not allocate the same
        # variance to both the startup draw and stationary fluctuations.
        change = freeze(base)
        if sensor == "accel":
            change["bias_random_walk_density"] = k
        axes[name] = AxisConfig.model_validate(base.model_dump() | change)
    return axes


def source_prediction(t, terms, j):
    """Yi equation 4.5 applied to the named terms. The Q term is a boundary error."""
    functions = {"Q":3/t**2, "N":1/t, "B":FACTOR**2, "K":t/3}
    return np.sqrt(sum(level[j]**2*functions[k] for k,level in terms.items()))


def score(t, observed, predicted, max_tau):
    """Score at actual timestamps. Boundaries describe the comparison, never a physical validity limit."""
    def error(subset):
        if not np.any(subset):
            return None
        residuals = np.log10(predicted[subset]/observed[subset])
        return dict(
            samples=int(np.sum(subset)), first_s=float(t[subset][0]), last_s=float(t[subset][-1]),
            rms_decades=float(np.sqrt(np.mean(residuals**2))), peak_decades=float(max(abs(residuals))),
            median_ratio=float(np.median(predicted[subset]/observed[subset])),
        )
    return dict(
        predicted_si=predicted.tolist(), short=error(t<5), middle=error((t>=5)&(t<=max_tau)),
        sparse=error(t>max_tau), full=error(np.ones(len(t), dtype=bool)),
    )


def build() -> dict:
    """Keep source predictions, counterexamples and the grade-specific sensitivity separate."""
    data = inputs()
    hk = data["Hou"]["accel"]["K"]
    yi = data["Yi_Allan"]["accel"]["K"]
    b = data["Yi_adopted"]["accel"]["B"][0]
    panels = []
    for r in captures.read(DATA):
        study, sensor, axis = r["study"], r["sensor"], r["axis"]
        if r["sha256"] != tabulated.SOURCES[study][1]:
            raise ValueError("Inconsistent study editions")
        values = np.array(list(decoded(r)))
        t, y = values[:,0], values[:,1]*SCALES[r["unit"]]
        j = "XYZ".index(axis)
        cutoff = {"Hou":720., "Yi":2880.}[study]
        paper = {key:score(t,y,source_prediction(t, pair[sensor], j), cutoff) for key, pair in data.items()}
        grades, unique = {}, {}
        for d in GRADES:
            p = catalog[d].resolve()
            name = dict(gyro="gyroscope", accel="accelerometer")[sensor]
            base = getattr(p.config, name)
            fixed = base.model_dump() | freeze(base)
            options = {
                "nominal":base, "persistent":AxisConfig.model_validate(fixed),
                "without_reversion":AxisConfig.model_validate(remove_reversion(
                    base, p.sample_period_s, 250. if sensor=="accel" else 300.)),
                "family_stress":candidate(d, p)[name],
            }
            if sensor == "accel":
                for label, k in (("hou_axis",hk[j]), ("hou_min",min(hk)), ("hou_max",max(hk)),
                                ("yi_axis",yi[j]), ("yi_median",np.median(yi))):
                    options[label] = AxisConfig.model_validate(fixed | dict(bias_random_walk_density=float(k)))
                options["yi_finite"] = AxisConfig.model_validate(fixed | flicker_settings(float(FACTOR*b)))
            grades[d] = {}
            for key, configuration in options.items():
                curve = np.sqrt(sum(components(configuration, t).values()))[j]
                # Store an identical prediction just once, preserving every grade and test label.
                entry = tuple(curve)
                if entry not in unique:
                    unique[entry] = (f"curve{len(unique)+1}", score(t, y, curve, cutoff))
                grades[d][key] = unique[entry][0]
        panels.append(dict(
            study=study, grade=None, sha256=r["sha256"], sensor=sensor, axis=axis, figure=r["figure"],
            page=r["page"], tau_s=t.tolist(), observed_si=y.tolist(), screening_cut_s=cutoff,
            source_reconstructions=paper, grade_sensitivity=grades, curves=dict(unique.values()),
        ))
    return dict(
        scope="Two studies with no tested suffix. No individual or full-day qualification. "
              "The other study is a cross-check under different conditions.",
        units="SI deviation. Q in rad or m/s. N in rate units per root Hz. B in rate units. K in rate units per root second.",
        tables="coefficients.json, Hou 5.4 and Yi B.7, B.12 and B.15. Yi equation 4.5.",
        source_reconstructions="Only reported terms, using a constant Allan contribution for B. "
                               "Apply the same basis to the PSD estimates only as a diagnostic.",
        grade_sensitivity="Keys reference the panel's curves. Retain grade N. For family_stress hold the initial drift constant, then add only "
                          "the Hou median acceleration K equally to all axes. Do not assign axes across instruments. "
                          "Counterexamples include alternate K, drift without reversion and Yi B in a 1–10000 s finite bank.",
        windows="Early readings below 5 s may contain quantization. Compare 5 s through one tenth of the "
                "approximate record to reduce short-window and sparse-tail leverage. Retain both excluded sets.",
        inputs_si={key:{sensor:{k:v.tolist() for k,v in terms.items()} for sensor, terms in pair.items()}
                   for key,pair in data.items()}, selected_accel_k=float(np.median(hk)), panels=panels,
    )


if __name__ == "__main__":
    REPORT.write_bytes(diagnostic_bytes(build()))
    print(REPORT)
