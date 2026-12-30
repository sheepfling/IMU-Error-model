"""Build the small offline evidence index with python -m research.allan.validation.qualification."""

import json
from hashlib import sha256

import numpy as np

from research.allan.capture import figure_paths
from research import captures
from imu_catalog import catalog
from research.allan.capture.component_studies import board_study, component_study
from research.allan.capture.replication import compile_repeats, read_studies
from research.allan.models.growth import components
from research.allan.models.fit import UNITS
from research.allan.long_profiles import HERE, prepare


def traces(name, sensor, axes, unit, title, url, profiles, **metadata):
    """Compare at the actual printed abscissas. Never synthesize a missing axis."""
    variance = unit in ("(°/s)²", "(m/s²)²")
    scale = (
        UNITS
        | {"m/s/h": 1 / 3600, "rad/s": 1.0, "deg/s": np.pi / 180, "m/s²": 1.0, "(°/s)²": np.pi / 180, "(m/s²)²": 1.0}
    )[unit]
    result = {}
    for label, points in axes.items():
        times = np.asarray(points["tau_s"])
        printed = np.asarray(points["values"])
        y = scale * (np.sqrt(printed) if variance else printed)
        if len(times) != len(y) or not np.all(np.diff(times) > 0) or not np.all(y > 0) or not np.all(times > 0):
            raise ValueError(f"Bad figure data for {name}/{sensor}/{label}")
        predictions = {}
        for key, profile in profiles.items():
            cfg = getattr(profile.config, "gyroscope" if sensor == "gyro" else "accelerometer")
            predicted = np.sqrt(sum(components(cfg, times).values()))
            if label == "unspecified" and not np.all(predicted == predicted[0]):
                continue
            j = 0 if label == "unspecified" else "XYZ".index(label)
            predictions[key] = predicted[j].tolist()
        result[label] = dict(
            tau_s=times.tolist(),
            observed_si=y.tolist(),
            printed_values=list(points["values"]),
            extra_s=points.get("extra", []),
            predictions=predictions,
        )
        if "lower95" in points:
            result[label]["source_interval_si"] = (
                scale * np.column_stack([points["lower95"], points["upper95"]])
            ).tolist()
    return dict(
        title=title,
        url=url,
        traces=result,
        printed_unit=unit,
        printed_statistic="variance" if variance else "deviation",
        **metadata,
    )


def signature(profile):
    return sha256(profile.config.model_dump_json().encode()).hexdigest()


def profiles_for(name):
    device = catalog[name]
    return {key: device.resolve(key) for key in device.profiles}


def read(value, ticks):
    (x, lo), (y, hi) = ticks
    return lo * (hi / lo) ** ((value - x) / (y - x))


def individual_points(figure, axes):
    """Visible portions of one mean trace do not authorize an all-axis fit."""
    extra = captures.read(HERE / "data/pulse_axes.json").get(figure["sha256"], {})
    ticks = figure["log_ticks"]
    for axis, pixels in extra.items():
        readings = [(read(x, ticks["x_px_seconds"]), read(y, ticks["y_px_value"])) for x, y in pixels]
        previous = axes[axis]
        points = sorted(list(zip(previous["tau_s"], previous["values"], strict=True)) + readings)
        t, v = zip(*points, strict=True)
        axes[axis] = dict(tau_s=t, values=v, extra=[x for x, y in readings])
    return bool(extra)


def printed_edges(figure, axes):
    """Recover the visible ends discarded by the quarter-decade training grid."""
    key = ("sha256", "page", "figure")
    (edge,) = [
        item for item in (r.edges for r in figure_paths.grids()) if all(item[k] == figure[k] for k in key)
    ]
    x0, y0, x1, y1 = edge["frame_pt"]
    a, b, c, d = edge["log10_bounds"]
    dx, dy = (b - a) / (x1 - x0), (d - c) / (y1 - y0)
    if edge["log10_bounds"] != figure["log10_bounds"] or [round(q, 3) for q in edge["frame_pt"]] != figure["frame_pt"]:
        raise ValueError("Digitization frame mismatch")
    for axis, ends in edge["axis_endpoints_pt"].items():
        pts = axes[axis]
        pairs = list(zip(pts["tau_s"], pts["values"], strict=True))
        raw = []
        for j, (x, y) in enumerate(ends):
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                raise ValueError("PDF endpoint outside plot")
            t, v = 10 ** (a + (x - x0) * dx), 10 ** (d - (y - y0) * dy)
            # Suppress coincident readings within 0.01 decades of the grid.
            if (j == 0 and t < pairs[0][0] / 10**0.01) or (j == 1 and t > pairs[-1][0] * 10**0.01):
                raw.append((t, v))
        times, values = zip(*sorted(pairs + raw), strict=True)
        axes[axis] = dict(tau_s=times, values=values, extra=[x for x, y in raw])
    return dict(
        edge_position_decades=dx, edge_height_decades=dy, reading_allowance_decades=dy + dx / 2,
        coordinate_check="The PDF reading check allows a one-point shift along each axis.",
    )


