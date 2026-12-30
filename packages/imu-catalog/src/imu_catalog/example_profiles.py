"""Profile resources shipped with this distribution."""

from imu_error_model.resources import ProfileResources


_profiles = ProfileResources("imu_catalog.data.example_profiles")
list_example_profile_categories = _profiles.list_example_profile_categories
list_example_profiles = _profiles.list_example_profiles
load_example_profile = _profiles.load_example_profile
read_example_profile = _profiles.read_example_profile
load_noiseless_profile = _profiles.load_noiseless_profile
