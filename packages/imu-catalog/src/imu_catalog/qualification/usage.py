"""Scope of each catalog offering, separate from numerical regression results."""

from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
import json
from math import degrees, radians, sqrt

import numpy as np

from ..catalogs import Catalog, Device, ProfileOffering, catalog
from imu_error_model.config import AxisConfig


__all__ = [
    "ChannelScope",
    "WalkCrossing",
    "OperatingCondition",
    "InputCell",
    "SourceInputs",
    "StabilityReference",
    "ProfileScope",
    "operating_conditions",
    "profile_scope",
]


@dataclass(frozen=True)
class OperatingCondition:
    """A source qualification. Time in seconds is specific to the stated kind.

    A bias window has an exclusive upper bound. None means that no unique
    duration is asserted. PDF boxes use points from the top left of page 1..N.
    A missing digest and empty boxes identify indexed text without a byte copy.
    """

    title: str
    url: str
    source_sha256: str | None
    page: int
    location_pt: tuple[tuple[float, float, float, float], ...]
    text: str
    sensor: str
    kind: str
    seconds: float | None
    full_performance_dps: tuple[float, float, float] | None
####


@lru_cache(maxsize=1)
def _conditions() -> dict[str, tuple[OperatingCondition, ...]]:
    sources = json.loads(files("imu_catalog.qualification").joinpath("conditions.json").read_bytes())
    result: dict[str, list[OperatingCondition]] = {}
    for doc in sources:
        for note in doc["notes"]:
            item = OperatingCondition(
                title=doc["title"],
                url=doc["url"],
                source_sha256=doc["sha256"],
                page=note["page"],
                location_pt=tuple(tuple(box) for box in note["location_pt"]),
                text=note["text"],
                sensor=note["sensor"],
                kind=note["kind"],
                seconds=note["seconds"],
                full_performance_dps=tuple(note["full_performance_dps"]) if "full_performance_dps" in note else None,
            )
            for name in doc["devices"]:
                result.setdefault(name, []).append(item)
            ####
        ####
    ####
    return {key: tuple(notes) for key, notes in result.items()}
####


def operating_conditions(device: str, *, index: Catalog = catalog) -> tuple[OperatingCondition, ...]:
    """Return only directly applicable operating notes. No donor or family inheritance."""
    selected = index[device]
    if selected.name not in catalog or selected != catalog[selected.name]:
        return ()
    ####
    return _conditions().get(selected.name, ())
####


@dataclass(frozen=True)
class StabilityReference:
    """Reported stability, kept separate from the simulated stochastic processes.

    The sensitivity calculation asks what duration would make a hypothetical
    constant residual of the same numerical size equal the integrated white
    standard deviation. It identifies neither the shape nor the onset of drift.
    """

    source: str
    unit: str
    xyz: tuple[float, ...]
    white_equal_s: tuple[float, ...]
    is_allan_minimum: bool = False
####


def _stability(device: Device, key: str, gyro: bool, density: tuple[float, ...]) -> StabilityReference | None:
    name = device.name
    if name not in catalog or device != catalog[name]:
        return None
    ####
    spec = device.estimates.get(key, device.estimates["nominal"]).published or device.published
    values: tuple[float, ...]
    allan_minimum = False
    if spec:
        values = spec.gyro_stability_deg_h if gyro else spec.accel_stability_ug
        source = (spec.source.revision if spec.source else None) or "Selected specification"
        if gyro and name in ("ADIS16575-2", "ADIS16576-2", "ADIS16576-3", "ADIS16577-2", "ADIS16577-3"):
            source = "ADIS16575/76/77 Rev. 0, Tables 2–3, note 4 · minimum Allan deviation"
            allan_minimum = True
        ####
        if spec.original:
            method = spec.original.method
            if method == "Not specified in table.":
                method = "The table does not identify the stability estimator."
            ####
            if device.identity.family == "hg4930" and spec.original.walk_statistic == "grade_table":
                method = "RMS bias stability."  # Monthly footnote belongs to the gyro conditions.
            ####
            source = f"{source} · {spec.original.bias_statistic} · {method}"
        ####
    elif name == "xsens_mti_630":
        source = "Xsens MTi-630 leaflet, February 2025, p. 1"
        values = (8.0,) * 3 if gyro else (10.0, 10.0, 15.0)
    elif device.identity.family == "hg5700":
        source = "Honeywell N61-2474-000-001, p. 1"
        grade = {"hg5700aa01": (0.04, 50.0), "hg5700ba01": (0.02, 50.0), "hg5700ca01": (0.01, 35.0)}
        values = (grade[name][0 if gyro else 1],) * 3
    elif name == "iphone_xr":
        source = "Capuano et al. (2023), Tables 4–5 · reported B for one phone"
        values = (
            tuple(degrees(b) * 3600 for b in (0.000030634, 0.000077489, 0.000162134))
            if gyro
            else tuple(b * 1e6 / 9.80665 for b in (0.000910670, 0.000571580, 0.001166650))
        )
    elif name == "iphone_4" and not gyro:
        source = "Niu et al. (2015), Table 3 · reported instability, convention unresolved"
        values = tuple(b * 10 / 9.80665 for b in (25.0, 30.0, 35.0))  # 1 mGal = 10⁻⁵ m/s²
    else:
        return None
    ####
    si_per_unit = radians(1.0) / 3600 if gyro else 9.80665e-6
    times = tuple((n / (b * si_per_unit)) ** 2 for n, b in zip(density, values, strict=True))
    return StabilityReference(source, "°/h" if gyro else "µg", values, times, allan_minimum)