def pulse_allowance(ticks):
    """Propagate the original tick-placement perturbation through both axes.

    The independent additive ADEV terms have absolute log slope at most 1/2.
    See scale-review.md. This is a sensitivity test, never a confidence interval.
    """
    def span(tick):
        (x0, y0), (x1, y1) = ticks[tick]
        return ticks["reading_tolerance_px"] * abs(np.log10(y1 / y0) / (x1 - x0))

    return span("y_px_value") + span("x_px_seconds") / 2


def add_comparisons(index, studies, lidar):
    extra = captures.read(HERE / "data/supplement.json")
    extra["icm_20948"] = component_study()
    # Keep the earlier X-only poster as its own external comparison.
    extra["bmi088"] = board_study()
    for name, channels in extra.items():
        p = catalog[name].resolve()
        index[name] = dict(channels={}, document=None, sample_period_s=p.sample_period_s, baseline_sha256=signature(p))
        for sensor, item in channels.items():
            # Retain all digitized coordinates, compare only observable scales.
            for axis in item["axes"].values():
                use = [j for j, t in enumerate(axis["tau_s"]) if t >= p.sample_period_s]
                for field in ("tau_s", "values", "lower95", "upper95"):
                    if field not in axis:
                        continue
                    axis[field] = [axis[field][j] for j in use]
            axes = item["axes"]
            index[name]["channels"][sensor] = dict(
                first_s=max(a["tau_s"][0] for a in axes.values()),
                last_s=min(a["tau_s"][-1] for a in axes.values()),
                axes=list(axes),
                shared_devices=[name],
                source_sha256=item["sha256"],
                condition=item["condition"],
            )
    repeats = read_studies()
    for name in repeats.keys() - index.keys():
        base = catalog[name].resolve()
        index[name] = dict(
            channels={}, document=None, sample_period_s=base.sample_period_s, baseline_sha256=signature(base)
        )
    for name, study in index.items():
        profiles = profiles_for(name)
        if study["document"]:
            from io import StringIO
            from imu_error_model.profiles import load_profile_document_stream

            profiles["long-fit-v1"] = load_profile_document_stream(
                StringIO(json.dumps(study["document"])), source_path=name
            )
        study["profiles"] = {
            k: dict(config_sha256=signature(p), period_s=p.sample_period_s) for k, p in profiles.items()
        }
        if name in repeats:
            study["repeats"] = compile_repeats(repeats[name], profiles)
        for sensor, chan in study["channels"].items():
            if name in studies:
                f = studies[name]["fits"][sensor]["figure"]
                axes = {axis: dict(tau_s=f["tau_s"], values=v) for axis, v in f["values"].items()}
                edge = {}
                if "edition" in f:
                    title, url = f["edition"], f["image_url"]
                    ticks = f["log_ticks"]
                    edge["reading_allowance_decades"] = pulse_allowance(ticks)
                    size = ticks["reading_tolerance_px"]
                    edge["coordinate_check"] = f"The Pulse image check allows a {size}-pixel shift along each axis."
                    if individual_points(f, axes):
                        chan["condition"] = (
                            "SBG axis means. Some strokes overlap. Read each visible axis separately. Test conditions and record lengths unverified."
                        )
                else:
                    edge = printed_edges(f, axes)
                    title = f"Analog Devices Rev. {f['revision']}, p. {f['page']}, Fig. {f['figure']}"
                    url = str(catalog[name].sources("nominal")[0].url) + f"#page={f['page']}"
                item = traces(name, sensor, axes, f["unit"], title, url, profiles, **edge)
            elif name == "xsens_mti_630":
                channel = "gyroscope" if sensor == "gyro" else "accelerometer"
                axes = {}
                for label in "XYZ":
                    pairs = sorted(
                        (float(p["tau_s"]), float(p["adev"]))
                        for p in lidar["points"]
                        if p["channel"] == channel and p["axis"] == label
                    )
                    t, y = zip(*pairs, strict=True)
                    axes[label] = dict(tau_s=t, values=y)
                item = traces(
                    name,
                    sensor,
                    axes,
                    "deg/s" if sensor == "gyro" else "m/s²",
                    "IILABS calibration sequence",
                    lidar["sources"]["iilabs_" + channel]["url"],
                    profiles,
                )
            else:
                f = extra[name][sensor]
                item = traces(
                    name,
                    sensor,
                    f["axes"],
                    f["unit"],
                    f["title"],
                    f["source"],
                    profiles,
                    provisional=f.get("provisional", False),
                    reading_allowance_decades=f["reading_allowance_decades"],
                )
            chan.update(item)
            chan["first_s"] = max(t["tau_s"][0] for t in item["traces"].values())
            chan["last_s"] = min(t["tau_s"][-1] for t in item["traces"].values())


