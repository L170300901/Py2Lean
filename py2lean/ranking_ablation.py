
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCORES_PATH = ROOT / "results/localization-v2/scores.json"
LABELS_PATH = ROOT / "py2lean/localization/line_labels.json"
OUTPUT_DIR = ROOT / "results/ranking-ablation"

WEIGHTS = [
    0.0, 0.1, 0.25, 0.5, 0.75,
    1.0, 1.25, 1.5, 2.0, 3.0, 5.0
]


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def hit_rank(ranking, correct):
    return next(
        (i for i, line in enumerate(ranking, 1)
         if line in correct),
        None
    )


def rerank(row, weight, use_union):
    # Preserve the original verification gate.
    if row["status"] != "witness_checked":
        return [], set()

    coverage = {
        int(line): float(score)
        for line, score in row.get(
            "coverage_scores", {}
        ).items()
    }

    proposed = row.get("proposed", [])

    bonus = {
        line: weight / rank
        for rank, line in enumerate(proposed, 1)
    }

    candidates = set(coverage)

    if use_union:
        candidates.update(proposed)

    ranking = sorted(
        candidates,
        key=lambda line: (
            -(coverage.get(line, 0)
              + bonus.get(line, 0)),
            line
        )
    )[:5]

    return ranking, candidates


def evaluate(rows, labels, ranker, name):
    by_case = defaultdict(list)
    fixed_cases = defaultdict(list)

    details = []
    ranks = []
    candidate_hits = []

    for row in rows:
        ranking, candidates = ranker(row)
        case = row["case"]

        if row["version"] == "fixed":
            fixed_cases[case].append(bool(ranking))
            continue

        correct = set(labels[case]["lines"])
        rank = hit_rank(ranking, correct)

        ranks.append(rank)
        by_case[case].append(rank)

        candidate_hit = bool(correct & candidates)
        candidate_hits.append(candidate_hit)

        details.append({
            "method": name,
            "case": case,
            "repeat": row["repeat"],
            "ranking": str(ranking),
            "correct_lines": str(sorted(correct)),
            "hit_rank": rank,
            "candidate_hit": candidate_hit,
        })

    result = {
        "method": name,
        "cases": len(by_case),
        "repeats": len(ranks),
    }

    for k in (1, 3, 5):
        case_hits = sum(
            all(r is not None and r <= k for r in rs)
            for rs in by_case.values()
        )

        repeat_hits = sum(
            r is not None and r <= k for r in ranks
        )

        result[f"case_top{k}"] = (
            100 * case_hits / len(by_case)
        )

        result[f"repeat_top{k}"] = (
            100 * repeat_hits / len(ranks)
        )

    result["mrr_at_5"] = sum(
        1 / r if r else 0
        for r in ranks
    ) / len(ranks)

    result["candidate_recall"] = (
        100 * sum(candidate_hits) / len(candidate_hits)
    )

    result["fixed_alarm_cases"] = sum(
        any(alarms)
        for alarms in fixed_cases.values()
    )

    return result, details


def write_csv(path, rows):
    with path.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)


def original_ranker(row):
    ranking = row.get("ranking", [])
    return ranking, set(ranking)


def original_lean_ranker(row):
    candidates = {
        int(line)
        for line in row.get("coverage_scores", {})
    }
    return row.get("ranking", []), candidates


def main():
    scores = load_json(SCORES_PATH)
    labels = load_json(LABELS_PATH)

    python_rows = [
        r for r in scores if r["method"] == "python"
    ]

    lean_rows = [
        r for r in scores if r["method"] == "lean"
    ]

    results = []
    all_details = []

    def add(rows, ranker, name):
        result, details = evaluate(
            rows, labels, ranker, name
        )
        results.append(result)
        all_details.extend(details)

    # Existing baselines.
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

    # Check that the original ranking is reproducible.
    for row in lean_rows:
        if row["status"] == "witness_checked":
            reconstructed, _ = rerank(
                row, 0.5, False
            )

            assert reconstructed == row["ranking"], (
                f"Ranking mismatch: {row['id']}"
            )

    print("Original ranking reproduction: PASSED")

    # Full factorial ranking ablation.
    for use_union in (False, True):
        for weight in WEIGHTS:
            mode = "Union" if use_union else "Coverage"

            name = f"{mode} / bonus={weight:g}"

            add(
                lean_rows,
                lambda row, w=weight, u=use_union:
                    rerank(row, w, u),
                name
            )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    write_csv(
        OUTPUT_DIR / "comparison.csv",
        results
    )

    write_csv(
        OUTPUT_DIR / "per_case.csv",
        all_details
    )

    (OUTPUT_DIR / "summary.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8"
    )

    print("-" * 90)
    print(
        f"{'Method':<28}"
        f"{'Top-1':>9}"
        f"{'Top-3':>9}"
        f"{'Top-5':>9}"
        f"{'MRR@5':>9}"
        f"{'Recall':>9}"
        f"{'Alarms':>8}"
    )
    print("-" * 90)

    for r in results:
        print(
            f"{r['method']:<28}"
            f"{r['case_top1']:>8.1f}%"
            f"{r['case_top3']:>8.1f}%"
            f"{r['case_top5']:>8.1f}%"
            f"{r['mrr_at_5']:>9.3f}"
            f"{r['candidate_recall']:>8.1f}%"
            f"{r['fixed_alarm_cases']:>8}"
        )

    print("-" * 90)
    print(f"Results saved to: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
