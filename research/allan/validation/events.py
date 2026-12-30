"""Check whether one level change can imitate a bias walk in the deposited calibrations.

This retrospective diagnostic cannot identify the
cause, sign, exact timestamp, physical step size or duration of the recording.
"""

from dataclasses import asdict, dataclass
from typing import Literal

import numpy as np

from research.allan.capture.field_records import Stream

__all__ = [
    "CountTrial", "Diagnostic", "Score", "ShapeTrial", "diagnostic", "export", "finite_step", "modulation", "timing",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class Score:
    """Amplitude from the early bins and log deviations on each side of the split."""

    amplitude_si: float
    training_rms_decades: float
    later_rms_decades: float
    later_max_factor: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class ShapeTrial:
    """Long-record shape comparison with duration absorbed into the fitted amplitude."""

    sensor: str
    axis: str
    model: Literal["walk", "one_step"]
    score: Score
####


@dataclass(frozen=True, slots=True, kw_only=True)
class CountTrial:
    """Conditional step magnitude assuming a specific record length and sample count."""

    sensor: str
    axis: str
    assumed_sample_count: int
    assumed_duration_s: int
    score: Score
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Diagnostic:
    """Per-axis comparisons at a shared offset estimated from the early accelerometer Z readings."""

    stream: str
    source_sha256: str
    source: str
    candidate_offset_s: float
    train_s: tuple[int, int]
    later_s: tuple[int, int]
    sequence_setting_s: int
    sample_hz: int
    record_s: None
    physical_run_limit_s: None
    scores: tuple[ShapeTrial, ...]
    count_sensitivity: tuple[CountTrial, ...]
####


def modulation(tau_s: np.ndarray, offset_s: np.ndarray | float) -> np.ndarray:
    """Return the alignment factor for non-overlapping differences around an interior step.

    Adjacent means change by fractions f and 1-f of the level shift.
    Dividing by the number of differences introduces an additional
    sqrt(tau) dependence for long records. The unknown duration stays in
    the scale. This approximation omits the incomplete terminal block.
    """
    f = np.remainder(offset_s / tau_s, 1.0)
    return np.hypot(f, 1 - f)
####




def timing(tau_s: np.ndarray, deviation: np.ndarray, maximum_s: int) -> float:
    """Profile out the unknown amplitude on Z acceleration. Return a candidate offset in seconds."""
    residual = np.log10(deviation / np.sqrt(tau_s))

    def loss(grid: np.ndarray) -> np.ndarray:
        model = modulation(tau_s, grid[:, None])
        return np.std(residual - np.log10(model), axis=1)
    ####


    # Start with one search within the requested sequence, allowing at
    # least a whole bin before and after the affected bin at 1,000 s.
    grid = np.arange(1000, maximum_s - 2000 + 1, 4)
    if not grid.size:
        raise ValueError("Sequence setting too short to test an interior step")
    ####
    scores = np.concatenate([loss(g) for g in np.array_split(grid, (len(grid) + 511) // 512)])
    coarse = grid[np.argmin(scores)]
    refine = np.arange(10 * max(grid[0], coarse - 4), 10 * min(grid[-1], coarse + 4) + 1) / 10
    return float(refine[np.argmin(loss(refine))])
####




def finite_step(tau_s: np.ndarray, offset_s: float, rate_hz: int, samples: int) -> np.ndarray:
    """Deviation for a unit jump under the cited estimator's strict final-block rule.

    Bin starts satisfy j < samples - width, even for an exact multiple.
    Require complete neighboring blocks on each side of the step.
    """
    widths = (tau_s * rate_hz).astype(np.int64)
    at = round(offset_s * rate_hz)
    if np.any(widths <= 0) or not np.array_equal(widths, tau_s * rate_hz) or abs(at - offset_s * rate_hz) > 1e-8:
        raise ValueError("The step and averaging times must align with the sampling grid")
    ####
    blocks = (samples - 1) // widths
    if np.any(at < widths) or np.any(at // widths + 2 > blocks):
        raise ValueError("Expected a complete block before and after the level change")
    ####
    return modulation(widths, float(at)) / np.sqrt(2 * (blocks - 1))
####


def _score(observed: np.ndarray, shape: np.ndarray, train: np.ndarray) -> Score:
    """Estimate a scale on the training interval and score the held-out readings separately."""
    scale = float(10 ** np.mean(np.log10(observed[train] / shape[train])))
    error = np.log10(scale * shape / observed)
    return Score(
        amplitude_si=scale,
        training_rms_decades=float(np.sqrt(np.mean(error[train] ** 2))),
        later_rms_decades=float(np.sqrt(np.mean(error[~train] ** 2))),
        later_max_factor=float(10 ** np.abs(error[~train]).max()),
    )
####


def diagnostic(record: Stream) -> Diagnostic:
    """Compare a common event and pure diffusion on later bins, preserving all six separate scales."""
    panel = record.event_panel
    t = np.asarray(panel.tau_s, dtype=float)
    train = t < 400
    observed = panel.deviation_si
    offset = timing(t[train], np.asarray(observed["accel"]["Z"])[train], record.sequence_setting_s)
    # Use published durations only as conditional counts. Do not optimize
    # a length against the ripple or assign one as the physical duration.
    rate, setting = record.sample_hz, record.sequence_setting_s
    durations = [setting]
    if record.stream == "adis":
        durations.extend((10 * 3600, 18 * 3600, 36 * 3600))
    ####
    finite = {
        seconds: finite_step(t, offset, rate, rate * seconds) for seconds in durations if seconds >= offset + 2000
    }
    result: list[ShapeTrial] = []
    conditional: list[CountTrial] = []
    walk = np.sqrt(t / 3)
    step = np.sqrt(t) * modulation(t, offset)
    for sensor, axes in observed.items():
        for axis, y in axes.items():
            values = np.asarray(y)
            result.append(ShapeTrial(sensor=sensor, axis=axis, model="walk", score=_score(values, walk, train)))
            result.append(ShapeTrial(sensor=sensor, axis=axis, model="one_step", score=_score(values, step, train)))
            for seconds, shape in finite.items():
                conditional.append(
                    CountTrial(
                        sensor=sensor,
                        axis=axis,
                        assumed_sample_count=seconds * rate,
                        assumed_duration_s=seconds,
                        score=_score(values, shape, train),
                    )
                )
            ####
        ####
    ####
    return Diagnostic(
        stream=record.stream,
        source_sha256=record.sha256,
        source=record.url,
        candidate_offset_s=offset,
        train_s=(int(t[0]), int(t[train][-1])),
        later_s=(int(t[~train][0]), int(t[-1])),
        sequence_setting_s=record.sequence_setting_s,
        sample_hz=rate,
        record_s=record.record_s,
        physical_run_limit_s=None,
        scores=tuple(result),
        count_sensitivity=tuple(conditional),
    )
####


def export(result: Diagnostic) -> dict[str, object]:
    """Serialize study provenance, long-record scores and conditional step sizes for one stream."""
    return dict(
        stream=result.stream,
        source_sha256=result.source_sha256,
        source=result.source,
        axis_for_timing="accel Z",
        candidate_offset_s=result.candidate_offset_s,
        train_s=list(result.train_s),
        later_s=list(result.later_s),
        sequence_setting_s=result.sequence_setting_s,
        sample_hz=result.sample_hz,
        record_s=result.record_s,
        physical_run_limit_s=result.physical_run_limit_s,
        assumption=(
            "One interior step. The long-record scale absorbs duration. Conditional magnitudes assume consecutive "
            "samples and strict final-bin exclusion at each trial count."
        ),
        disposition=(
            "Retrospective shape comparison only. Inspect the original recording before estimating device drift."
        ),
        scores=[
            dict(
                sensor=row.sensor, axis=row.axis, model=row.model,
                amplitude_unit="(rad/s)/√s" if row.sensor == "gyro" else "(m/s²)/√s",
                **asdict(row.score),
            )
            for row in result.scores
        ],
        count_sensitivity=[
            dict(
                sensor=trial.sensor, axis=trial.axis,
                assumed_sample_count=trial.assumed_sample_count, assumed_duration_s=trial.assumed_duration_s,
                amplitude_unit="rad/s" if trial.sensor == "gyro" else "m/s²",
                **asdict(trial.score),
            )
            for trial in result.count_sensitivity
        ],
    )
####
