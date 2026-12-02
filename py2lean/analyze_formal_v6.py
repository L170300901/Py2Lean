"""Analyze formal diagnostic localization reports."""

import argparse
import json
from collections import Counter
from pathlib import Path


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--report",
        required=True
    )

    args = parser.parse_args()

    path = Path(args.report)
    records = json.loads(path.read_text())

    summary = {}
    details = []

    for version in ["buggy", "fixed"]:

        rows = [
            r for r in records
            if r.get("version") == version
        ]

        mapped = [
            r for r in rows
            if r.get("candidate_count", 0) > 0
        ]

        python_success = [
            r for r in rows
            if any(
                t.get("python_clears") is True
                for t in r.get("trials", [])
            )
        ]

        formal_success = [
            r for r in rows
            if any(
                t.get("python_clears") is True
                and t.get("compatible") is True
                and t.get("proof_status") == "proved"
                for t in r.get("trials", [])
            )
        ]

        summary[version] = {
            "jobs": len(rows),
            "statuses": dict(Counter(
                r.get("status", "unknown")
                for r in rows
            )),
            "mapped_jobs": len(mapped),
            "python_success_jobs": len(python_success),
            "formal_success_jobs": len(formal_success),
            "total_candidates": sum(
                r.get("candidate_count", 0)
                for r in rows
            ),
            "original_python_executions": sum(
                r.get("original_python_executions", 0)
                for r in rows
            ),
            "candidate_python_executions": sum(
                r.get("candidate_python_executions", 0)
                for r in rows
            )
        }

    print("=" * 80)
    print("SUMMARY")
    print(json.dumps(summary, indent=2))

    print("\n" + "=" * 80)
    print("PER-CASE ANALYSIS")

    print(
        f"{'Case':<6}"
        f"{'Version':<8}"
        f"{'Violations':>12}"
        f"{'Mapped':>9}"
        f"{'Python':>9}"
        f"{'Formal':>9}"
        f"  Status"
    )

    for r in sorted(
        records,
        key=lambda x: (
            x.get("case", ""),
            x.get("version", ""),
            x.get("repeat", 0)
        )
    ):

        trials = r.get("trials", [])

        python_ok = sum(
            t.get("python_clears") is True
            for t in trials
        )

        formal_ok = sum(
            t.get("python_clears") is True
            and t.get("compatible") is True
            and t.get("proof_status") == "proved"
            for t in trials
        )

        detail = {
            "id": r["id"],
            "case": r["case"],
            "version": r["version"],
            "status": r.get("status"),
            "violations": r.get("original_violations"),
            "mapped": r.get("candidate_count", 0),
            "python_success": python_ok,
            "formal_success": formal_ok,
            "baseline_ranking": r.get(
                "baseline_ranking"
            ),
            "python_edit_ranking": r.get(
                "python_edit_ranking"
            ),
            "formal_edit_ranking": r.get(
                "formal_edit_ranking"
            ),
            "error": r.get("error")
        }

        details.append(detail)

        print(
            f"{detail['case']:<6}"
            f"{detail['version']:<8}"
            f"{str(detail['violations']):>12}"
            f"{detail['mapped']:>9}"
            f"{python_ok:>9}"
            f"{formal_ok:>9}"
            f"  {detail['status']}"
        )

    print("\n" + "=" * 80)
    print("RANKING CHANGES")

    changes = []

    for d in details:

        baseline = d["baseline_ranking"]
        python_rank = d["python_edit_ranking"]
        formal_rank = d["formal_edit_ranking"]

        if not all(
            isinstance(x, list)
            for x in [
                baseline,
                python_rank,
                formal_rank
            ]
        ):
            continue

        if (
            baseline != python_rank
            or python_rank != formal_rank
        ):

            changes.append(d)

            print(d["id"])
            print("  Baseline:", baseline)
            print("  Python:  ", python_rank)
            print("  Formal:  ", formal_rank)

    print("Changed rankings:", len(changes))

    output = path.parent / "analysis.json"

    output.write_text(
        json.dumps(
            {
                "summary": summary,
                "details": details,
                "ranking_changes": changes
            },
            indent=2,
            ensure_ascii=False
        )
    )

    print("\nSaved:", output)
    print("New API calls: 0")


if __name__ == "__main__":
    main()
