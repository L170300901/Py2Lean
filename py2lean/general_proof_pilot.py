"""Evaluate generalized proof strategies without API calls."""

import json
from pathlib import Path

from .formal_preconditions import FormalSpec
from .mathlib_backend import check_proof
from .general_proof_strategies import STRATEGIES


def main():

    specs = [
        FormalSpec(
            case="identity",
            parameters=("x",),
            subject="x + 0",
            required="x"
        ),

        FormalSpec(
            case="conditional",
            parameters=("x",),
            subject="x",
            required="if x < 0 then -x else x",
            precondition="0 ≤ x"
        ),

        FormalSpec(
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
        ),

        FormalSpec(
            case="buggy",
            parameters=("x",),
            subject="x",
            required="if x < 0 then -x else x"
        )
    ]

    records = []

    for spec in specs:

        print("=" * 60)
        print("Case:", spec.case)

        for name, proof in STRATEGIES.items():

            result = check_proof(
                spec.program(proof.strip()),
                "correctness",
                timeout=15
            )

            record = {
                "case": spec.case,
                "strategy": name,
                "fingerprint": spec.fingerprint,
                "proved": result["proved"],
                "status": result["status"],
                "seconds": result["seconds"],
                "output": result["output"],
                "axioms": result["axioms"]
            }

            records.append(record)

            print(
                name,
                result["status"],
                result["seconds"],
                flush=True
            )

    folder = Path("results/general-proof-pilot")
    folder.mkdir(parents=True, exist_ok=True)

    (folder / "report.json").write_text(
        json.dumps(
            records,
            indent=2,
            ensure_ascii=False
        )
    )

    print("\n" + "=" * 60)
    print("SUMMARY")

    for spec in specs:

        successes = [
            r["strategy"]
            for r in records
            if r["case"] == spec.case
            and r["proved"]
        ]

        print(spec.case, ":", successes)

    print("New API calls: 0")
    print("Results:", folder)


if __name__ == "__main__":
    main()
