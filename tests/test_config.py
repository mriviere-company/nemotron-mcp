"""Settings read from the environment."""

import pytest

from nemotron_mcp import config

NUMBERS = {
    "NEMOTRON_MCP_TIMEOUT": ("timeout", 900.0),
    "NEMOTRON_MCP_MAX_INPUT_CHARS": ("max_input_chars", 2_500_000),
    "NEMOTRON_MCP_MAX_RETURN_CHARS": ("max_return_chars", 12_000),
    "NEMOTRON_MCP_READ_LINE_LIMIT": ("read_line_limit", 400),
}


@pytest.mark.parametrize("variable", NUMBERS)
@pytest.mark.parametrize("value", ["0", "-5", "nan", "inf", "-inf", "many", "", " "])
def test_number_that_makes_no_sense_falls_back_to_the_default(monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    field, default = NUMBERS[variable]
    got = getattr(config.load(), field)
    assert got == default and type(got) is type(default)


@pytest.mark.parametrize("variable", NUMBERS)
def test_sensible_number_is_kept(monkeypatch, variable):
    monkeypatch.setenv(variable, " 120 ")
    field, default = NUMBERS[variable]
    got = getattr(config.load(), field)
    assert got == 120 and type(got) is type(default)


def test_timeout_may_have_a_fraction(monkeypatch):
    monkeypatch.setenv("NEMOTRON_MCP_TIMEOUT", "2.5")
    assert config.load().timeout == 2.5
