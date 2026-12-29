"""Descriptive Allan comparisons at source readings, independent of run qualification."""

from bisect import bisect_left
from dataclasses import dataclass
import math

__all__ = ["AdditiveLimits", "AxisTrace", "FigureComparison", "LocalComparison", "RepeatedStudy", "StudyRange"]

# The original study samples at about a quarter decade. Allow one missing
# sample. Never treat widely separated readings as a tested neighborhood.
MAX_GAP_DECADES = 0.5
LOG_TOLERANCE = 0.15


def close_in_time(left: float, right: float) -> bool:
    return math.log10(right / left) <= MAX_GAP_DECADES + 1e-12
####


def passes(ratio: float, allowance: float = 0.0) -> bool:
    return ratio > 0 and abs(math.log10(ratio)) <= LOG_TOLERANCE - allowance
####


@dataclass(frozen=True)
class LocalComparison:
    """Reading times and observed / modeled deviation. Missing values stay empty."""

    status: str
    times_s: tuple[float, ...] = ()
    observed_over_model: tuple[float, ...] = ()
    edge_sensitive: bool = False
    source_bounds_over_model: tuple[tuple[float, float], ...] = ()

    def usable_for_record(self, record_s: float | None) -> bool:
        """Check the coordinates and space for two windows, without judging agreement.

        An unreported duration leaves this geometric check open. At a
        bracket, both printed averaging times must fit in the recording.
        """
        return bool(self.observed_over_model and self.times_s) and not self.edge_sensitive and (
            record_s is None or 2 * self.times_s[-1] <= record_s
        )
    ####
####


@dataclass(frozen=True)
class AdditiveLimits:
    """Best-case lower bounds on peak log10 error against one printed trace.

    A pair of averaging times witnesses a slope obstruction even if all
    amplitudes are free. A single time can rule out retaining the specified
    white input. Neither test infers physical accuracy from a printed line.
    """

    shape_error_decades: float
    shape_pair_s: tuple[float, float] | None
    white_error_decades: float | None
    white_time_s: float | None

    @property
    def conflict(self) -> str | None:
        """Report the stronger obstruction first. None means no exclusion."""
        if self.shape_error_decades > LOG_TOLERANCE + 1e-12:
            return "additive_shape"
        ####
        if self.white_error_decades is not None and self.white_error_decades > LOG_TOLERANCE + 1e-12:
            return "fixed_white"
        ####
        return None
    ####
####


