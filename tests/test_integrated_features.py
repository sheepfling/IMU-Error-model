import json
from collections.abc import Mapping
from io import StringIO
from pathlib import Path
from typing import Any

from numpy import isclose, testing

from imu_error_model import (
    LoadedProfile,
    load_profile,
    load_profile_document,
    load_profile_stream,
)


def _assert_values_close(actual: Any, expected: Any) -> None:
    if isinstance(actual, bool) or isinstance(expected, bool):
        assert actual == expected
    elif isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        assert isclose(float(actual), float(expected))
    elif isinstance(actual, Mapping) and isinstance(expected, Mapping):
        assert actual.keys() == expected.keys()
        for key in actual:
            _assert_values_close(actual[key], expected[key])
        ####
    elif isinstance(actual, (list, tuple)) and isinstance(expected, (list, tuple)):
        assert len(actual) == len(expected)
        for actual_item, expected_item in zip(actual, expected):
            _assert_values_close(actual_item, expected_item)
        ####
    else:
        assert actual == expected
    ####
####


def test_load_profile_dispatches_json_and_yaml(short_correlation_profile_path: Path,
                                               hg9900_profile: LoadedProfile) -> None:
    json_config = load_profile(short_correlation_profile_path)
    yaml_config = hg9900_profile.config
    json_bias_correlation_time = json_config.accelerometer.bias_correlation_time
    yaml_bias_correlation_time = yaml_config.accelerometer.bias_correlation_time
    assert json_bias_correlation_time is not None
    assert yaml_bias_correlation_time is not None
    assert isclose(json_bias_correlation_time, 0.5)
    assert isclose(yaml_bias_correlation_time, 3600.0)
####


def test_json_and_yaml_documents_share_canonical_validation(
        tmp_path: Path,
        hardware_profile_texts: dict[str, str],
        hardware_profile_payloads: dict[str, dict[str, Any]],
) -> None:
    yaml_path = tmp_path / "profile.yaml"
    yaml_path.write_text(hardware_profile_texts["hg9900.yaml"], encoding="utf-8")
    json_path = tmp_path / "profile.json"
    json_path.write_text(
        json.dumps(hardware_profile_payloads["hg9900.yaml"], default=str),
        encoding="utf-8",
    )

    yaml_document = load_profile_document(yaml_path)
    json_document = load_profile_document(json_path)
    _assert_values_close(json_document.config.model_dump(), yaml_document.config.model_dump())
    _assert_values_close(json_document.metadata.model_dump(), yaml_document.metadata.model_dump())
####


def test_stream_loader_accepts_complete_profile_documents(
        hardware_profile_payloads: dict[str, dict[str, Any]],
) -> None:
    document = hardware_profile_payloads["hg9900.yaml"].copy()
    document["model_name"] = "stream-test"
    document["sample_period_s"] = 0.01
    document["accelerometer"] = {"white_noise_density": 0.25}
    loaded = load_profile_stream(StringIO(json.dumps(document)))
    assert isclose(loaded.accelerometer.white_noise_density, 0.25)
####


def test_yaml_profile_preserves_provenance(hg9900_profile: LoadedProfile) -> None:
    profile = hg9900_profile
    assert profile.model_name == "HG9900"
    assert isclose(profile.sample_period_s, 1 / 300)
    assert profile.metadata.vendor == "Honeywell"
    assert profile.metadata.sources
    output_scale = profile.config.accelerometer.output_scale
    bias_correlation_time = profile.config.gyroscope.bias_correlation_time
    assert output_scale is not None
    assert bias_correlation_time is not None
    assert isclose(output_scale, 1048576.0)
    assert isclose(bias_correlation_time, 3600.0)
####


def test_temperature_vectors_are_retained(sbg_pulse_40_profile: LoadedProfile) -> None:
    profile = sbg_pulse_40_profile
    testing.assert_allclose(profile.config.accelerometer.thermal_bias_coefficient, (0.0005, 0.0005, 0.0005))
    testing.assert_allclose(profile.config.gyroscope.thermal_scale_factor_coefficient, (0.00003, 0.00003, 0.00003))
####


def test_all_reference_profiles_load(
        hardware_profile_paths: tuple[str, ...],
        hardware_profiles: dict[str, LoadedProfile],
) -> None:
    assert len(hardware_profile_paths) == 13
    profiles = list(hardware_profiles.values())
    assert {profile.model_name for profile in profiles} >= {"HG9900", "HG5700CA01", "HG1700AG61"}
####
