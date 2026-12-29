"""Thermal bias parity across stateful, stateless and serialized configurations."""

import numpy as np

from imu_error_model import AxisConfig, LinearThermalModel
from imu_catalog import Characterization, ThermalParameters, catalog


def test_old_documents_and_thermal_characterization() -> None:
    legacy = AxisConfig.model_validate({"thermal_bias_coefficient": 0.003})
    np.testing.assert_array_equal(LinearThermalModel(legacy).evaluate(13).bias_offset, np.full(3, 0.003 * (-12)))
    record = catalog["ADIS16470"].default_characterization
    assert record.gyroscope.thermal is not None
    thermal = ThermalParameters.from_axis(
        AxisConfig(thermal_bias_quadratic_coefficient=-0.003), record.gyroscope.thermal.evidence
    )
    payload = record.model_dump()
    payload["gyroscope"]["thermal"] = thermal.model_dump()
    assert Characterization.model_validate(payload).nominal().gyroscope.thermal_bias_quadratic_coefficient == -0.003
    del payload["gyroscope"]["thermal"]["bias_quadratic_coefficient"]
    assert Characterization.model_validate(payload).nominal().gyroscope.thermal_bias_quadratic_coefficient == 0
####
