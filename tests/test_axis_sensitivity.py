"""Guard the manufacturer holdout experiment independently of profile selection."""

import numpy as np
import pytest

from research.allan.models.axis_sensitivity import DEVICES, fit_axes, results, split_masks
from research.allan.models.growth import flicker


def test_axis_recovery_and_no_holdout_leakage() -> None:
    pytest.importorskip("scipy")
    t = np.geomspace(1, 10000, 17)
    white = np.array([20, 23, 19])[:, None] ** 2 / t
    f = np.array([2, 5, 3])
    r = np.array([0.08, 0.13, 0.04])
    y = np.sqrt(white + f[:, None] ** 2 * flicker(t) + r[:, None] ** 2 * t / 3)
    train = split_masks(t)["from_lower_neighbor"]
    assert t[train][-1] < 3200 and sum(~train) == 2
    for model in ("shared_F_axis_R", "axis_F", "axis_F_axis_R"):
        amplitudes, walks, predicted = fit_axes(t, white, y, train, model)
        changed = y.copy()
        changed[:, ~train] *= 10
        np.testing.assert_array_equal(fit_axes(t, white, changed, train, model)[2], predicted)
        if model == "axis_F_axis_R":
            np.testing.assert_allclose(amplitudes, f, rtol=1e-5)
            np.testing.assert_allclose(walks, r, rtol=1e-5)
        ####
    ####
####


@pytest.mark.parametrize("name", DEVICES)
def test_gyro_tail_sensitivity(name: str) -> None:
    pytest.importorskip("scipy")
    scores = {(row["split"], row["model"], row["axis"]): row for row in results(name)}
    assert len(scores) == 27
    for axis in "XYZ":
        early = scores["last_quarter", "axis_F_axis_R", axis]
        near = scores["from_lower_neighbor", "axis_F_axis_R", axis]
        assert early["both_withheld"] and near["both_withheld"]
        assert float(near["lower_s"]) < float(near["tau_s"]) < float(near["upper_s"])
        assert float(near["held_out_log_rms"]) < 0.06
        assert float(early["held_out_log_rms"]) < 0.15
        assert near["simulated_deg_h"] == pytest.approx(near["predicted_deg_h"], rel=0.08)
    ####
    assert float(scores["last_quarter", "shared_F_axis_R", "Y"]["held_out_log_rms"]) > 0.24
    assert float(scores["last_quarter", "axis_F_axis_R", "X"]["upper_fit_over_figure"]) > 1.5
####
