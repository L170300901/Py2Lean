
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCORES_PATH = ROOT / "results/localization-v2/scores.json"
LABELS_PATH = ROOT / "py2lean/localization/line_labels.json"
OUTPUT_DIR = ROOT / "results/ranking-ablation"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def hit_rank(ranking, correct_lines):
    return next(
        (i for i, line in enumerate(ranking, 1)
         if line in correct_lines),
        None
    )


def main():
    scores = load_json(SCORES_PATH)
    labels = load_json(LABELS_PATH)

    failures = []

    for row in scores:
        if row["version"] != "buggy":
            continue

        if row["method"] != "lean":
            continue

        case = row["case"]
        correct = set(labels[case]["lines"])

        proposed = row.get("proposed", [])
        ranking = row.get("ranking", [])

        coverage = {
            int(line): float(score)
            for line, score in row.get(
                "coverage_scores", {}
            ).items()
        }

        initial_rank = hit_rank(proposed, correct)
        final_rank = hit_rank(ranking, correct)

        if final_rank == 1:
            continue

        if row["status"] != "witness_checked":
            cause = "Unresolved or verification failure"

        elif correct.isdisjoint(coverage) and initial_rank:
            cause = "Correct candidate excluded by coverage"

        elif initial_rank == 1:
            cause = "Ranking degradation"

        elif initial_rank is not None:
            cause = "Incorrect initial LLM ranking"

        else:
            cause = "Correct line not proposed by LLM"

        result = {
            "case": case,
            "repeat": row["repeat"],
            "status": row["status"],
            "call_status": row.get("call_status"),
            "correct_lines": sorted(correct),
            "initial_ranking": proposed,
            "final_ranking": ranking,
            "initial_hit_rank": initial_rank,
            "final_hit_rank": final_rank,
            "coverage_scores": coverage,
            "cause": cause,
        }

        failures.append(result)

        print("=" * 60)
        print(f"Case: {case}, Repeat: {row['repeat']}")
        print(f"Correct lines: {sorted(correct)}")
        print(f"Initial ranking: {proposed}")
        print(f"Final ranking: {ranking}")
        print(f"Coverage scores: {coverage}")
        print(f"Status: {row['status']}")
        print(f"Cause: {cause}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output = OUTPUT_DIR / "failures.json"

    output.write_text(
        json.dumps(failures, indent=2),
        encoding="utf-8"
    )

    print("=" * 60)
    print(f"Total failed repeats: {len(failures)}")
    print(f"Saved to: {output}")


if __name__ == "__main__":
    main()