def include_check_points(figure):
    """Add newly read points after the fit and its original screens are frozen."""
    checks = captures.read(HERE / "data/pulse_checks.json")
    if figure["sha256"] != checks["sha256"] or figure["sensor"] != checks["sensor"]:
        return
    if any(p[0] in {q[0] for q in figure["pixels"]} for p in checks["pixels"]):
        raise ValueError("Check points overlap fitted readings")

    ticks = figure["log_ticks"]
    points = sorted(figure["pixels"] + checks["pixels"])
    figure["tau_s"] = [read(p[0], ticks["x_px_seconds"]) for p in points]
    figure["values"] = {
        axis: [read(p[i], ticks["y_px_value"]) for p in points] for i, axis in enumerate("XYZ", start=1)
    }
    figure["supplemental_s"] = [read(p[0], ticks["x_px_seconds"]) for p in checks["pixels"]]


def build():
    raw = (HERE / "reviewed/fits.json").read_text(encoding="utf-8").encode()
    growth = json.loads((HERE / "reviewed/growth.json").read_bytes())
    if growth["fits_sha256"] != sha256(raw).hexdigest():
        raise ValueError("Stale growth study")
    index = {}
    studies = json.loads(raw)
    for name, study in studies.items():
        doc, scores = prepare(name, study, growth["studies"][name])
        channels = {}
        for sensor, score in scores.items():
            figure = study["fits"][sensor]["figure"]
            include_check_points(figure)
            ratios = {}
            if doc:
                axis = doc.gyroscope if sensor == "gyro" else doc.accelerometer
                predicted = np.sqrt(sum(components(axis, np.array(figure["tau_s"])).values())) / UNITS[figure["unit"]]
                for label, observed in figure["values"].items():
                    j = 0 if label == "unspecified" else "XYZ".index(label)
                    ratios[label] = (predicted[j] / observed).tolist()
            channels[sensor] = dict(
                tau_s=figure["tau_s"],
                fit_over_figure=ratios,
                supplemental_s=figure.get("supplemental_s", []),
                first_s=figure["tau_s"][0],
                last_s=figure["tau_s"][-1],
                axes=list(figure["values"]),
                shared_devices=figure["devices"],
                condition=figure["condition"],
                source_sha256=figure["sha256"],
                failures=score["failures"],
                model=score["code"],
                validation_log_rms=score["validation"],
                tail_log_rms=score["tail"],
                late_log_rms={k: v["log_rms"] for k, v in score["late"]["axes"].items()},
            )
        p = catalog[name].resolve()
        index[name] = dict(
            channels=channels,
            baseline_sha256=sha256(p.config.model_dump_json().encode()).hexdigest(),
            sample_period_s=p.sample_period_s,
            document=doc.model_dump(mode="json") if doc else None,
        )
    # Independent digitizations have distinct sampling grids on each axis.
    # Record only the common figure interval. No fit has been qualified.
    from examples.catalog_explorer import lidar_evidence
    from research.allan.ledger import archive_captures
    from research.intake import read_register

    # Read current capture records here. The installed ledger pins the *previous*
    # figure index and cannot be a prerequisite for regenerating that index.
    evidence = lidar_evidence(read_register("lidar.register", archives=tuple(archive_captures())))
    p = catalog["xsens_mti_630"].resolve()
    channels = {}
    for sensor, channel in (("gyro", "gyroscope"), ("accel", "accelerometer")):
        data = evidence["study"][channel]
        source = evidence["sources"][data["source"]]
        channels[sensor] = dict(
            first_s=data["first_s"],
            last_s=data["last_s"],
            axes=list(data["axes"]),
            shared_devices=["xsens_mti_630"],
            source_sha256=source["sha256"],
            condition="IILABS three-hour stationary study, common XYZ digitized span only",
        )
    index["xsens_mti_630"] = dict(
        channels=channels,
        document=None,
        sample_period_s=p.sample_period_s,
        baseline_sha256=sha256(p.config.model_dump_json().encode()).hexdigest(),
    )
    add_comparisons(index, studies, evidence)
    return index


if __name__ == "__main__":
    from research.records import diagnostic_bytes, proposal

    proposal("figures.json").write_bytes(diagnostic_bytes(build()))