@dataclass(frozen=True)
class AxisTrace:
    """SI rates in rad/s or m/s². The printed axis may be unspecified."""

    tau_s: tuple[float, ...]
    observed_si: tuple[float, ...]
    predicted_si: tuple[float, ...]
    reading_allowance_decades: float = 0.0
    printed_values: tuple[float, ...] = ()
    printed_unit: str = ""
    supplemental_s: tuple[float, ...] = ()
    edge_position_decades: float = 0.0
    edge_height_decades: float = 0.0
    source_interval_si: tuple[tuple[float, float], ...] = ()
    printed_statistic: str = "deviation"

    def __post_init__(self) -> None:
        if self.printed_statistic not in ("variance", "deviation"):
            raise ValueError("Specify variance or deviation for printed points")
        ####
        count = len(self.tau_s)
        if (
            not count
            or count != len(self.observed_si)
            or any(x and len(x) != count for x in (self.predicted_si, self.printed_values, self.source_interval_si))
        ):
            raise ValueError("Mismatched Allan trace lengths")
        ####
        if not 0 <= self.reading_allowance_decades < LOG_TOLERANCE:
            raise ValueError("Invalid reading allowance")
        ####
        if any(not math.isfinite(v) or v <= 0 for v in self.tau_s + self.observed_si + self.printed_values):
            raise ValueError("Expected positive finite Allan observations")
        ####
        for v, (low, high) in zip(self.observed_si, self.source_interval_si):
            if not 0 < low <= v <= high < math.inf:
                raise ValueError("Source interval must enclose the printed reading")
            ####
        ####
        if any(b <= a for a, b in zip(self.tau_s, self.tau_s[1:])):
            raise ValueError("Averaging times must increase")
        ####
        if any(not math.isfinite(v) or v < 0 for v in self.predicted_si):
            raise ValueError("Invalid Allan prediction")
        ####
    ####


    def additive_limits(self, white_density_si: float | None = None) -> AdditiveLimits:
        """Check continuous additive expectations against these samples only.

        Use SI deviation per root Hz for the optional white coefficient.
        Every independent sum of white, stationary exponential, finite
        flicker and bias walk variances has log deviation slope in
        [-1/2, 1/2]. Give each endpoint the full reading allowance and
        any reported pointwise interval in the favorable direction.
        These are necessary conditions only. Finite-sample scatter,
        filters and nonlinear output effects can violate the slope bound.
        """
        if white_density_si is not None and (not math.isfinite(white_density_si) or white_density_si < 0):
            raise ValueError("Expected a finite nonnegative white input or None")
        ####
        white = None if white_density_si is None else 0.
        white_at = None
        peak, pair = 0., None
        # For a new sample, two prefix extrema suffice to check all earlier
        # pairs. No assumption about the signal inside a plotting gap is needed.
        max_falling, min_rising = -math.inf, math.inf
        fall_time = rise_time = 0.
        for j, (t, y) in enumerate(zip(self.tau_s, self.observed_si, strict=True)):
            x = .5 * math.log10(t)
            low, high = self.source_interval_si[j] if self.source_interval_si else (y, y)
            margin = self.reading_allowance_decades
            if t in self.supplemental_s:
                margin = max(margin, self.edge_height_decades + .5 * self.edge_position_decades)
            ####
            lo, hi = math.log10(low) - margin, math.log10(high) + margin
            # The unavoidable excess may be split between the two endpoints.
            for earlier, gap in ((fall_time, max_falling - hi - x), (rise_time, lo - x - min_rising)):
                if gap > 2 * peak:
                    peak, pair = gap / 2, (earlier, t)
                ####
            ####
            if lo + x > max_falling:
                max_falling, fall_time = lo + x, t
            ####
            if hi - x < min_rising:
                min_rising, rise_time = hi - x, t
            ####
            if white_density_si and white is not None:
                excess = math.log10(white_density_si) - x - hi
                if excess > white:
                    white, white_at = excess, t
                ####
            ####
        ####
        return AdditiveLimits(peak, pair, white, white_at)
    ####


    def gap_indices(self) -> list[int]:
        """Insert a visual break before these readings in a connected plot."""
        return [j for j, t in enumerate(self.tau_s) if j and not close_in_time(self.tau_s[j - 1], t)]
    ####


    def at(self, averaging_s: float) -> LocalComparison:
        """Inspect the exact reading or both neighbors. Do not interpolate a measurement."""
        if not math.isfinite(averaging_s) or averaging_s <= 0:
            raise ValueError("Averaging time must be finite and positive")
        ####
        t = self.tau_s
        if not t[0] <= averaging_s <= t[-1]:
            return LocalComparison("outside")
        ####
        j = bisect_left(t, averaging_s)
        i = j if averaging_s == t[j] else j - 1
        times = t[i : j + 1]
        if not close_in_time(t[i], t[j]):
            return LocalComparison("gap", times)
        ####
        if not self.predicted_si or any(v <= 0 for v in self.predicted_si[i : j + 1]):
            return LocalComparison("incomparable", times)
        ####
        ratios = tuple(self.observed_si[k] / self.predicted_si[k] for k in range(i, j + 1))
        deviations = [math.log10(r) for r in ratios]
        # Sensitivity to one PDF point at newly recovered curve endpoints.
        # A small change in the terminal abscissa can remove the bracket.
        ends = [t for t in times if t in self.supplemental_s and self.edge_position_decades]
        edge = any(abs(math.log10(t / averaging_s)) <= self.edge_position_decades for t in ends)
        allowance = max(self.reading_allowance_decades, self.edge_height_decades if ends else 0.0)
        hi = LOG_TOLERANCE + allowance
        if max(deviations) > hi and min(deviations) < -hi:
            status = "mixed"
        elif max(deviations) > hi:
            status = "underpredicts"
        elif min(deviations) < -hi:
            status = "overpredicts"
        elif max(map(abs, deviations)) > LOG_TOLERANCE - allowance:
            status = "borderline"
        else:
            status = "close"
        ####
        bounds = tuple(
            (lo / self.predicted_si[k], hi / self.predicted_si[k])
            for k, (lo, hi) in enumerate(self.source_interval_si[i : j + 1], start=i)
        )
        return LocalComparison(status, times, ratios, edge, bounds)
    ####


    def matching_brackets(self, *, eligible: tuple[bool,...] | None = None) -> list[tuple[float, float]]:
        """Report consecutive close readings only. Isolated matches have no width."""
        if eligible is not None and len(eligible) != len(self.tau_s):
            raise ValueError("Supply one eligibility flag per source reading")
        ####
        result: list[tuple[float, float]] = []
        start = None
        for j, t in enumerate(self.tau_s):
            local = self.at(t)
            if local.status != "close" or local.edge_sensitive or (eligible is not None and not eligible[j]):
                start = None
            elif start is None or not close_in_time(self.tau_s[j - 1], t):
                start = self.tau_s[j]
            elif result and result[-1][0] == start:
                result[-1] = (start, t)
            else:
                result.append((start, t))
            ####
        ####
        return result
    ####
