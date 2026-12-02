"""Parse completed Gemini interaction responses."""

import json
import re

from .general_proof_strategies import validate_response


class ResponseParseError(ValueError):
    pass


def extract_text(response):

    if not isinstance(response, dict):
        raise ResponseParseError("Invalid response type")

    status = response.get("status")

    if status != "completed":
        raise ResponseParseError(
            f"Response not completed: {status}"
        )

    # Support both observed and legacy response schemas.
    steps = response.get("steps")

    if steps is None:
        steps = response.get("outputs", [])

    if not isinstance(steps, list):
        raise ResponseParseError("Invalid response steps")

    texts = []

    for step in steps:

        if not isinstance(step, dict):
            continue

        if step.get("type") != "model_output":
            continue

        for content in step.get("content", []):

            if not isinstance(content, dict):
                continue

            if content.get("type") == "text":

                text = content.get("text", "")

                if isinstance(text, str):
                    texts.append(text)

    raw = "\n".join(texts).strip()

    if not raw:
        raise ResponseParseError(
            "Completed response contains no output text"
        )

    return raw


def parse_response(response):

    raw = extract_text(response)

    fenced = re.fullmatch(
        r"```(?:json)?\s*(.*?)\s*```",
        raw,
        flags=re.DOTALL | re.IGNORECASE
    )

    if fenced:
        raw = fenced.group(1).strip()

    try:
        proposal = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise ResponseParseError(
            f"Invalid JSON response: {exc}"
        ) from exc

    # Reject arbitrary Lean code and unknown strategies.
    validate_response(proposal)

    return proposal
