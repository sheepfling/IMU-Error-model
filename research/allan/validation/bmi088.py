"""Reproduce the BMI088 board experiment and test its residuals against Figure 9."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final, Literal
from math import degrees, isclose, sqrt
from zlib import crc32

import numpy as np

from examples.catalog.allan import block_samples
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.analysis import allan_variance
from imu_catalog.qualification import figure_comparison, horizon_evidence, profile_scope
from imu_catalog.qualification.analytical import components, ou_variance
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from imu_catalog.qualification.transitions import density_covariance, native_moments
from research.allan.models.board_fit import Residuals, residuals
from research.allan.models.growth import flicker
from research.allan.models.peak import PeakFit, bounded
from research.allan.models.scenario_channels import with_dynamics
from research.allan.validation.inputs import reconcile

from research.index import Sensor

__all__ = [
    "BLOCK_SIZE", "BoardReading", "DEVICE", "PROFILE", "RECORD_RUNS", "RecordScatter", "ResidualCheck",
    "board_readings", "board_residuals", "record_scatter",
]

DEVICE: Final = "bmi088"
PROFILE: Final = "huang_experimental"
RECORD_RUNS: Final = 4096
BLOCK_SIZE: Final = 128
_SENSORS: Final[tuple[Sensor, Sensor]] = ("gyro", "accel")


@dataclass(frozen=True, slots=True, kw_only=True)
class BoardReading:
    """One matched figure coordinate. The displayed deviations use the printed rate unit."""

    sensor: Sensor
    axis: str
    tau_s: float
    recording_s: float
    whole_windows: int
    printed_variance: float
    variance_unit: str
    reading_adev: float
    chip_adev: float
    study_adev: float
    unit: str
    reading_over_chip: float
    reading_over_study: float
    study_white_si: float
    study_bias_drive_si: float
    allowance_decades: float
    source: str
    sha256: str
####


@dataclass(frozen=True, slots=True, kw_only=True)
class ResidualCheck:
    """One fixed-input candidate with separate training and later checks on an individual axis."""

    sensor: Sensor
    axis: str
    additional_terms: str
    minimum_windows: int
    first_tau_s: float
    training_end_s: float
    later_start_s: float
    last_tau_s: float
    fixed_white_si: float
    fixed_drive_si: float
    gm_si: float
    correlation_s: float | None
    comparable_grid_s: tuple[float, ...]
    flicker_si: float
    train_peak_decades: float
    later_peak_decades: float
    screen_peak_decades: float
    peak_at_s: float
    peak_limit_decades: float
    two_hour_bracket_peak_decades: float
    final_observed_over_model: float
    residuals: Residuals
####


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordScatter:
    """Finite-record spread for one source point and estimator, normalized by native-grid theory."""

    sensor: Sensor
    axis: str
    source_tau_s: float
    model_tau_s: float
    record_s: float
    native_period_s: float
    samples_per_block: int
    blocks_per_mean: int
    estimator: Literal["overlapping block means", "non-overlapping means"]
    stride_s: float
    differences: int
    seed: int
    runs: int
    study_native_adev_si: float
    empirical_rms_over_native: float
    p025_over_native: float
    median_over_native: float
    p975_over_native: float
    reading_over_study: float
    runs_at_or_above_ratio: int
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Candidate:
    """Joint XYZ objective for one possible shared Gauss–Markov time."""

    time_s: float | None
    fits: tuple[PeakFit, ...]

    @property
    def peak(self) -> float:
        """Return the worst absolute log10 error of the three axes."""
        return max(fit.train_peak for fit in self.fits)
    ####

    def amplitudes(self, term: str) -> tuple[float, float, float]:
        """Return the fitted SI amplitudes of an included process in XYZ order."""
        x, y, z = self.fits
        return x.amplitudes_si[term], y.amplitudes_si[term], z.amplitudes_si[term]
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Fit:
    """A model and shared times indistinguishable at figure resolution."""

    config: AxisConfig
    comparable_grid_s: tuple[float, ...]
####


def board_readings() -> Iterator[BoardReading]:
    """Compare Figure 9 against the chip and Table III at exactly the printed coordinates.

    The study estimated coefficients by wavelet moments. This replay does
    not choose coefficients using the late readings, or fill gaps in the figure.
    """
    study = catalog[DEVICE].resolve(PROFILE)
    offering = next(p for p in catalog[DEVICE].offerings if p.profile == PROFILE)
    scope = profile_scope(DEVICE, PROFILE)
    duration = horizon_evidence(DEVICE, PROFILE).source_record_s
    if duration is None:
        raise ValueError("Missing Huang recording duration")
    ####
    for sensor in _SENSORS:
        paper = figure_comparison(DEVICE, PROFILE, sensor=sensor)
        chip = figure_comparison(DEVICE, sensor=sensor)
        if paper is None or chip is None or paper.source_sha256 != chip.source_sha256:
            raise ValueError("Expected the same Huang figure for both comparisons")
        ####
        _, white, drive = reconcile(offering, sensor, scope, study)
        if white is None or drive is None:
            raise ValueError(f"Missing Table III coefficients for {sensor}")
        ####
        scale = degrees(1.) if sensor == "gyro" else 1.
        for i, axis in enumerate("XYZ"):
            trace, control = paper.axes[axis], chip.axes[axis]
            if (trace.printed_statistic != "variance" or trace.tau_s != control.tau_s
                    or trace.observed_si != control.observed_si):
                raise ValueError("Expected matching Figure 9 variance readings")
            ####
            for t, printed, seen, predicted, original in zip(
                trace.tau_s, trace.printed_values, trace.observed_si, trace.predicted_si, control.predicted_si, strict=True
            ):
                variance = white[i] ** 2 / t + drive[i] ** 2 * t / 3
                if (not isclose(seen * scale, sqrt(printed), rel_tol=1e-12)
                        or not isclose(predicted, sqrt(variance), rel_tol=1e-12)):
                    raise ValueError("Figure 9 or Table III conversion mismatch")
                ####
                yield BoardReading(
                    sensor=sensor, axis=axis, tau_s=t, recording_s=duration, whole_windows=int(duration / t),
                    printed_variance=printed, variance_unit=trace.printed_unit, reading_adev=seen * scale,
                    chip_adev=original * scale, study_adev=predicted * scale, unit="°/s" if sensor == "gyro" else "m/s²",
                    reading_over_chip=seen / original, reading_over_study=seen / predicted,
                    study_white_si=white[i], study_bias_drive_si=drive[i], allowance_decades=trace.reading_allowance_decades,
                    source=paper.url, sha256=paper.source_sha256,
                )
            ####
        ####
    ####
####


def _additional_bias(
    base: AxisConfig, training: list[tuple[np.ndarray, np.ndarray]], code: str, allowance: float
) -> _Fit:
    """Fit extra variance on a training prefix. Return one triad and equivalent grid times.

    All axes share a GM time. A grid point is unresolved relative to the
    optimum when its peak log error differs by at most the reading allowance.
    This is a sensitivity check, not a statistical confidence interval.
    """
    white = np.sqrt(density_covariance(base).diagonal())
    drive = np.broadcast_to(base.bias_random_walk_density, (3,))
    fixed = [{"F": np.asarray(flicker(t))} if "F" in code else {} for t, _ in training]
    # Quarter decades from the sample interval. Do not search past the training span.
    start = max(t[0] for t, _ in training)
    stop = min(t[-1] for t, _ in training)
    grid = start * 10 ** (np.arange(1 + int(4 * np.log10(stop / start))) / 4)
    candidates: list[_Candidate] = []
    for time in grid if "G" in code else (None,):
        fits = []
        for (tau, y), n, k, terms in zip(training, white, drive, fixed, strict=True):
            kernels = terms | ({"G": ou_variance(tau, time, 1.)} if time is not None else {})
            fits.append(bounded(tau, y, n, kernels, drive=k))
        ####
        candidates.append(_Candidate(time_s=time, fits=tuple(fits)))
    ####
    best = min(candidates, key=lambda candidate: candidate.peak)
    # Table III specifies a diagonal white term and a bias walk. Do not
    # silently discard any future calibration or additional error sources.
    fixed_input = AxisConfig(white_noise_density=base.white_noise_density, noise_covariance=base.noise_covariance,
                             bias_random_walk_density=base.bias_random_walk_density, apply_clipping=base.apply_clipping)
    if base != fixed_input:
        raise ValueError("The board candidate requires only the two Table III inputs")
    ####
    config = with_dynamics(
        base, stationary=best.amplitudes("G") if best.time_s is not None else 0.0,
        correlation_s=best.time_s, flicker=best.amplitudes("F") if "F" in code else None,
    )
    replay = [np.sqrt(sum(components(config, tau).values()))[i] / y for i, (tau, y) in enumerate(training)]
    if not isclose(max(np.max(np.abs(np.log10(r))) for r in replay), best.peak, rel_tol=1e-8, abs_tol=1e-10):
        raise ValueError("Configured triad failed to reproduce the fitted residuals")
    ####
    return _Fit(config=config, comparable_grid_s=tuple(
        trial.time_s for trial in candidates if trial.time_s is not None and trial.peak <= best.peak + allowance
    ))
####


def board_residuals() -> Iterator[ResidualCheck]:
    """Check additional stationary terms with both published coefficients fixed.

    Scores apply only to Figure 9. Table III itself used the recording, so
    withholding points from the *extra terms* cannot validate the hardware.
    """
    study = catalog[DEVICE].resolve(PROFILE)
    duration = horizon_evidence(DEVICE, PROFILE).source_record_s
    for sensor in _SENSORS:
        base = study.config.gyroscope if sensor == "gyro" else study.config.accelerometer
        figure = figure_comparison(DEVICE, PROFILE, sensor=sensor)
        if not duration or not figure or figure.provisional:
            raise ValueError("Missing reviewed Figure 9 recording")
        ####
        axes = [figure.axes[label] for label in "XYZ"]
        # Accelerometer Z has different early vertices. Never move readings to a common grid.
        readings = [(np.asarray(a.tau_s), np.asarray(a.observed_si)) for a in axes]
        allowance = max(axis.reading_allowance_decades for axis in axes)
        if not all(isclose(t[0], study.sample_period_s) and t[-1] > 7200 for t, _ in readings):
            raise ValueError("Unexpected Figure 9 time range")
        ####
        for windows in (100, 10):
            training = [(t[t <= duration / windows], y[t <= duration / windows]) for t, y in readings]
            for code in ("", "F", "G", "FG"):
                fit = (_additional_bias(base, training, code, allowance) if code else
                       _Fit(config=base, comparable_grid_s=()))
                config = fit.config
                for i, (tau, y) in enumerate(readings):
                    train = tau <= duration / windows
                    bracket = np.searchsorted(tau, 7200.) + np.array([-1, 0])
                    ratio = np.sqrt(sum(components(config, tau).values()))[i] / y
                    error = np.abs(np.log10(ratio))
                    yield ResidualCheck(
                        sensor=sensor, axis="XYZ"[i], additional_terms=code or "none", minimum_windows=windows,
                        first_tau_s=tau[0], training_end_s=tau[train][-1], later_start_s=tau[~train][0], last_tau_s=tau[-1],
                        fixed_white_si=sqrt(density_covariance(base)[i, i]),
                        fixed_drive_si=np.broadcast_to(config.bias_random_walk_density, (3,))[i],
                        gm_si=np.broadcast_to(config.bias_std, (3,))[i], correlation_s=config.bias_correlation_time,
                        comparable_grid_s=fit.comparable_grid_s,
                        flicker_si=np.broadcast_to(config.flicker_bias_std, (3,))[i],
                        train_peak_decades=max(error[train]), later_peak_decades=max(error[~train]),
                        screen_peak_decades=max(error[tau <= duration / 10]),
                        peak_at_s=float(tau[int(error.argmax())]), peak_limit_decades=LOG_TOLERANCE - allowance,
                        two_hour_bracket_peak_decades=max(error[bracket]), final_observed_over_model=1 / ratio[-1],
                        residuals=residuals(ratio),
                    )
                ####
            ####
        ####
    ####
####


def record_scatter(readings: Sequence[BoardReading], *, runs: int = RECORD_RUNS, size: int = BLOCK_SIZE) -> Iterator[RecordScatter]:
    """Simulate equally long records for two choices of window spacing.

    Work on exact means of native samples. Keep the nearest representable
    model time separate from the published abscissa. Both estimators and
    all averaging times for a triad use the same paths. The study doesn't
    specify its stride, so neither distribution is a hardware error bar.
    """
    study = catalog[DEVICE].resolve(PROFILE)
    dt = study.sample_period_s
    duration = horizon_evidence(DEVICE, PROFILE).source_record_s
    period = dt * size
    if runs < 2 or size <= 0 or size & (size - 1) or not duration or not isclose(round(duration / period) * period, duration):
        raise ValueError("Expected full native blocks covering the source recording and multiple realizations")
    ####
    count = round(duration / period)
    for sensor in _SENSORS:
        cfg = study.config.gyroscope if sensor == "gyro" else study.config.accelerometer
        late = [r for r in readings if r.sensor == sensor and r.tau_s >= 300]
        factors = sorted({round(row.tau_s / period) for row in late})
        if not factors or factors[0] < 1 or 2 * factors[-1] > count:
            raise ValueError("Averaging interval outside the simulated record")
        ####
        expected = np.array([native_moments(cfg, dt, size * m).allan_deviation for m in factors])
        seed = crc32(f"{DEVICE}/{PROFILE}/{sensor}/12h".encode())
        rng = np.random.default_rng(seed)
        estimates = np.empty((2, len(factors), runs, 3))
        for start in range(0, runs, 16):
            batch = min(runs - start, 16)
            means = block_samples(cfg, dt, size, rng, count, batch).reshape(count, -1)
            for k, overlap in enumerate((False, True)):
                _, variance = allan_variance(means, period, factors, overlapping=overlap)
                estimates[k, :, start:start + batch, :] = np.sqrt(variance.reshape(len(factors), batch, 3))
            ####
        ####
        # A Gaussian quadratic form has relative variance at most 2. Use
        # independent realizations here, never a count of overlapping pairs.
        relative = np.mean(estimates**2, axis=2) / expected**2 - 1
        if not np.isfinite(relative).all() or np.max(np.abs(relative)) > 6 * sqrt(2 / runs):
            raise ValueError("Finite-record simulation differs from native-grid expectation")
        ####
        for row in late:
            axis = "XYZ".index(row.axis)
            m = round(row.tau_s / period)
            i = factors.index(m)
            for k, stride in enumerate((m, 1)):
                ratios = estimates[k, i, :, axis] / expected[i, axis]
                lo, median, hi = np.quantile(ratios, [.025, .5, .975])
                observed = row.reading_over_study
                yield RecordScatter(
                    sensor=sensor, axis=row.axis, source_tau_s=row.tau_s, model_tau_s=m * period,
                    record_s=duration, native_period_s=dt, samples_per_block=size, blocks_per_mean=m,
                    estimator="overlapping block means" if k else "non-overlapping means",
                    stride_s=stride * period, differences=1 + (count - 2 * m) // stride,
                    seed=seed, runs=runs, study_native_adev_si=expected[i, axis],
                    empirical_rms_over_native=sqrt(1 + relative[k, i, axis]),
                    p025_over_native=lo, median_over_native=median, p975_over_native=hi,
                    reading_over_study=observed, runs_at_or_above_ratio=int(np.count_nonzero(ratios >= observed)),
                )
            ####
        ####
    ####
####
