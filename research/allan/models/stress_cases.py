"""Separate extrapolation tests. No baseline or qualification status is edited.

The earlier screens answered whether a figure can be reproduced or
predicted under specific restrictions. This exercise asks how much an
explicit assumption about slow dynamics changes an integrated error.
"""

from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.records import diagnostic_bytes

from examples.qualification.horizon import RUNS, WINDOWS
from imu_error_model import AxisConfig, catalog
from imu_error_model.config import ProfileDocument
from imu_error_model.qualification import StressCase, figure_comparison, load_ledger, profile_scope, repeated_studies

from research.allan.capture import bmi085, simulation_sources, tabulated
from research.allan.models import hg1700
from research.allan.capture.figure_paths import verify_paths
from research.allan.models.growth import components
from research.allan.models.run_scenarios import CHANNELS, TARGET, TIMES, flicker_settings, projection, remove_reversion
from research.allan.models.trend_stress import ADIS, DIRECT, stress_channels

DATA = TARGET.with_name("stress_cases.json")
AUDIT = (Path(__file__).parents[1] / "results/stress_checks.json")
CLASS = {
    "iam_20680ht": "iam_20680ht", "icm_40609_d": "icm_40609_d",
    "ouster_os0_rev_7_1": "iam_20680ht", "ouster_os1_rev_7_1": "iam_20680ht",
}
COMPONENTS = {"intel_realsense_l515": "bmi085", "bmi085": "bmi085", "livox_horizon": "bmi088"}
STATIONARY = {"ICM-42688-P": (300., 300.), "sbg_pulse_40": (300., 250.)}


def sensitivity_profiles():
    """Enumerate deliberately selected canonical keys. No implicit family inheritance."""
    for d in (*DIRECT, *CLASS, *COMPONENTS, *STATIONARY, *hg1700.GRADES, "hg9900"):
        yield d, "nominal"
    for rate in (100, 400):
        yield "intel_realsense_l515", f"rate_{rate}_hz"


def trace_checks(records: dict) -> list[dict]:
    checks = []
    for sensor, panel in records.items():
        for axis, r in panel.items():
            peak = r["selected_in_span"]["maximum"]
            if "all_path_centers" in r:
                peak = max(peak, r["all_path_centers"]["peak"])
            model = r["model"]
            checks.append(dict(
                sensor=sensor, axis=axis, source_sha256=r["sha256"], url=r["url"], model=model,
                white_si=r["white_si"], white_samples_s=r["white_from_s"], slow_samples_s=r["train_s"],
                first_s=r["start_s"], last_s=r["stop_s"], peak_decades=peak,
                tail_rms_decades=r["models"][model]["prefix"]["last_quarter"]["rms"],
            ))
    return checks


def direct_note(device: str, records: dict) -> tuple[str, str]:
    """Do not describe a conditional reconstruction as a forecast."""
    if device in ADIS:
        note = ("25 °C. The acceleration panel is shared by three variants. Uses later readings including "
                "the end of the figure, unlike the earlier 2 h check. Peak errors are sensitive to digitization. ")
    elif device == "sbg_pulse_40_v2":
        note = ("V2 only. Gyro X white input uses four visible points below 0.06 s. Strokes overlap. "
                "The gap in X, filtering and record length remain unresolved. ")
    elif device == "bmi088":
        note = ("Applies the 100 Hz board study to 200 Hz. Gyro Y and acceleration Z differ from the other "
                "axes. Excludes averaging times beyond one tenth of the recording. No filter transfer verified. ")
    elif device == "iphone_4":
        note = ("Uses the dyadic ticks of one phone from Kos et al. rather than the time grid in the text. "
                "Niu et al. show different levels and a different late trend. The 100 Hz rate is assumed. ")
    elif device == "xsens_mti_630":
        note = ("The three-hour experiment does not establish matching output rate or filtering. "
                "Gyro and acceleration X exceed the error screen. Acceleration X retains white noise only. ")
    else:
        raise ValueError("Review an unfamiliar figure")
    sources = list(dict.fromkeys(p["X"]["title"] for p in records.values()))
    return " · ".join(sources), note + (
        "Retrospective fit. Independent axes and the 1–10,000 s flicker band are assumed. "
        "A walk can mimic a rise without establishing that growth continues."
    )


