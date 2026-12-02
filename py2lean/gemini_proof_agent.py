"""Budget-limited Gemini proof strategy proposer."""

import json
from decimal import Decimal
from pathlib import Path

from . import gemini
from .general_proof_strategies import STRATEGIES
from .gemini_response_parser import parse_response


class GeminiProposer:

    def __init__(
        self,
        output_dir,
        max_calls=3,
        budget="0.15",
        max_tokens=2048
    ):

        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        if list(self.output_dir.glob("call-*.json")):
            raise RuntimeError(
                "Existing receipts found. Use a new run directory."
            )

        self.max_calls = max_calls
        self.budget = Decimal(str(budget))
        self.max_tokens = max_tokens

        self.calls = 0
        self.reserved = Decimal("0")
        self.actual_cost = Decimal("0")

    def build_prompt(self, context):

        return (
            "Select a Lean proof strategy for the fixed "
            "formal specification below.\n"
            "Do not modify the specification.\n"
            "Return exactly one JSON object with a "
            "single field named strategy.\n"
            "Do not return Lean source code.\n"
            "Avoid previously attempted strategies.\n\n"

            "AVAILABLE STRATEGIES:\n"
            + json.dumps(
                dict(STRATEGIES),
                ensure_ascii=False,
                indent=2
            )

            + "\n\nVERIFICATION CONTEXT:\n"
            + json.dumps(
                context,
                ensure_ascii=False,
                indent=2
            )
        )

    def __call__(self, context):

        if self.calls >= self.max_calls:
            raise RuntimeError("API call limit reached")

        prompt = self.build_prompt(context)

        reserve = (
            Decimal(len(prompt.encode("utf-8")) + 1024)
            * Decimal(str(gemini.INPUT))
            + Decimal(self.max_tokens + 2048)
            * Decimal(str(gemini.OUTPUT))
        ) / Decimal("1000000")

        if self.reserved + reserve > self.budget:
            raise RuntimeError("API budget limit reached")

        self.calls += 1
        self.reserved += reserve

        path = (
            self.output_dir
            / f"call-{self.calls:03d}.json"
        )

        receipt = {
            "call": self.calls,
            "status": "reserved",
            "reserved_usd": str(reserve),
            "prompt": prompt
        }

        path.write_text(
            json.dumps(receipt, indent=2, ensure_ascii=False)
        )

        try:

            response = gemini.google(
                "interactions",
                {
                    "model": gemini.MODEL,
                    "input": prompt,
                    "store": False,
                    "generation_config": {
                        "max_output_tokens": self.max_tokens,
                        "thinking_level": "low"
                    }
                }
            )

            receipt["response"] = response

            proposal = parse_response(response)

            receipt["status"] = "completed"
            receipt["proposal"] = proposal

            return proposal

        except Exception as exc:

            receipt["status"] = "failed"
            receipt["error"] = str(exc)

            raise

        finally:

            path.write_text(
                json.dumps(
                    receipt,
                    indent=2,
                    ensure_ascii=False
                )
            )
