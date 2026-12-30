"""JSONC syntax is independent of the IMU profile schema."""

import json

import pytest

from imu_error_model import jsonc


def test_comments_and_commas_respect_quoted_text() -> None:
    value = 'escaped "quote", }, ] // https://host/ /* literal */ \\'
    encoded = json.dumps(value)
    text = '{' + encoded + ': [// note\r' + encoded + ', /* note */ ],\n}'
    assert jsonc.loads(text) == {value: [value]}
####


@pytest.mark.parametrize("text", ["[1/* note */2]", "[,]", "{,}", "[1,,]", "true /* unfinished"])
def test_invalid_jsonc_does_not_become_valid_json(text: str) -> None:
    with pytest.raises(json.JSONDecodeError):
        jsonc.loads(text)
    ####
####


def test_error_position_after_a_multiline_comment() -> None:
    text = '[1, /* line one\nline two */ ?]'
    with pytest.raises(json.JSONDecodeError) as error:
        jsonc.loads(text)
    ####
    assert error.value.pos == text.index("?")
####
