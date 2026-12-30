"""Offline analysis of uniformly sampled rate records. No plotting dependencies."""

from dataclasses import dataclass
from numbers import Integral
from typing import NamedTuple

from numpy import any as any_values
from numpy import absolute, asarray, cumsum, dot, geomspace, hanning, isfinite, mean, ndarray, sqrt, unique, zeros
from numpy.fft import rfft, rfftfreq
from numpy.typing import ArrayLike

__all__ = ["AllanVariance", "AllanDeviation", "RateAnalysis", "allan_variance", "allan_deviation", "analyze_rates"]


class AllanVariance(NamedTuple):
    """Averaging times in seconds and variance in squared rate units."""

    tau_s: ndarray
    variance: ndarray
####


class AllanDeviation(NamedTuple):
    """Averaging times in seconds and deviation in input rate units."""

    tau_s: ndarray
    deviation: ndarray
####


class _AllanEstimate(NamedTuple):
    """Variance and contributing pair counts for each averaging time."""

    tau_s: ndarray
    variance: ndarray
    pair_count: ndarray
####


class _WelchSpectrum(NamedTuple):
    """One-sided power spectral density in squared rate units per Hz."""

    frequency_hz: ndarray
    psd: ndarray
####


@dataclass(frozen=True, slots=True)
class RateAnalysis:
    """Per-channel statistics. Curves have time or frequency along axis zero."""

    sample_period: float
    sample_count: int
    mean: ndarray
    std: ndarray
    rms: ndarray
    tau_s: ndarray
    allan_variance: ndarray
    pair_count: ndarray
    overlapping: bool
    frequency_hz: ndarray
    psd: ndarray

    @property
    def allan_deviation(self) -> ndarray:
        return sqrt(self.allan_variance)
    ####

    @property
    def amplitude_spectral_density(self) -> ndarray:
        """One-sided Welch ASD in input units per square root Hz."""
        return sqrt(self.psd)
    ####

    @property
    def white_noise_density(self) -> ndarray:
        """Equivalent density at each tau assuming white noise, in rate units times sqrt(s)."""
        tau = self.tau_s[:, None] if self.allan_variance.ndim == 2 else self.tau_s
        return self.allan_deviation * sqrt(tau)
    ####

    @property
    def random_walk_per_sqrt_hour(self) -> ndarray:
        """White-noise equivalent ARW or VRW by tau. Input rad/s gives rad/√h, m/s² gives (m/s)/√h."""
        return 60 * self.white_noise_density
    ####
####


def _rates(samples: ArrayLike, sample_period: float) -> ndarray:
    values = asarray(samples)
    if values.ndim not in (1, 2) or len(values) < 4 or not values.size or values.dtype.kind not in "iuf":
        raise ValueError("expected at least four real samples shaped (N,) or (N, channels)")
    ####
    if not isfinite(sample_period) or sample_period <= 0:
        raise ValueError("sample_period must be finite and positive")
    ####
    if not isfinite(values).all():
        raise ValueError("samples must be finite")
    ####
    return values.astype(float, copy=False)
####


def _allan(values: ndarray, dt: float, clusters: ArrayLike | None, overlapping: bool
           ) -> _AllanEstimate:
    n = len(values)
    sizes = unique(geomspace(1, n // 4, 24).astype(int)) if clusters is None else asarray(clusters)
    if (sizes.ndim != 1 or not sizes.size or sizes.dtype.kind not in "iu"
            or any_values(sizes < 1) or any_values(sizes > n // 2)):
        raise ValueError("cluster_sizes must contain integers from 1 through sample_count // 2")
    ####
    # Center first so a large constant offset does not accumulate in the running sum.
    prefix = zeros((n + 1, *values.shape[1:]))
    cumsum(values - values.mean(axis=0), axis=0, out=prefix[1:])
    variances = []
    pairs = []
    for size in sizes.tolist():
        stride = 1 if overlapping else size
        delta = (prefix[2 * size::stride] - 2 * prefix[size:-size:stride] + prefix[:-2 * size:stride]) / size
        pairs.append(len(delta))
        variances.append(0.5 * mean(delta ** 2, axis=0))
    ####
    return _AllanEstimate(sizes * dt, asarray(variances), asarray(pairs))
####


def allan_variance(samples: ArrayLike, sample_period: float, cluster_sizes: ArrayLike | None = None,
                   *, overlapping: bool = False) -> AllanVariance:
    """Return (tau in seconds, variance) for rates, with cluster sizes in samples.

    Adjacent averages are separated by one cluster. Overlapping mode advances the
    pair by one sample. The default advances by one cluster and drops a partial tail.
    """
    estimate = _allan(_rates(samples, sample_period), sample_period, cluster_sizes, overlapping)
    return AllanVariance(estimate.tau_s, estimate.variance)
####


def allan_deviation(samples: ArrayLike, sample_period: float, cluster_sizes: ArrayLike | None = None,
                    *, overlapping: bool = False) -> AllanDeviation:
    """Return (tau in seconds, square root of Allan variance) in the input rate units."""
    estimate = allan_variance(samples, sample_period, cluster_sizes, overlapping=overlapping)
    return AllanDeviation(estimate.tau_s, sqrt(estimate.variance))
####


def _welch(values: ndarray, dt: float, length: int) -> _WelchSpectrum:
    """Mean of one-sided, mean-removed periodograms with a periodic Hann window."""
    window = hanning(length + 1)[:-1]
    scale = dt / dot(window, window)
    if values.ndim == 2:
        window = window[:, None]
    ####
    power = zeros((length // 2 + 1, *values.shape[1:]))
    starts = range(0, len(values) - length + 1, length - length // 2)
    for start in starts:
        segment = values[start:start + length]
        spectrum = rfft((segment - segment.mean(axis=0)) * window, axis=0)
        power += absolute(spectrum) ** 2
    ####
    power[1:(length + 1) // 2] *= 2
    return _WelchSpectrum(rfftfreq(length, dt), power * (scale / len(starts)))
####


def analyze_rates(samples: ArrayLike, sample_period: float, cluster_sizes: ArrayLike | None = None,
                  *, overlapping: bool = False, segment_length: int | None = None) -> RateAnalysis:
    """Summarize an (N,) or (N, channels) stationary record at a fixed period in seconds.

    Reports population standard deviation, uncentered RMS, Allan statistics and
    one-sided Welch PSD in squared input units per Hz. Segment overlap is floor(L/2).
    """
    values = _rates(samples, sample_period)
    length = min(len(values), 1024) if segment_length is None else segment_length
    if not isinstance(length, Integral) or not 4 <= length <= len(values):
        raise ValueError("segment_length must be an integer from 4 through sample_count")
    ####
    allan = _allan(values, sample_period, cluster_sizes, overlapping)
    spectrum = _welch(values, sample_period, int(length))
    return RateAnalysis(
        sample_period=sample_period, sample_count=len(values),
        mean=asarray(values.mean(axis=0)), std=asarray(values.std(axis=0)),
        rms=asarray(sqrt(mean(values ** 2, axis=0))),
        tau_s=allan.tau_s, allan_variance=allan.variance, pair_count=allan.pair_count,
        overlapping=overlapping, frequency_hz=spectrum.frequency_hz, psd=spectrum.psd,
    )
####
