"""Optional rising-drift comparisons for specific reviewed Honeywell configurations."""

from dataclasses import dataclass
from math import hypot, sqrt
from typing import Final

from ..catalogs import Catalog, catalog
from imu_error_model.config import AxisConfig
from imu_error_model.processes import flicker_component_parameters, gauss_markov_parameters
from .scenarios import XYZ, RunScenario, ScenarioKind, run_scenario, stress_case
from .transitions import transition

__all__ = ["growth_case"]

_HG1700: Final = {"hg1700ag58", "hg1700ag59", "hg1700ag60", "hg1700ag61", "hg1700ag71"}
_REVERSION: Final = {"hg5700aa01", "hg5700ba01", "hg5700ca01", "hg9900"}


_BANK: Final = {
    "hg1120aa50",
    "hg1120ba50",
    "hg1120ca50",
    "hg1125aa01",
    "hg1125ba01",
    "hg1125ca01",
    "hg1930aa50",
    "hg1930ba50",
    "hg1930ca50",
    "hg4930as36",
    "hg4930bs36",
    "hg4930cs36",
}


# Each pair has its own reviewed grade bank and configuration digest.
# Never reuse the factory-fresh HG4930 study on a full-life profile.
_CONDITIONS: Final = {
    "full_temperature": {"hg1120aa50", "hg1120ba50", "hg1120ca50"},
    "standard": {"hg1930aa50", "hg1930ba50", "hg1930ca50"},
    "ten_year": {
        "hg4930aa51", "hg4930ab50", "hg4930an01", "hg4930an04", "hg4930ba51",
        "hg4930ca51", "hg4930cb50", "hg4930cn01", "hg4930cn04",
    },
}


@dataclass(frozen=True, slots=True, kw_only=True)
class _Growth:
    """One triad and, only for a released flicker mode, its former time constant."""

    axis: AxisConfig
    released_s: float | None = None

    def integral(self, before: XYZ, count: int, dt: float) -> XYZ:
        """Replace the released mode's variance in the three parent integral spreads."""
        drive = self.axis.bias_random_walk_density
        if not isinstance(drive, float):
            raise ValueError("Expected a shared walk amplitude on the three axes")
        ####
        if not drive:
            return before
        ####
        # Updated bias enters this sample. The innovations contribute n, n-1, ..., 1 times.
        n = count
        sigma = drive * sqrt(dt**3 * n * (n + 1) * (2 * n + 1) / 6)
        if self.released_s is None:
            x, y, z = (hypot(value, sigma) for value in before)
        else:
            initial = self.axis.turn_on_bias_std
            if not isinstance(initial, float):
                raise ValueError("Expected the shared initial spread of one flicker mode")
            ####
            a, cov = transition(dt, n, self.released_s)
            old = initial**2 * (cov[1, 1] + a[1, 0] ** 2)
            new = (initial * n * dt) ** 2 + sigma**2
            x, y, z = (sqrt(value * value - old + new) for value in before)
        ####
        return x, y, z
    ####
####


def _drive(sigma: float, time: float, dt: float) -> float:
    """Return a random-walk drive with the same one-step innovation as stationary drift."""
    _, variance = gauss_markov_parameters(sigma, time, dt)
    return sqrt(float(variance) / dt)
####


def _release_slowest(axis: AxisConfig, dt: float) -> _Growth:
    """Keep the shorter modes and replace the longest with initial spread and a walk."""
    times, amps = flicker_component_parameters(axis)
    if (
        len(times) < 3
        or amps.ndim != 1
        or axis.turn_on_bias_std != 0
        or axis.bias_random_walk_density != 0
        or axis.bias_std != 0
        or times[-1] != 10000.
    ):
        raise ValueError("Expected the reviewed scalar bias bank only")
    ####
    time, sigma = float(times[-1]), float(amps[-1])
    # Shortening the grid moves the normalization point. Recalibrate to preserve each amplitude.
    shorter = axis.model_copy(update={
        "flicker_components": len(times) - 1,
        "flicker_max_correlation_time": float(times[-2]),
        "flicker_bias_std": 1.0,
    })
    _, unit = flicker_component_parameters(shorter)
    adjusted = shorter.model_copy(update={
        "flicker_bias_std": sigma / float(unit[0]),
        "turn_on_bias_std": sigma,
        "bias_random_walk_density": _drive(sigma, time, dt),
    })
    return _Growth(axis=adjusted, released_s=time)
####


def _release_drift(base: AxisConfig, frozen: AxisConfig, dt: float) -> _Growth:
    """Keep the frozen initial spread and carry forward the base one-step innovation."""
    if not isinstance(base.bias_std, float) or not base.bias_correlation_time:
        raise ValueError("Expected scalar stationary drift")
    ####
    drive = _drive(base.bias_std, base.bias_correlation_time, dt)
    return _Growth(axis=frozen.model_copy(update={"bias_random_walk_density": drive}))
