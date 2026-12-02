import pytest

from py2lean.gemini_response_parser import (
    parse_response,
    ResponseParseError
)


def make_response(
    text,
    status="completed",
    key="steps"
):

    return {
        "status": status,
        key: [
            {
                "type": "thought",
                "content": [
                    {
                        "type": "text",
                        "text": "Ignore this thought"
                    }
                ]
            },
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "text",
                        "text": text
                    }
                ]
            }
        ]
    }


def test_steps_response():

    response = make_response(
        '{"strategy": "logical_arithmetic"}'
    )

    assert parse_response(response) == {
        "strategy": "logical_arithmetic"
    }


def test_legacy_outputs_response():

    response = make_response(
        '{"strategy": "simplify"}',
        key="outputs"
    )

    assert parse_response(response) == {
        "strategy": "simplify"
    }


def test_markdown_json():

    response = make_response(
        '```json\n'
        '{"strategy": "logical_arithmetic"}'
        '\n```'
    )

    assert parse_response(response) == {
        "strategy": "logical_arithmetic"
    }


def test_incomplete_response():

    response = make_response(
        '{"strategy":',
        status="incomplete"
    )

    with pytest.raises(ResponseParseError):
        parse_response(response)


def test_empty_response():

    with pytest.raises(ResponseParseError):
        parse_response(make_response(""))


def test_invalid_json():

    with pytest.raises(ResponseParseError):
        parse_response(
            make_response("not JSON")
        )


def test_unknown_strategy():

    with pytest.raises(ValueError):
        parse_response(
            make_response(
                '{"strategy": "sorry"}'
            )
        )


def test_arbitrary_code_rejected():

    with pytest.raises(ValueError):
        parse_response(
            make_response(
                '{"strategy": "simplify",'
                '"proof": "sorry"}'
            )
        )
