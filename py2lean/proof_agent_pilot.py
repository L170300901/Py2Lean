"""Offline integration pilot for proof refinement."""

import json
from pathlib import Path

from .formal_preconditions import FormalSpec
from .static_proof_search import search
from .proof_agent import refine


def mock_proposer(context):

    feedback = context["feedback"]
    used = set(context["used_strategies"])

    if (
        "linarith failed" in feedback
        and "interval_cases" not in used
    ):
        return {"strategy": "interval_cases"}

    for strategy in [
        "simplify",
        "linear_arithmetic",
        "propositional_cases"
    ]:
        if strategy not in used:
            return {"strategy": strategy}

    return {"strategy": "simplify"}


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
        )
    )

    static = search(
        spec,
        extended=True
    )

    print("Static status:", static["status"])
    print("Static attempts:", len(static["attempts"]))

    records = []

    if static["status"] == "proved":
        print("Static proof already succeeded")
        return

    for feedback in [False, True]:

        result = refine(
            spec,
            proposer=mock_proposer,
            initial_attempts=static["attempts"],
            max_rounds=3,
            use_feedback=feedback
        )

        result["method"] = (
            "mock_with_feedback"
            if feedback
            else "mock_without_feedback"
        )

        records.append(result)

        print("=" * 60)
        print("Method:", result["method"])
        print("Status:", result["status"])
        print("Attempts:", len(result["attempts"]))
        print("Seconds:", result["seconds"])
        print("Proof:", result["proof"])

        for attempt in result["attempts"]:
            print(
                "Round:", attempt["round"],
                "Strategy:", attempt.get("strategy"),
                "Status:", attempt["status"]
            )

    folder = Path("results/proof-agent-pilot")
    folder.mkdir(parents=True, exist_ok=True)

    report = {
        "static": static,
        "agent_results": records,
        "mode": "mock",
        "new_api_calls": 0
    }

    (folder / "report.json").write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        )
    )

    print("Results:", folder)
    print("New API calls: 0")


if __name__ == "__main__":
    main()
