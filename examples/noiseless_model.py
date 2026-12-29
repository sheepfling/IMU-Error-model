"""Exercise the same standalone model exported by the lab measurement plugin."""

from imu_error_model.testing import verify_imu_model

if __package__:
    from .catalog_plugin.lab_imu.noiseless import NoiselessModel, rotation_log
else:
    from catalog_plugin.lab_imu.noiseless import NoiselessModel, rotation_log
####

__all__ = ["NoiselessModel", "rotation_log"]


if __name__ == "__main__":
    verify_imu_model(NoiselessModel)
    print("Measurement contract v1 checks passed.")
####
