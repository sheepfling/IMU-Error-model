"""Screen Xsens slow-process hypotheses against independent digitized figures."""

import csv
from pathlib import Path

import numpy as np

from examples.catalog_explorer import lidar_evidence
from research.allan.growth import solve


def screen():
    evidence = lidar_evidence()
    for channel, study in evidence["study"].items():
        prediction = dict(study["white"])
        for axis in "XYZ":
            pairs = sorted(
                (float(p["tau_s"]), float(p["adev"]))
                for p in evidence["points"]
                if p["channel"] == channel and p["axis"] == axis
            )
            t, y = np.array(pairs).T
            white = np.array([[prediction[x] ** 2 for x in t]])
            for fraction in (0.65, 0.75, 0.85):
                cutoff = int(len(t) * fraction)
                train = np.arange(len(t)) < cutoff
                for model in ("W", "F", "G", "R", "FR", "GR"):
                    fit = solve(t, white, y[None, :], train, model)
                    yield dict(
                        channel=channel, axis=axis, unit=study["unit"], model=model,
                        train_points=cutoff, tail_points=len(t) - cutoff, tail_start_s=t[cutoff],
                        train_fraction=fraction, train_log_rms=fit["train"], tail_log_rms=fit["test"],
                        gm_s=fit["time"], grid_edge=fit["edge"],
                        **{key: fit["amplitudes"].get(key) for key in "FGR"},
                    )


if __name__ == "__main__":
    rows = list(screen())
    with Path(__file__).with_name("analysis").joinpath("xsens_screen.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