####


@dataclass(frozen=True)
class WalkCrossing:
    """First native window with bias-walk variance at least as large as white variance.

    For an uncorrected first integral, time means elapsed seconds since
    initialization. For Allan variance it means seconds per average.
    Missing times denote a crossing beyond a day. Neither is a measured limit.
    """

    axis: str
    drive_si: float
    allan_s: float | None
    integral_s: float | None
####


def _walk_time(density: float, drive: float, period: float, *, integral: bool) -> float | None:
    """Search monotone discrete variance ratios for the first crossing within one day."""
    # With post-update samples the walk/white variance ratio is
    # (q dt/N)^2 times (2 n²+1)/6 for Allan or (n+1)(2n+1)/6 for integration.
    # Compare in amplitude units to avoid squaring tiny coefficients.
    def dominates(n: int) -> bool:
        weight = (n + 1) * (2*n + 1) if integral else 2*n*n + 1
        return drive * (period * sqrt(weight / 6)) >= density
    ####

    lo, hi = 1, int(86400 / period)
    if not hi or not dominates(hi):
        return None
    ####
    while lo < hi:
        mid = (lo + hi) // 2
        if dominates(mid):
            hi = mid
        else:
            lo = mid + 1
        ####
    ####
    return lo * period
####


@dataclass(frozen=True)
class ChannelScope:
    """Additive processes at the reference temperature and configured output limits."""

    terms: tuple[str, ...]
    density_si: tuple[float, ...]
    correlation_s: float | None
    flicker_band_s: tuple[float, float] | None
    range_si: float | None
    clipping: bool
    quantization_si: float | tuple[float, float, float] | None
    stability: StabilityReference | None = None
    walk_crossings: tuple[WalkCrossing, ...] = ()

    def white_input_si(self, axis: str) -> float | None:
        """Return the selected white coefficient, requiring equal axes for an unnamed trace."""
        if axis == "unspecified":
            return self.density_si[0] if len(set(self.density_si)) == 1 else None
        ####
        if axis not in ("X", "Y", "Z"):
            raise ValueError("Unknown sensor axis")
        ####
        return self.density_si["XYZ".index(axis)] if len(self.density_si) == 3 else None
    ####


    def white_below_minimum_s(self) -> tuple[float, ...] | None:
        """When an isolated N/√τ curve crosses an explicitly defined typical Allan minimum.

        This comparison gives no qualification below the crossing or bound above
        it. The same algebra as the residual sensitivity has a different meaning
        here. It applies only to a table that defines the observable as σₐ,min.
        """
        if self.terms == ("white",) and self.stability and self.stability.is_allan_minimum:
            return self.stability.white_equal_s
        ####
        return None
    ####

    def caution(self, seconds: float) -> str:
        """Identify the mechanism to check at this interval between corrections."""
        if not self.terms:
            return "no stochastic error is configured."
        ####
        if self.correlation_s is not None:
            priority = "Check startup calibration"
            if seconds >= self.correlation_s:
                priority = "Test slower drift before relying on averaging gains"
            ####
            return f"drift correlation of {self.correlation_s:g} s is assumed. {priority}."
        ####
        if "walk" in self.terms:
            return "bias walk grows without a restoring term. The source does not establish how long that behavior persists."
        ####
        if self.terms == ("white",):
            return "white noise alone omits startup bias and drift even during short runs."
        ####
        return "check omitted bias processes and the source conditions."
    ####
####


