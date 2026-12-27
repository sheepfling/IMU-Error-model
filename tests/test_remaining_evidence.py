"""Physical limitations and retrospective diagnostics remain separate from accepted models."""

from math import sqrt

import pytest

from research.allan.validation.remaining import alternatives, clock_bounds, luong, thermal


def test_clock_constraints() -> None:
    # Synthetic units with tau = x/2, N = 2 and K = 3.
    points = [[x, sqrt(8 / x + 1.5 * x)] for x in (1., 2., 100.)]
    bounds = clock_bounds(points, 2., 3.)
    assert bounds["white_constraint"]["lower"] <= .5 <= bounds["walk_constraint"]["upper"]
    assert bounds["minimum_peak_error_decades"] == 0
    with pytest.raises(ValueError):
        clock_bounds([[0., 1.]], 2., 3.)
    ####
    traces = [trace for panel in luong().values() for trace in panel["axes"].values()]
    assert sum(t["points"] for t in traces) == 164
    assert sum(t["minimum_peak_error_decades"] > 0 for t in traces) == 5
    assert max(t["minimum_peak_error_decades"] for t in traces) == pytest.approx(.19531, abs=.00001)
####


def test_temperature_is_not_time() -> None:
    panels = thermal()
    assert {p["figure"] for p in panels.values()} == {5, 8}
    for panel in panels.values():
        assert panel["modeled_thermal_shift"] == 0
        assert all(abs(d) > panel["opposing_pixel_shift"] for d in panel["warm_minus_cold"].values())
    ####
####


def test_alternative_models_do_not_change_decisions() -> None:
    screened = alternatives()
    assert len(screened) == 14
    paired = set()
    for device, channels in screened.items():
        assert set(channels) == {"gyro", "accel"}
        assert all(len(c["models"]) == 8 for c in channels.values())
        if all(any(m["passes"] for m in c["models"].values()) for c in channels.values()):
            paired.add(device)
            # The more complex alternatives fail the relative improvement requirement.
            for code in ("FR", "GR", "FGR"):
                model = channels["accel"]["models"][code]
                assert model["passes"] and not model["improves_simple"]
            ####
        ####
    ####
    assert paired == {"ADIS16577-2", "ADIS16577-3"}
    assert screened["ADIS16577-2"]["accel"] == screened["ADIS16577-3"]["accel"]
####
