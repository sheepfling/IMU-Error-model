"""Compare the five SBG profiles with their white-noise Allan targets."""

from examples.studies.adis_study import check_walks
from imu_error_model import catalog


if __name__ == "__main__":
    for index, device in enumerate(catalog.search(family="sbg_pulse")):
        label = "random_walk" if "random_walk" in device.profiles else "nominal"
        error = check_walks(device, seed=799 + index, profile=label)
        print(f"{device.name:20} {label:14} {error:6.2%}")
    ####
####
