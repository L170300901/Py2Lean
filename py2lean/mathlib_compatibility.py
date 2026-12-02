"""Compare cached scalar models across Lean backends."""

import argparse
import hashlib
import json
import time

from collections import Counter
from fractions import Fraction

from .localize import ROOT, CONFIG
from .verify import INTERFACES, grid
from .symbolic_verification_v41 import (
    BASE,
    program_for,
    evaluate_model,
    load_expression,
    ModelLoadError,
)
from .mathlib_backend import run_lean


OUT = ROOT.parent / "results" / "mathlib-compatibility"


def rational(value):
    value = Fraction(value)

    return (
        f"({value.numerator} / "
        f"{value.denominator} : ℚ)"
    )


def mathlib_program(case, expr, expected):

    names = INTERFACES[case].parameters

    return (
        "import Mathlib\n"
        "set_option linter.unusedVariables false\n"
        f"def subject ({names} : ℚ) : ℚ := "
        f"{expr}\n"
        f"def required ({names} : ℚ) : ℚ := "
        f"{expected}\n"
    )


def evaluate_mathlib(program, rows):

    commands = []

    for row in rows:

        args = " ".join(
            rational(x) for x in row
        )

        commands.append(
            f'#eval s!"{{subject {args}}} '
            f'{{required {args}}}"'
        )

    result = run_lean(
        program + "\n".join(commands) + "\n"
    )

    if result["returncode"] != 0:
        raise ValueError(result["output"])

    values = []

    for line in result["stdout"].splitlines():

        line = line.strip()

        if line.startswith('"'):
            parts = json.loads(line).split()

            if len(parts) != 2:
                raise ValueError(
                    "Unexpected evaluation output"
                )

            values.append(
                tuple(map(Fraction, parts))
            )

    if len(values) != len(rows):
        raise ValueError(
            f"Expected {len(rows)} outputs, "
            f"received {len(values)}"
        )

    return values


def compare(case, expr, expected):

    rows = [tuple(r) for r in grid(case)]

    start = time.monotonic()

    std_values = evaluate_model(
        program_for(case, expr, expected),
        rows
    )

    std_seconds = time.monotonic() - start

    start = time.monotonic()

    mathlib_values = evaluate_mathlib(
        mathlib_program(case, expr, expected),
        rows
    )

    mathlib_seconds = time.monotonic() - start

    mismatches = []

    for row, std, mathlib in zip(
        rows, std_values, mathlib_values
    ):

        if std != mathlib:

            mismatches.append({
                "inputs": list(map(str, row)),
                "std": list(map(str, std)),
                "mathlib": list(map(str, mathlib))
            })

    return {
        "status": (
            "compatible"
            if not mismatches
            else "semantic_mismatch"
        ),
        "tested": len(rows),
        "matched": len(rows) - len(mismatches),
        "mismatches": mismatches,
        "std_seconds": round(std_seconds, 3),
        "mathlib_seconds": round(
            mathlib_seconds, 3
        )
    }


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--cases",
        nargs="+",
        choices=sorted(INTERFACES)
    )

    parser.add_argument(
        "--repeat",
        type=int,
        choices=[1, 2, 3]
    )

    args = parser.parse_args()

    plan = json.loads(
        (BASE / "plan.json").read_text()
    )

    scores = {
        r["id"]: r
        for r in json.loads(
            (BASE / "scores.json").read_text()
        )
    }

    rules_path = CONFIG / "public_rules.json"

    if digest(rules_path.read_bytes()) != (
        plan["frozen"][
            "localization/public_rules.json"
        ]
    ):
        raise ValueError(
            "Frozen requirements changed"
        )

    rules = json.loads(rules_path.read_text())

    jobs = [
        j for j in plan["jobs"]
        if j["method"] == "lean"
        and (
            not args.cases
            or j["case"] in args.cases
        )
        and (
            not args.repeat
            or j["repeat"] == args.repeat
        )
    ]

    jobs.sort(key=lambda j: j["id"])

    name = (
        "-".join(sorted(args.cases or ["all"]))
        + f"-r{args.repeat or 'all'}"
    )

    folder = OUT / name

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    records = []

    print("Jobs:", len(jobs))
    print("New API calls: 0")

    for job in jobs:

        try:

            source = ROOT / job["source"]

            if digest(source.read_bytes()) != (
                job["source_sha256"]
            ):
                raise ValueError(
                    "Frozen source changed"
                )

            expr, provenance = load_expression(
                job,
                source,
                scores
            )

            result = compare(
                job["case"],
                expr,
                rules[job["case"]]["expected"]
            )

            result.update(provenance)

        except ModelLoadError as exc:

            result = {
                "status": exc.status,
                "error": str(exc)
            }

        except Exception as exc:

            result = {
                "status": "error",
                "error": str(exc)[:3000]
            }

        result.update({
            "id": job["id"],
            "case": job["case"],
            "version": job["version"],
            "repeat": job["repeat"]
        })

        records.append(result)

        print(
            job["id"],
            result["status"],
            "Matched:",
            result.get("matched", 0),
            "/",
            result.get("tested", 0),
            flush=True
        )

        (folder / "report.json").write_text(
            json.dumps(
                records,
                indent=2,
                ensure_ascii=False
            )
        )

    summary = {
        "jobs": len(records),
        "status": dict(Counter(
            r["status"] for r in records
        )),
        "total_tested": sum(
            r.get("tested", 0)
            for r in records
        ),
        "total_matched": sum(
            r.get("matched", 0)
            for r in records
        ),
        "std_seconds": sum(
            r.get("std_seconds", 0)
            for r in records
        ),
        "mathlib_seconds": sum(
            r.get("mathlib_seconds", 0)
            for r in records
        ),
        "new_api_calls": 0
    }

    (folder / "summary.json").write_text(
        json.dumps(summary, indent=2)
    )

    print(json.dumps(summary, indent=2))
    print("Results:", folder)


if __name__ == "__main__":
    main()
