
import numpy as np

from examples.catalog.experiments import triad
def test_triad_figure() -> None:
    for effect, start in (("Quadratic", -3.6), ("Cubic", -4.4)):
        series = triad(effect).plots[0].lines["Output X"]
        np.testing.assert_allclose([series[0], series[-1]], [start, 4.4])
    ####
    assert triad("Run gain", 31) != triad("Run gain", 32)
####