####


@dataclass(frozen=True)
class FigureComparison:
    """Comparisons to printed traces. This is never a hardware accuracy guarantee."""

    sensor: str
    title: str
    url: str
    source_sha256: str
    condition: str
    shared_devices: tuple[str, ...]
    axes: dict[str, AxisTrace]
    provisional: bool
    supplemental_s: tuple[float, ...]
    coordinate_check: str | None = None

    def at(self, averaging_s: float) -> dict[str, LocalComparison]:
        return {axis: readings.at(averaging_s) for axis, readings in self.axes.items()}
    ####
####


@dataclass(frozen=True)
class StudyRange:
    """Spread across visible measurements. Never a confidence interval or a fitted range."""

    title: str
    group: str
    sensor: str
    axis: str
    total: int
    available: int
    close: int
    model_low: int
    model_high: int
    borderline: int
    times_s: tuple[float, float] | None
    observed_over_model: tuple[float, float] | None
####


@dataclass(frozen=True)
class RepeatedStudy:
    """A panel of runs, units or unassigned axes, kept separate from source fits."""

    title: str
    url: str
    source_sha256: str
    condition: str
    sensor: str
    axis: str
    group: str
    printed_statistic: str
    sample_hz: float | None
    record_s: float | None
    traces: dict[str, AxisTrace]

    def at(self, averaging_s: float) -> StudyRange:
        """Range across the exact readings bracketing the requested time."""
        readings = [r.at(averaging_s) for r in self.traces.values()]
        usable = [r for r in readings if r.observed_over_model]
        times = [t for r in usable for t in r.times_s]
        ratios = [v for r in usable for v in r.observed_over_model]
        return StudyRange(
            self.title,
            self.group,
            self.sensor,
            self.axis,
            len(readings),
            len(usable),
            sum(r.status == "close" for r in usable),
            sum(r.status in ("underpredicts", "mixed") for r in usable),
            sum(r.status in ("overpredicts", "mixed") for r in usable),
            sum(r.status == "borderline" for r in usable),
            (min(times), max(times)) if times else None,
            (min(ratios), max(ratios)) if ratios else None,
        )
    ####
####
