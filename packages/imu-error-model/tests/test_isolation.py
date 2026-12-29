"""An installed simulator must work on its own, even in a combined environment."""

import subprocess
import sys


def test_import_without_catalog() -> None:
    probe = """
import sys
sys.modules['imu_catalog'] = None
from imu_error_model import ImuModel, load_noiseless_profile
from imu_error_model.plugins import installed_model_plugins
from imu_error_model.testing import verify_imu_model

installed_model_plugins()
verify_imu_model(lambda: ImuModel(load_noiseless_profile().config))
"""
    subprocess.run([sys.executable, "-c", probe], check=True)
####