@dataclass(frozen=True)
class InputCell:
    """One source reading. Locations are one-based pages or lines and PDF points from top left.

    A shared reading is not evidence of independent measurements of X, Y and Z.
    The unit describes its interpretation, including powers of ten and any
    explicitly provisional assumptions stated in the source condition.
    """

    field: str
    axes: str
    printed: str
    unit: str
    page: int | None
    location_pt: tuple[float, ...]
    line: int | None
####


@dataclass(frozen=True)
class SourceInputs:
    """The table used for the selected white noise, bias diffusion and separate stability reference."""

    source_device: str
    component_proxy: bool
    title: str
    url: str
    sha256: str | None
    access: str
    condition: str
    cells: tuple[InputCell, ...]
    interpretation: str | None = None
####


@lru_cache(maxsize=1)
def _sources() -> dict[tuple[str, str], tuple[dict, dict]]:
    register = json.loads(files("imu_catalog.qualification").joinpath("source_cells.json").read_bytes())
    result = {}
    for row in register["rows"]:
        for device in row["devices"]:
            for profile in row["profiles"]:
                result[device, profile] = row, register["sources"][row["source"]]
            ####
        ####
    ####
    return result
####


def _source_inputs(device: Device, profile: str, kind: str) -> SourceInputs | None:
    if kind in ("extension", "zero", "assumption", "scenario_proxy"):
        return None
    ####
    proxy = kind == "component_proxy"
    name = device.name
    if proxy:
        (name,) = (rel.target for rel in device.identity.relationships if rel.kind == "uses_estimate")
        profile = "nominal"
    ####
    data = _sources().get((name, profile))
    if data is None:
        return None
    ####
    row, source = data
    fields = ["arw", "vrw"] if kind == "walk" else ["gyro_density", "accel_density"]
    if kind in ("assembly_fit", "study_fit"):
        fields.extend(["gyro_k", "accel_k"])
    ####
    if not proxy:
        fields.extend(k for k in ("gyro_stability", "accel_stability") if k in row)
    ####
    cells = []
    for key in fields:
        unit, *values = row[key]
        axes = {1: ("Shared",), 2: ("XY", "Z"), 3: ("X", "Y", "Z")}[len(values)]
        for label, (token, *location) in zip(axes, values, strict=True):
            line = location[0] if source["access"] == "Author file" else None
            page = location[0] if location and line is None else None
            cells.append(InputCell(key, label, token, unit, page, tuple(location[1:]), line))
        ####
    ####
    return SourceInputs(name, proxy, source["title"], source["url"], source["sha256"], source["access"],
                        row["condition"], tuple(cells), row.get("interpretation"))
####


@dataclass(frozen=True)
class ProfileScope:
    """The quantities a profile represents. A specification is not a run-time test."""

    purpose: str
    restriction: str
    noise_input: str
    condition: str | None
    walk_statistic: str | None
    sample_period_s: float
    gyro: ChannelScope
    accel: ChannelScope
    source_inputs: SourceInputs | None = None
####


def _channel(axis: AxisConfig, device: Device, key: str, gyro: bool, dt: float) -> ChannelScope:
    matrix = axis.noise_covariance
    density = (
        (axis.white_noise_density,) * 3 if matrix is None else tuple(sqrt(max(0.0, matrix[i][i])) for i in range(3))
    )
    terms = []
    if any(density):
        terms.append("white")
    ####
    if np.any(axis.turn_on_bias_std):
        terms.append("startup")
    ####
    correlation = axis.bias_correlation_time if np.any(axis.bias_std) else None
    if correlation:
        terms.append("drift")
    ####
    flicker = None
    if np.any(axis.flicker_bias_std):
        terms.append("flicker")
        assert axis.flicker_min_correlation_time is not None and axis.flicker_max_correlation_time is not None
        flicker = (axis.flicker_min_correlation_time, axis.flicker_max_correlation_time)
    ####
    if np.any(axis.bias_random_walk_density) or (np.any(axis.bias_std) and not correlation):
        terms.append("walk")
    ####
    # A crossing of two components need not describe the total when
    # stationary bias, startup or another stochastic term is present.
    crossings: list[WalkCrossing] = []
    if terms == ["white", "walk"]:
        drive = axis.bias_random_walk_density if np.any(axis.bias_random_walk_density) else axis.bias_std
        for label, noise, q in zip("XYZ", density, np.broadcast_to(drive, 3), strict=True):
            if noise > 0 and q > 0:
                crossings.append(WalkCrossing(
                    label, float(q), _walk_time(noise, float(q), dt, integral=False),
                    _walk_time(noise, float(q), dt, integral=True),
                ))
            ####
        ####
    ####
    return ChannelScope(
        tuple(terms),
        density,
        correlation,
        flicker,
        axis.measurement_range,
        axis.apply_clipping and axis.measurement_range is not None,
        axis.quantization_step,
        _stability(device, key, gyro, density),
        tuple(crossings),
    )