####


def growth_case(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> RunScenario | None:
    """Return a runnable, unqualified alternative for a reviewed bias model.

    Keep the initial distribution and white input. Replace stationary bias
    evolution entirely so the same innovation is never counted twice.
    """
    name = index[device].name
    bank = name in (_BANK if profile == "nominal" else _CONDITIONS.get(profile, set()))
    if not bank and (profile != "nominal" or name not in _HG1700 | _REVERSION):
        return None
    ####
    parent = run_scenario(device, profile, index=index)
    if parent is None:
        return None
    ####
    if bank and parent.kind not in {"grade", "family"}:
        raise ValueError("Expected the selected condition's stationary bias comparison")
    ####
    if not bank and parent.kind != "persistence":
        raise ValueError("Growth comparison needs the reviewed frozen initial state")
    ####
    doc = parent.document
    dt = doc.sample_period_s
    meta = doc.metadata
    kind: ScenarioKind
    if bank:
        gyro = _release_slowest(doc.gyroscope, dt)
        accel = _release_slowest(doc.accelerometer, dt)
        if parent.kind == "family":
            if index[device].identity.family != "hg1930":
                raise ValueError("Check the family bias convention before using this comparison")
            ####
            basis = (
                "This assumes an Allan deviation target of 0.664 times the grade's bias coefficient. "
                "An HG1930 study with an unidentified grade gives conflicting gyro labels. "
                "Its roughly 41 h plot span cannot validate elapsed accuracy."
            )
        else:
            basis = "The original stationary model uses this grade's stability value as the RMS bias."
        ####
        kind = "slow_walk"
        label = "Slow bias without mean reversion"
        source = parent.source + " · Alternative to " + parent.label
        warning = (
            basis + " The correlation times from 1 to 10,000 s are assumed. "
            "A random walk replaces the slowest component and keeps its initial spread and step noise. "
            "The initial draw is separate from startup calibration error, which is omitted. "
            "Continued growth is hypothetical and gives no measured upper bound."
        )
        if profile != "nominal":
            scope = {
                "standard": "Standard limits supply the input scales. The model preserves the roll and pitch/yaw inputs.",
                "full_temperature": "Full-temperature specifications supply fixed inputs. No temperature cycle is simulated.",
                "ten_year": "Full-life specifications supply fixed inputs. No aging process or donor walk is applied.",
            }[profile]
            warning = scope + " " + warning
        ####
    elif name in _HG1700:
        study = stress_case(device, profile, index=index)
        if not study or study.kind != "family_stress":
            raise ValueError("Missing paired HG1700 study")
        ####
        meta = meta.model_copy(update={"sources": study.document.metadata.sources})
        kind = "family_stress"
        label = "HG1700 acceleration walk · Yi"
        source = "Yi, Table B.7 · median acceleration K across axes after quadratic temperature correction."
        warning = (
            "Fit over 40–200 s on another unit. Yi omits K in the final model. "
            "Longer growth is hypothetical. Gyro bias stays frozen."
        )
        gyro = _Growth(axis=doc.gyroscope)
        # (m/s²)/√s, same sensitivity on each axis.
        accel = _Growth(axis=doc.accelerometer.model_copy(update={"bias_random_walk_density": 2.40e-5}))
    else:
        base = index[device].resolve(profile).config
        kind = "drift_stress"
        label = "Drift without mean reversion"
        source = "Each channel retains its configured initial variance and one-step bias innovation variance."
        warning = (
            "A random walk replaces the assumed restoring drift. Continued growth is a sensitivity "
            "test with no measured duration or upper bound."
        )
        gyro = _release_drift(base.gyroscope, doc.gyroscope, dt)
        accel = _release_drift(base.accelerometer, doc.accelerometer, dt)
    ####
    title = f"{name}/{profile} · {label}"
    metadata = meta.model_copy(update={
        "revision": title + " · v1",
        "tags": ("unqualified_run", "stress_only", kind, *(t for t in meta.tags if "technology_" in t)),
    })
    document = doc.model_copy(update={
        "model_name": title + " · unqualified",
        "metadata": metadata,
        "gyroscope": gyro.axis,
        "accelerometer": accel.axis,
    })
    examples = tuple(
        row.with_projection(
            gyro_rad=gyro.integral(row.scenario_gyro_rad, round(row.seconds / dt), dt),
            accel_m_s=accel.integral(row.scenario_accel_m_s, round(row.seconds / dt), dt),
        )
        for row in parent.examples
    )
    return RunScenario(
        device=parent.device,
        profile=parent.profile,
        base_sha256=parent.base_sha256,
        kind=kind,
        changes_white_input=parent.changes_white_input,
        basis_profile=parent.basis_profile,
        label=label,
        source=source,
        warning=warning,
        document=document,
        examples=examples,
    )
####
