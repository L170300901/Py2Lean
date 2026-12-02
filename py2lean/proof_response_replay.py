"""Replay previously saved Gemini proof responses."""

import json
from pathlib import Path

from .formal_preconditions import FormalSpec
from .gemini_response_parser import parse_response
from .general_proof_strategies import validate_response
from .mathlib_backend import check_proof


def main():

    spec = FormalSpec(
        case="M04-fixed",
        parameters=("start",),
        subject=(
            "if 1 < start ∨ start ≤ 0 "
            "then 0 else 1"
        ),
        required=(
            "if 0 < start ∧ start ≤ 1 "
            "then 1 else 0"
        ),
        precondition="True"
    )

    root = Path("results/paid-proof-pilot")
    records = []

    for path in sorted(
        root.glob("*/calls/call-*.json")
    ):

        receipt = json.loads(path.read_text())

        response = receipt.get("response", {})

        report_path = path.parent.parent / "report.json"

        record = {
            "source": str(path),
            "method": None,
            "api_status": response.get("status"),
            "fingerprint": spec.fingerprint,
            "new_api_calls": 0
        }

        print("=" * 60)
        print("Run:", path.parent.parent.name)
        print("API status:", response.get("status"))

        try:

            original_report = json.loads(
                report_path.read_text()
            )

            record["method"] = original_report.get("method")

            if (
                original_report.get("fingerprint")
                != spec.fingerprint
            ):
                raise RuntimeError(
                    "Specification fingerprint mismatch"
                )

            proposal = parse_response(response)

            validated = validate_response(proposal)

            record["strategy"] = validated["strategy"]

            result = check_proof(
                spec.program(validated["proof"]),
                "correctness",
                timeout=15
            )

            record["status"] = result["status"]
            record["proved"] = result["proved"]
            record["proof"] = validated["proof"]
            record["axioms"] = result["axioms"]
            record["seconds"] = result["seconds"]
            record["output"] = result["output"]

            print("Strategy:", record["strategy"])
            print("Proved:", record["proved"])
            print("Status:", record["status"])
            print("Seconds:", record["seconds"])
            print("Axioms:", record["axioms"])

        except Exception as exc:

            record["status"] = (
                "generation_incomplete"
                if response.get("status") == "incomplete"
                else "replay_error"
            )

            record["proved"] = False
            record["error"] = str(exc)

            print("Status:", record["status"])
            print("Error:", exc)

        records.append(record)

    folder = Path("results/proof-response-replay")

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    (folder / "report.json").write_text(
        json.dumps(
            records,
            indent=2,
            ensure_ascii=False
        )
    )

    print("=" * 60)
    print("Replayed:", len(records))
    print("Proved:", sum(
        r["proved"] for r in records
    ))
    print("New API calls: 0")
    print("Results:", folder)


if __name__ == "__main__":
    main()