def board_ratios(records: dict) -> dict:
    """Transfer a per-sensor median shape. Keep inactive terms as zero in the median."""
    result = {}
    for sensor, axes in records.items():
        rows = [axes[a] for a in "XYZ"]
        if any(r["model"] not in ("W", "F", "R", "FR") for r in rows):
            raise ValueError("Do not transplant a correlation time")
        n = np.array([r["white_si"] for r in rows])
        amps = [r["models"][r["model"]]["amplitudes"] for r in rows]
        f = np.array([a.get("F", 0.) for a in amps]) / n
        k = np.array([a.get("R", 0.) for a in amps]) / n
        result[sensor] = dict(white_si=n.tolist(), F_over_N=f.tolist(), R_over_N=k.tolist(),
                              median_f=float(np.median(f)), median_r=float(np.median(k)))
    return result


def shape_transfer(d, profile, scope, cfg, data):
    """Scale a relative shape to each target white input. No axes are identified across products."""
    component = CLASS.get(d) or COMPONENTS[d]
    donor = "icm_20948" if d in CLASS else component
    if scope.source_inputs is None or scope.source_inputs.source_device != component:
        raise ValueError(f"Recheck {d} component identification")
    for name in (d, donor, component):
        tags = set(catalog[name].resolve().metadata.tags)
        if not {"gyro_technology_mems_vibratory", "accel_technology_mems"}.issubset(tags):
            raise ValueError(f"Recheck technology of {name}")
        if name in (donor, component) and "imu_component" not in tags:
            raise ValueError("Transfer requires reviewed component models")
    if profile.sample_period_s not in (.0025, .005, .01):
        raise ValueError("Recheck the configured output rate")
    axes, transfer = {}, {}
    for name, sensor in CHANNELS:
        n = np.asarray(getattr(scope, sensor).density_si)
        if np.any(n <= 0) or tuple(n) != getattr(profile_scope(component), sensor).density_si:
            raise ValueError("Only reviewed chip white coefficients can be used")
        if donor == "bmi085":
            f = data["wavelet"][sensor]["models"]["F"]["relative_amplitudes"]["F"]
            k = 0.
        else:
            shape = data["board_ratios"][donor][sensor]
            if d in CLASS:
                relative = np.array(shape["white_si"])[:, None] / n[None, :]
                if (relative.min() < .5 or relative.max() > 2. or min(shape["R_over_N"]) <= 0
                        or profile.sample_period_s not in (.005, .01)):
                    raise ValueError("Unreviewed class scale, rate or walk direction")
            f, k = shape["median_f"], shape["median_r"]
        axis = getattr(cfg, name)
        update = flicker_settings(tuple(n*f)) | {"bias_random_walk_density": tuple(n*k)}
        axes[name] = AxisConfig.model_validate(axis.model_dump() | update)
        transfer[sensor] = dict(white_si=n.tolist(), F_over_N=f, R_over_N=k,
                                flicker_si=(n*f).tolist(), bias_walk_si=(n*k).tolist())
        if d in CLASS:
            # Keep a quantitative counterexample to treating the scaled choice as a bound.
            contrast = data["board_ratios"]["bmi088"][sensor]
            transfer[sensor].update(
                alternate_board="bmi088", alternate_R_over_N=contrast["median_r"],
                walk_ratio=float(k/contrast["median_r"]),
                comparison="Contrast only. The two board studies differ by more than the white scale suggests.",
            )
    if d in CLASS:
        source = "ICM-20948 board · 66 h at 100 Hz · class assumption"
        warning = ("Uses the relative rise of a different vibratory MEMS chip. Its effective white levels "
                   "are within a factor of two of these inputs. Similar noise does not establish similar drift. "
                   f"Relative walk is {transfer['gyro']['walk_ratio']:.1f}× the BMI088 example for gyro and "
                   f"{transfer['accel']['walk_ratio']:.1f}× for acceleration. No component or assembly fit.")
    elif donor == "bmi085":
        source = "Bakalli et al. · 2023 · Figure 1 · eight 12 h BMI085 recordings"
        warning = ("Relative X-axis wavelet shape applied to all axes. The published amplitude scales disagree. "
                   "Scaling to the selected noise produces a gyro target above Bosch’s preliminary instability "
                   "figure, with different conventions possible. The slowest scales disagree. "
                   "The 100 Hz acceleration study also differs.")
    else:
        source = "Huang et al. · Figure 9 · BMI088 board at 100 Hz"
        warning = ("Uses the median relative shape across chip axes. Individual late trends disagree. "
                   "The study and configured rates differ. No Livox assembly coefficients were used.")
    if d != component:
        warning += " Installation, mounting axes and output filtering remain unverified."
    warning += " The 1–10,000 s flicker band and continuation beyond the study are assumptions."
    return donor, axes, transfer, source, warning


