"""Small budget-controlled Gemini proof pilot."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from .formal_preconditions import FormalSpec
from .static_proof_search import search
from .proof_agent import refine
from .gemini_proof_agent import GeminiProposer
from .general_proof_strategies import (
    STRATEGIES,
    validate_response
)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--method",
        choices=["single", "self", "feedback"],
        required=True
    )

    parser.add_argument(
        "--rounds",
        type=int,
        choices=[1, 2, 3],
        default=1
    )

    parser.add_argument(
        "--budget",
        default="0.10"
    )

    parser.add_argument(
        "--paid",
        action="store_true"
    )

    args = parser.parse_args()

    if not args.paid:
        print("Paid API calls disabled.")
        print("Use --paid to explicitly enable them.")
        return

    if args.method == "single" and args.rounds != 1:
        parser.error("Single-shot requires one round")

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

    static = search(
        spec,
        extended=True
    )

    print("Static status:", static["status"])

    if static["status"] == "proved":
        print("Static proof succeeded. No API needed.")
        return

    run_id = datetime.now().strftime(
        "%Y%m%d-%H%M%S-%f"
    )

    folder = (
        Path("results/paid-proof-pilot")
        / f"{args.method}-{run_id}"
    )

    folder.mkdir(parents=True, exist_ok=False)

    proposer = GeminiProposer(
        output_dir=folder / "calls",
        max_calls=args.rounds,
        budget=args.budget,
        max_tokens=2048
    )

    report = {
        "case": spec.case,
        "fingerprint": spec.fingerprint,
        "method": args.method,
        "static": static,
        "max_calls": args.rounds,
        "budget_usd": args.budget,
        "strategies": list(STRATEGIES)
    }

    try:

        result = refine(
            spec,
            proposer=proposer,
            initial_attempts=(
                [] if args.method == "single"
                else static["attempts"]
            ),
            max_rounds=args.rounds,
            timeout=15,
            total_timeout=180,
            use_feedback=(
                args.method == "feedback"
            ),
            validator=validate_response
        )

        report["result"] = result

        print("=" * 60)
        print("Method:", args.method)
        print("Status:", result["status"])
        print("Proof:", result["proof"])

        for attempt in result["attempts"]:
            print(
                "Round:", attempt["round"],
                "Strategy:", attempt.get("strategy"),
                "Status:", attempt["status"]
            )

    except Exception as exc:

        report["error"] = str(exc)

        print("Pilot stopped:", exc)

    finally:

        report["api_calls"] = proposer.calls

        report["reserved_usd"] = str(
            proposer.reserved
        )

        (folder / "report.json").write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False
            )
        )

        print("API calls:", proposer.calls)
        print("Reserved USD:", proposer.reserved)
        print("Results:", folder)


if __name__ == "__main__":
    main()
