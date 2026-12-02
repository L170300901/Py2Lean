
"""Offline ablation of exception-aware fault ranking."""

import argparse
import hashlib
import json
from pathlib import Path

from .exception_replay import collect_exceptions

from .ranking_ablation import (
    evaluate,
    rerank,
    original_ranker,
    original_lean_ranker,
    write_csv
)


ROOT = Path(__file__).resolve().parent.parent

BASE = ROOT / "results/localization-v2"

OUTPUT = ROOT / "results/exception-ablation"

LABELS = ROOT / "py2lean/localization/line_labels.json"

ALPHA = 0.75

BETAS = [
    0.0,
    0.1,
    0.25,
    0.5,
    0.75,
    1.0,
    1.5,
    2.0
]


def load_json(path):
    return json.loads(path.read_text())


def exception_ranker(row, evidence, beta):

    # Preserve the original Lean verification gate.
    if row["status"] != "witness_checked":
        return [], set()

    if beta == 0:
        return rerank(row, ALPHA, True)

    coverage = {
        int(line): float(score)
        for line, score in
        row.get("coverage_scores", {}).items()
    }

    proposed = row.get("proposed", [])

    bonus = {
        line: ALPHA / rank
        for rank, line in enumerate(proposed, 1)
    }

    key = (row["case"], row["version"])

    exception_scores = evidence.get(
        key, {}
    ).get("exception_scores", {})

    # Keep the existing candidate union.
    candidates = set(coverage) | set(proposed)

    scores = {
        line: (
            coverage.get(line, 0.0)
            + bonus.get(line, 0.0)
            + beta * exception_scores.get(line, 0.0)
        )
        for line in candidates
    }

    ranking = sorted(
        candidates,
        key=lambda line: (
            -scores[line],
            line
        )
    )[:5]

    return ranking, candidates


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--cases",
        nargs="+",
        default=None
    )

    args = parser.parse_args()

    scores = load_json(BASE / "scores.json")
    labels = load_json(LABELS)
    plan = load_json(BASE / "plan.json")

    if args.cases:
        scores = [
            row for row in scores
            if row["case"] in args.cases
        ]

    python_rows = [
        row for row in scores
        if row["method"] == "python"
    ]

    lean_rows = [
        row for row in scores
        if row["method"] == "lean"
    ]

    if not python_rows or not lean_rows:
        raise ValueError("No matching evaluation rows")

    sources = {
        (job["case"], job["version"]):
        ROOT / "py2lean" / job["source"]
        for job in plan["jobs"]
    }

    evidence = {}
    errors = {}

    print("Collecting exception evidence...")

    for row in lean_rows:

        if row["status"] != "witness_checked":
            continue

        key = (row["case"], row["version"])

        if key in evidence or key in errors:
            continue

        try:
            source = sources[key].resolve()

            digest = hashlib.sha256(
                source.read_bytes()
            ).hexdigest()

            result = collect_exceptions(
                row["case"],
                str(source),
                digest
            )

            evidence[key] = result

            print(
                key,
                "Failed:", result["failed"],
                "Exceptions:",
                result["exception_scores"]
            )

        except Exception as exc:

            errors[key] = {
                "type": type(exc).__name__,
                "message": str(exc)
            }

            print(
                "Replay unavailable:",
                key,
                errors[key]
            )

    results = []
    all_details = []

    def add(rows, ranker, name):

        result, details = evaluate(
            rows,
            labels,
            ranker,
            name
        )

        results.append(result)
        all_details.extend(details)

    add(
        python_rows,
        original_ranker,
        "Gemini Only"
    )

    add(
        lean_rows,
        original_lean_ranker,
        "Original Proposed"
    )

    add(
        lean_rows,
        lambda row: rerank(row, ALPHA, True),
        "Improved Ranking"
    )

    # Verify that beta=0 reproduces the baseline.
    for row in lean_rows:

        baseline, candidates = rerank(
            row, ALPHA, True
        )

        reconstructed, new_candidates = (
            exception_ranker(row, evidence, 0.0)
        )

        assert reconstructed == baseline
        assert new_candidates == candidates

    print("Baseline reproduction: PASSED")

    for beta in BETAS:

        add(
            lean_rows,
            lambda row, b=beta: exception_ranker(
                row,
                evidence,
                b
            ),
            f"Exception / beta={beta:g}"
        )

    folder = OUTPUT

    if args.cases:
        folder = OUTPUT / "_".join(
            sorted(args.cases)
        )

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    write_csv(
        folder / "comparison.csv",
        results
    )

    write_csv(
        folder / "per_case.csv",
        all_details
    )

    (folder / "summary.json").write_text(
        json.dumps(results, indent=2)
    )

    (folder / "exception_evidence.json").write_text(
        json.dumps({
            f"{case}-{version}": result
            for (case, version), result
            in evidence.items()
        }, indent=2)
    )

    (folder / "replay_errors.json").write_text(
        json.dumps({
            f"{case}-{version}": error
            for (case, version), error
            in errors.items()
        }, indent=2)
    )

    print("\n" + "=" * 95)

    print(
        f"{'Method':<28}"
        f"{'Top-1':>9}"
        f"{'Top-3':>9}"
        f"{'Top-5':>9}"
        f"{'MRR@5':>10}"
        f"{'Recall':>10}"
        f"{'Alarms':>8}"
    )

    print("-" * 95)

    for result in results:

        print(
            f"{result['method']:<28}"
            f"{result['case_top1']:>8.1f}%"
            f"{result['case_top3']:>8.1f}%"
            f"{result['case_top5']:>8.1f}%"
            f"{result['mrr_at_5']:>10.3f}"
            f"{result['candidate_recall']:>9.1f}%"
            f"{result['fixed_alarm_cases']:>8}"
        )

    print("=" * 95)

    print("Replay errors:", len(errors))
    print("Results saved to:", folder)


if __name__ == "__main__":
    main()
