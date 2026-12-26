"""Check Honeywell MEMS profiles separately for each published condition."""

from examples.studies.adis_study import check_walks
from imu_error_model import catalog


if __name__ == "__main__":
    for index, device in enumerate(catalog.search(manufacturer="Honeywell", tag="white_noise_only")):
        for label, estimate in device.estimates.items():
            spec = estimate.published
            if spec and spec.original:
                error = check_walks(device, seed=317 + index, profile=label)
                print(f"{device.name:14} {spec.original.condition.value:20} {error:6.2%}")
            ####
        ####
    ####
####