def independent_comparisons(device, axes):
    """Score every available comparison point in the other publication, with no rescaling."""
    phone = device == "iphone_4"
    comparisons = {}
    for name, sensor in CHANNELS:
        if not phone and sensor == "gyro":
            continue
        traces = {}
        for j, a in enumerate("XYZ"):
            if phone:
                panel = figure_comparison(device, sensor=sensor)
                trace = panel.axes[a]
            else:
                (panel,) = [p for p in repeated_studies(device) if p.sensor == sensor and a in p.traces]
                trace = panel.traces[a]
            t = np.asarray(trace.tau_s)
            y = np.asarray(trace.observed_si)
            pred = np.sqrt(sum(components(axes[name], t).values()))[j]
            ratios = pred / y
            keep = (t >= .1) & (t <= (512 if phone else 1080))
            if keep.sum() < 5:
                raise ValueError("Review independent panel")
            traces[a] = dict(
                title=panel.title, url=panel.url, sha256=panel.source_sha256, tau_s=t.tolist(),
                observed_si=y.tolist(), prediction_si=pred.tolist(), status="comparison only",
                matched_span_s=t[keep][[0, -1]].tolist(), rms_decades=float(np.sqrt(np.mean(np.log10(ratios[keep])**2))),
                last_ratio=float(ratios[keep][-1]), first_ratio=float(ratios[keep][0]),
            )
        comparisons[sensor] = traces
    return comparisons


def projections(axes, base, dt):
    """Compare finite ensembles with native analytical expectations. Keep the two metrics independent."""
    examples = []
    checks = {}
    for t in TIMES:
        count = round(t/dt)
        elapsed = count*dt
        row = {"seconds": elapsed}
        for name, sensor in CHANNELS:
            key = "gyro_rad" if sensor == "gyro" else "accel_m_s"
            p = projection(axes[name], dt, count)
            ref = projection(getattr(base, name), dt, count)
            row[key] = ref["sigma"][1]
            row["scenario_"+key] = p["sigma"][1]
            expected = np.sqrt(sum(components(axes[name], np.array([elapsed])).values()))[:, 0]
            np.testing.assert_allclose(expected, p["continuous_deviation"], rtol=1.e-11, atol=0.)
            checks.setdefault(sensor, []).append(dict(
                seconds=elapsed, samples=count, record_s=p["record_s"], continuous_si=expected.tolist(),
                allan_si=p["sigma"][0], simulated_allan_si=p["rms"][0], integral_si=p["sigma"][1],
                simulated_integral_si=p["rms"][1], allan_quantiles_si=p["allan_quantiles"],
                variance={k: values[:2] for k, values in p["variance"].items()},
            ))
        examples.append(row)
    return examples, checks


def sources(profile, donor, studies, ledger, references=()):
    """Distinguish the target specification from the publication providing the shape."""
    links = {str(s.url): s.model_dump(mode="json") for s in profile.metadata.sources}
    material = list(references)
    if donor == "bmi085":
        material = [(d, item[0]) for d, item in bmi085.SOURCES.items()]
    elif studies:
        material = [(p["X"]["sha256"], p["X"]["url"]) for p in studies.values()]
    for digest, url in material:
        entry = ledger.source(url, digest)
        links[url] = dict(url=url, role="reference", date="2026-12-26",
                          archive_urls=[c.url for c in entry.captures])
    return list(links.values())


