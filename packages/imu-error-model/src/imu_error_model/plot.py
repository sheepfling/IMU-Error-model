"""Optional Matplotlib views of IMU analysis results."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

from numpy import any as any_values
from numpy.ma import masked_less_equal

from .analysis import RateAnalysis

if TYPE_CHECKING:
    from matplotlib.figure import Figure
####

__all__ = ["plot_analysis"]


def plot_analysis(result: RateAnalysis, *, unit: str, title: str = "IMU rate analysis",
                  labels: Sequence[str] | None = None, spectrum: Literal["psd", "asd"] = "psd") -> Figure:
    """Return an open figure without selecting a backend, showing or saving it."""
    try:
        import matplotlib.pyplot as plt
    except ModuleNotFoundError as exc:
        if exc.name not in {"matplotlib", "matplotlib.pyplot"}:
            raise
        ####
        raise ImportError("Install plotting with pip install 'imu-error-model[plot]'") from exc
    ####
    if spectrum not in ("psd", "asd"):
        raise ValueError("spectrum must be psd or asd")
    ####
    channels = result.mean.size
    if labels is None:
        labels = ("X", "Y", "Z") if channels == 3 else tuple(f"Channel {i + 1}" for i in range(channels))
    ####
    if len(labels) != channels:
        raise ValueError("provide one label per channel")
    ####
    figure, axes = plt.subplots(1, 3, figsize=(13, 4.3))
    figure.subplots_adjust(left=.075, right=.98, bottom=.19, top=.73, wspace=.43)
    figure.text(.035, .91, title, weight="bold", size=16, color="#173451")
    method = "Overlapping" if result.overlapping else "Non-overlapping"
    figure.text(.035, .845, f"{result.sample_count:,} samples   /   {1/result.sample_period:g} Hz   /   {method} Allan",
                color="#415a70")
    colors = ("#1565ad", "#ce5412", "#008375")
    tau = "Averaging time (s)"
    panels = (
        ("Allan deviation", result.tau_s, result.allan_deviation, tau, unit),
        ("Allan variance", result.tau_s, result.allan_variance, tau, f"({unit})²"),
        ("Amplitude spectral density", result.frequency_hz[1:], result.amplitude_spectral_density[1:], "Frequency (Hz)", f"{unit}/√Hz")
        if spectrum == "asd" else
        ("Power spectral density", result.frequency_hz[1:], result.psd[1:], "Frequency (Hz)", f"({unit})²/Hz"),
    )
    for ax, (name, x, y, xlabel, ylabel) in zip(axes, panels):
        ax.set_title(name, loc="left", weight="bold", fontsize=11, pad=10)
        ax.set(xlabel=xlabel, ylabel=ylabel, xscale="log")
        log_scale = any_values(y > 0)
        if log_scale:
            ax.set_yscale("log")
        ####
        for index, (label, column) in enumerate(zip(labels, y.reshape(len(x), channels).T)):
            color = colors[index] if index < len(colors) else None
            data = masked_less_equal(column, 0) if log_scale else column
            ax.plot(x, data, label=label, color=color, lw=1.25, marker="." if len(x) < 60 else None)
        ####
        ax.grid(alpha=.25)
        ax.spines[["top", "right"]].set_visible(False)
    ####
    figure.legend(*axes[0].get_legend_handles_labels(), loc="upper right", ncol=min(4, channels),
                  frameon=False, bbox_to_anchor=(.99, .96))
    return figure
####