####


def _purpose(device: Device, row: ProfileOffering) -> tuple[str, str, str]:
    """Describe the selected input, preserving distinctions between similarly named profiles."""
    name, family, key = device.name, device.identity.family, row.profile
    if name not in catalog or device != catalog[name]:
        return "Extension profile", "Use the contributor's evidence. No built-in review applies.", "extension"
    ####
    if name == "ideal":
        return "Zero-error software control", "Use for testing the measurement pipeline only.", "zero"
    ####
    if name == "human":
        return (
            "Illustrative vestibular threshold comparison",
            "No validated physiological duration, adaptation model or navigation accuracy.",
            "assumption",
        )
    ####
    if (
        key == "m3dgr_experimental"
        or name == "trimble_gs520"
        or any(s.kind == "uses_estimate" for s in device.identity.relationships)
    ):
        if key == "m3dgr_experimental":
            return (
                "Reproduce M3DGR assembly noise and bias-walk coefficients",
                "The record length and fitting interval are unknown. Neither coefficient verifies another unit.",
                "assembly_fit",
            )
        ####
        if row.noise_evidence.value == "proxy":
            return (
                "Explore component noise at the configured assembly rate",
                "Component density cannot establish assembly filtering, bias or drift.",
                "component_proxy",
            )
        ####
        if name == "cat_3338538":
            return (
                "Test borrowed GS520 engineering assumptions",
                "Cat identifies this assembly and its CAN interface. The output rate, warm-up and bias behavior are unverified.",
                "scenario_proxy",
            )
        ####
        if name == "cat_6700535":
            return (
                "Test borrowed GS520 engineering assumptions",
                "Cat describes a grade guidance sensor. The part listing supplies no inertial sample rate, range or stability interval.",
                "scenario_proxy",
            )
        ####
        donor = name == "trimble_gs520"
        return (
            "Test GS520 engineering assumptions" if donor else "Test borrowed GS520 engineering assumptions",
            "The scenarios are sensitivity settings. They give no measured bounds or occurrence probabilities.",
            "assumption" if donor else "scenario_proxy",
        )
    ####
    if family == "iphone":
        if name == "iphone_4":
            return (
                "Reproduce the one-second white-noise interpretation",
                "Figure 2 and the printed walk units disagree by a factor of 60. The one-second interpretation is provisional.",
                "study_noise",
            )
        ####
        if name == "iphone_13_pro":
            walk = key == "bias_walk"
            return (
                "Reproduce the study's noise and bias diffusion" if walk else "Isolate the study's white noise",
                "Table 5.2 prints radians for acceleration. The model assumes SI acceleration and equal axes. "
                "The eight-hour recording does not qualify an eight-hour simulation.",
                "study_fit" if walk else "study_noise",
            )
        ####
        if key == "bias_walk":
            return (
                "Reproduce the study's noise and bias-walk coefficients",
                "The study does not establish that bias continues to wander at this rate over longer runs.",
                "study_fit",
            )
        ####
        return (
            "Isolate the phone study's white noise",
            "A stationary phone test does not establish field performance or a bias model.",
            "study_noise",
        )
    ####
    if family == "mti_600":
        return (
            "Use datasheet noise densities as white inputs",
            "The independent stationary recording departs from this approximation, even at short times.",
            "density",
        )
    ####
    if name == "icm_20948":
        return (
            "Isolate published noise densities at an assumed 200 Hz",
            "The independent 100 Hz recording is lower near one second and much higher over minutes and hours. Neither filtering nor bias dynamics are reproduced.",
            "density",
        )
    ####
    if name == "bmi085":
        return (
            "Isolate the component's reported noise densities",
            "The 100 Hz accelerometer example differs from the 200 Hz configuration. "
            "The 200 Hz wavelet study shows slow variation on X only. Neither validates a host assembly.",
            "density",
        )
    ####
    if name == "bmi088":
        if key == "huang_experimental":
            return (
                "Reproduce the 100 Hz board model in Huang et al., Table III",
                "One stationary board study. The table estimates white noise and bias walk. "
                "Its curve misses some Figure 9 readings. Other boards and longer runs remain unverified.",
                "study_fit",
            )
        ####
        return (
            "Isolate the component's reported noise densities",
            "This 200 Hz white model omits the rise in the 100 Hz board study. The board and chip have different noise levels.",
            "density",
        )
    ####
    if name in ("iam_20680ht", "icm_40609_d"):
        return (
            "Isolate component noise at an assumed 200 Hz",
            ("The density uses indexed Rev. 1.1. The archived Rev. 1.0 corroborates the readings. "
             if name == "iam_20680ht" else "The Rev. 1.2 densities apply at 10 Hz. ")
            + "The model omits bias dynamics and output filtering.",
            "density",
        )
    ####
    if family in ("tdk_mems", "bmi08x"):
        return (
            "Explore component density at the assumed sample rate",
            "Output filtering and bias dynamics are unspecified in this profile.",
            "density",
        )
    ####
    if name == "ICM-42688-P":
        return (
            "Explore published densities with assumed startup and drift"
            if key == "nominal"
            else "Isolate published noise densities",
            "Internal filtering is omitted. The 200 Hz study shows different noise behavior across eight gyros. The catalog is configured at 1 kHz.",
            "density",
        )
    ####
    if key == "band_density" or (name == "sbg_pulse_40" and key == "nominal"):
        if not row.white_noise_only:
            return (
                "Explore published densities with assumed bias dynamics",
                "Startup and stationary drift are modeled. The drift time scale and filter response are unverified."
                if name == "sbg_pulse_40"
                else "Startup, stationary drift and flicker use assumed allocations. Internal filtering is omitted.",
                "density",
            )
        ####
        return (
            "Use published densities as white inputs",
            "The model omits the sensor's internal filtering. A spectral density alone cannot establish drift.",
            "density",
        )
    ####
    purpose = (
        "Isolate white noise from published walk coefficients"
        if row.white_noise_only
        else "Explore noise with estimated bias dynamics"
    )
    if name == "ADIS16470" and key == "nominal":
        return (
            purpose,
            "Drift and flicker time scales are assumed. The X gyro underestimates variability across all 12 units in a separate study near 30 minutes.",
            "walk",
        )
    ####
    if family == "hg1930":
        return (
            purpose,
            "Honeywell marks the walks as maxima. This profile applies those values as coefficients.",
            "walk",
        )
    ####
    if family == "hg4930" and key == "ten_year":
        return (purpose, "Ten years identifies the source's service-life condition. Aging is not simulated.", "walk")
    ####
    if family == "hg1700" and key == "nominal":
        return (
            purpose,
            "The model splits one combined bias variance equally between startup and in-run drift.",
            "walk",
        )
    ####
    if family == "hg5700":
        note = "Repeatability and stability are separate specifications. "
        if name == "hg5700ca01":
            note = "The angular walk is a three-axis RMS. Equal axes are assumed. "
        ####
        note += (
            "This profile omits both startup and drift."
            if row.white_noise_only
            else "Startup and stationary drift are approximations. The drift time scale is assumed."
        )
        return (purpose, note, "walk")
    ####
    if name == "hg9900":
        return (
            purpose,
            "The product page and brochure give different angular walk limits. The suffix is unknown.",
            "walk",
        )
    ####
    if family == "sbg_pulse" and name != "sbg_pulse_40":
        return (
            purpose,
            "The source walks describe constant temperature. Startup and time-varying bias are omitted.",
            "walk",
        )
    ####
    if row.white_noise_only:
        return (purpose, "Bias stability is separate from white noise. This profile omits time-varying bias.", "walk")
    ####
    return (purpose, "Bias dynamics are estimates. Verify the selected time scales against recordings.", "walk")
####


def profile_scope(
    device: str, profile: str = "nominal", *, seed: int | None = None, index: Catalog = catalog
) -> ProfileScope:
    """Return the selected profile's actual terms, scope and source condition.

    Supply the device draw seed for stochastic profiles. Configured ranges
    are in SI and may be assumed, even when the noise source is published.
    """
    selected = index[device]
    loaded = selected.resolve(profile, seed=seed)
    row = next(o for o in selected.offerings if o.profile == profile)
    source = selected.estimates.get(profile, selected.estimates["nominal"]).published or selected.published
    original = source.original if source else None
    purpose, restriction, kind = _purpose(selected, row)
    return ProfileScope(
        purpose,
        restriction,
        kind,
        row.condition.value if row.condition else None,
        original.walk_statistic if original else None,
        loaded.sample_period_s,
        _channel(loaded.config.gyroscope, selected, profile, True, loaded.sample_period_s),
        _channel(loaded.config.accelerometer, selected, profile, False, loaded.sample_period_s),
        _source_inputs(selected, profile, kind),
    )
####