def build() -> tuple[dict, dict]:
    """Rebuild from pinned evidence. Do not substitute a different offering for a missing device."""
    ledger = load_ledger()
    paths = verify_paths()
    data = dict(
        methods=dict(
            role="Sensitivity only. No forecast clearance or elapsed hardware duration.",
            slow_terms="F finite flicker 1–10000 s, 16 GM components. G stationary bias. R independent walk. W white alone.",
            units="SI, radians. White and walk drives per √Hz and per √s respectively. Deviations in channel units.",
            variance_rows=["Allan variance", "variance of first integral"], quantiles=[.1, .5, .9],
            simulation="Independent native-grid trials per duration, before quantization and clipping.",
            runs=RUNS, windows=WINDOWS, seed=37419,
        ),
        wavelet={s: bmi085.screening(s) for _, s in CHANNELS},
        direct={}, board_ratios={}, transfers={}, other_studies={}, simulation={},
    )
    _, peer = stress_channels("icm_20948", catalog["icm_20948"].resolve().config, paths)
    data["peer"] = peer
    data["board_ratios"]["icm_20948"] = board_ratios(peer)
    cases = {}
    for d, key in sensitivity_profiles():
        ident = f"{d}/{key}"
        row = ledger.review(d, key)
        p = catalog[d].resolve(key)
        scope = profile_scope(d, key)
        base = p.config
        if (sha256(base.model_dump_json().encode()).hexdigest() != row.config_sha256
                or row.decision == "reference" or p.sample_period_s <= 0):
            raise ValueError(f"Changed input {ident}")
        studies = {}
        traces = []
        donor = None
        references = ()
        if d in hg1700.GRADES:
            kind, label = "family_stress", "HG1700 acceleration walk"
            source = "Hou, Table 5.4 · median across axes, tested grade unknown"
            references = tuple(tabulated.SOURCES[k][1:3] for k in ("Hou", "Yi"))
            axes = hg1700.candidate(d, p)
            warning = ("Preserves the grade's white inputs and holds the initial bias constant. Only acceleration "
                       "gets a walk, with the same drive on XYZ. The two-hour family study used 100 Hz. "
                       "The result is low against Yi's separate study, which drops walk in its final model. "
                       "No gyro walk or long-term accuracy is established.")
        elif d == "hg9900":
            kind, label = "correlation_stress", "HG9900 · 100 s correlation"
            source = "Brody et al., ARL-TR-9798, pp. 11–12 · simulation choice"
            paper = simulation_sources.DOCUMENTS[simulation_sources.BRODY]
            references = ((paper["sha256"], paper["url"]),)
            axes = simulation_sources.hg9900_timing(d, p)
            warning = ("Only the bias correlation times change, from 3,600 s to 100 s. The report tested a "
                       "simulation assumption and gives no measured time constant. The catalog retains its own "
                       "white noise, startup variance and bias amplitudes. This case can reduce long-run errors.")
        elif d in STATIONARY:
            kind, label = "drift_stress", "Drift without recovery"
            source = "Selected profile · assumed correlation times"
            warning = ("A stress test of the existing time constants. Keep starting offset variance and "
                       "per-sample innovations, then remove reversion. Unbounded growth is hypothetical. "
                       "No newer version or related chip supplies these values.")
            axes = {
                name: AxisConfig.model_validate(remove_reversion(getattr(base, name), p.sample_period_s, time))
                for (name, _), time in zip(CHANNELS, STATIONARY[d], strict=True)
            }
        else:
            if any(getattr(scope, s).terms != ("white",) for _, s in CHANNELS):
                raise ValueError(f"Cannot stack slow terms for {ident}")
            if d in DIRECT:
                kind, label = "figure_stress", "Figure trend stress test"
                axes, studies = stress_channels(d, base, paths)
                data["direct"][d] = studies
                traces = trace_checks(studies)
                source, warning = direct_note(d, studies)
                if d == "bmi088":
                    data["board_ratios"][d] = board_ratios(studies)
            else:
                kind, label = (("class_stress", "MEMS class stress test") if d in CLASS
                               else ("shape_stress", "Component shape stress test"))
                donor, axes, transfers, source, warning = shape_transfer(d, p, scope, base, data)
                studies = peer if d in CLASS else data["direct"].get(donor, {})
                data["transfers"][ident] = dict(donor=donor, channels=transfers)
        if d in {"iphone_4", "bmi085"}:
            data["other_studies"][d] = independent_comparisons(d, axes)
        metadata = p.metadata.model_dump(mode="json")
        metadata.update(active=False, grade="Extrapolation stress test only",
                        revision=f"{ident} · {label} · v1", sources=sources(p, donor, studies, ledger, references),
                        tags=["unqualified_run", "stress_only", kind, *(t for t in p.metadata.tags if "_technology_" in t)])
        doc = ProfileDocument.model_validate(dict(
            model_name=f"{ident} · {label} · unqualified", metadata=metadata,
            sample_period_s=p.sample_period_s, **axes,
        ))
        changed = any(getattr(doc, name).white_noise_density != getattr(base, name).white_noise_density
                      or getattr(doc, name).noise_covariance != getattr(base, name).noise_covariance
                      for name, _ in CHANNELS)
        examples, simulation = projections(axes, base, p.sample_period_s)
        data["simulation"][ident] = dict(period_s=p.sample_period_s, **simulation)
        case = StressCase.model_validate(dict(
            device=d, profile=key, base_sha256=row.config_sha256, donor_device=donor, traces=traces,
            kind=kind, label=label, source=source, warning=warning, document=doc, examples=examples,
            changes_white_input=changed,
        ))
        cases[ident] = case.model_dump(mode="json")
    return cases, data


if __name__ == "__main__":
    cases, audit = build()
    DATA.write_text(json.dumps(cases, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    AUDIT.write_bytes(diagnostic_bytes(audit))
    print(f"{len(cases)} separate stress cases. No change to nominal profiles or qualification.")
