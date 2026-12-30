"""Decode JSON with line comments, block comments and trailing commas."""

import json

__all__ = ["loads"]


def loads(text: str) -> object:
    """Parse JSONC while preserving string contents and error positions.

    Replace comments and trailing commas with whitespace so adjacent tokens
    stay separate. Let the JSON decoder handle escapes and validate values.
    """
    decoder = json.JSONDecoder()
    chars = list(text)
    previous = -1
    comma = -1
    i = 0
    while i < len(text):
        if text[i] in " \t\r\n":
            i += 1
            continue
        ####
        if text.startswith(("//", "/*"), i):
            start = i
            if text[i + 1] == "/":
                while i < len(text) and text[i] not in "\r\n":
                    i += 1
                ####
            else:
                end = text.find("*/", i + 2)
                if end == -1:
                    raise json.JSONDecodeError("Unterminated block comment", text, start)
                ####
                i = end + 2
            ####
            for j in range(start, i):
                if chars[j] not in "\r\n":
                    chars[j] = " "
                ####
            ####
            continue
        ####
        if text[i] in "]}" and comma >= 0:
            chars[comma] = " "
        ####
        comma = i if text[i] == "," and previous >= 0 and text[previous] not in "[{,:" else -1
        if text[i] == '"':
            _, i = decoder.raw_decode(text, i)
        else:
            i += 1
        ####
        previous = i - 1
    ####
    return decoder.decode("".join(chars))
####
