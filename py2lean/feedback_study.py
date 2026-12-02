
"""Cached first-stage, matched second-call pilot."""

import argparse
import hashlib
import json
from pathlib import Path
from decimal import Decimal
from urllib.error import HTTPError

from . import gemini
from .localize import ROOT, prompt, parse_answer
from .ranking_ablation import rerank


BASE = ROOT.parent / "results/localization-v2"
OUT = ROOT.parent / "results/feedback-pilot"

FREE_MODEL = "gemini-3.8-flash"
PAID_MODEL = gemini.MODEL


def load(p):
    return json.loads(p.read_text())


def save(p, x):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, indent=2))


def message(job, row, arm):
    path = ROOT / job["source"]

    if hashlib.sha256(path.read_bytes()).hexdigest() != job["source_sha256"]:
        raise ValueError("Source hash mismatch")

    source = path.read_text()

    text = prompt(job["case"], source, "python")

    text += (
        "\nReassess the initial ranking independently. "
        "Identify the root cause, not merely a downstream symptom. "
        "Return JSON with lines and reason. Initial ranking: "
        + json.dumps(row.get("proposed", []))
    )

    if arm != "self":
        text += "\nObserved evidence: " + json.dumps({
            k: row[k]
            for k in (
                "witness",
                "coverage_scores",
                "tested",
                "violating_inputs"
            )
            if k in row
        })

    if arm == "lean":
        text += (
            "\nChecked scalar translation and counterexample theorem:\n"
            + (BASE / row["proof"]).read_text()
        )

        text += (
            "\nThe theorem verifies a violation of the scalar model, "
            "not the causal source line. Use it with the Python evidence."
        )

    return source, text


def main():

    p = argparse.ArgumentParser()

    p.add_argument(
        "--cases",
        nargs="+",
        default=["M14", "M15"]
    )

    p.add_argument(
        "--model",
        choices=[FREE_MODEL, PAID_MODEL],
        default=FREE_MODEL
    )

    p.add_argument(
        "--run",
        action="store_true"
    )

    p.add_argument(
        "--budget",
        type=Decimal,
        default=Decimal("3")
    )

    p.add_argument(
        "--limit",
        type=int,
        default=None
    )

    a = p.parse_args()

    if a.limit is not None and a.limit < 1:
        p.error("--limit must be positive")

    free_test = a.model == FREE_MODEL

    output_dir = OUT / a.model

    print("Model:", a.model)
    print("Mode:", "Free-tier testing" if free_test else "Paid")
    print("Output:", output_dir)

    jobs = {
        j["id"]: j
        for j in load(BASE / "plan.json")["jobs"]
    }

    rows = [
        r
        for r in load(BASE / "scores.json")
        if r["case"] in a.cases
        and r["method"] == "lean"
    ]

    tasks = []

    for r in rows:

        if r["status"] != "witness_checked":
            continue

        for arm in ("self", "python", "lean"):

            source, msg = message(
                jobs[r["id"]],
                r,
                arm
            )

            path = output_dir / (
                r["id"] + "-" + arm + ".json"
            )

            reserve = (
                (len(msg.encode()) + 1024) * gemini.INPUT
                + 4096 * gemini.OUTPUT
            ) / 1000000

            tasks.append(
                (r, arm, source, msg, path, reserve)
            )

    total = sum(
        (t[-1] for t in tasks),
        Decimal(0)
    )

    print("Matched second calls:", len(tasks))

    if free_test:
        print("Expected cost on Free Tier: $0")
        print("Verify that billing is not enabled.")
    else:
        print("Conservative reserve USD:", total)

    if not a.run:
        return

    if not free_test and total > a.budget:
        raise SystemExit(
            "Reserve exceeds budget; no calls submitted"
        )

    gemini.api_key()

    submitted = 0

    for r, arm, source, msg, path, reserve in tasks:

        if path.exists():

            cached = load(path)

            if (
                cached.get("prompt") != msg
                or cached.get("model") != a.model
            ):
                raise ValueError(
                    "Cached request mismatch: " + str(path)
                )

            if (
                cached.get("status") == "completed"
                and isinstance(cached.get("lines"), list)
                and "error" not in cached
                and (free_test or cached.get("usd") is not None)
            ):
                print("Cached:", path.name)
                continue

            raise SystemExit(
                "Inspect failed receipt before retrying: "
                + str(path)
            )

        if a.limit is not None and submitted >= a.limit:
            print("Call limit reached.")
            return

        rec = {
            "id": r["id"],
            "arm": arm,
            "model": a.model,
            "prompt": msg,
            "status": "reserved"
        }

        save(path, rec)

        try:

            submitted += 1

            response = gemini.google(
                "interactions",
                {
                    "model": a.model,
                    "input": msg,
                    "store": False,
                    "generation_config": {
                        "max_output_tokens": 2048,
                        "thinking_level": "low"
                    }
                }
            )

            usage = response.get("usage", {})

            rec["status"] = response.get(
                "status",
                "unknown"
            )

            rec["usage"] = usage
            rec["response_model"] = response.get("model")
            rec["interaction_id"] = response.get("id")

            if free_test:
                # Conditional estimate, not a billing receipt.
                rec["usd"] = None
                rec["expected_free_tier_usd"] = "0"
            else:
                rec["usd"] = gemini.estimate_usd(usage)

            text = "\n".join(
                part["text"]
                for step in response.get("steps", [])
                if step["type"] == "model_output"
                for part in step.get("content", [])
                if part["type"] == "text"
            )

            rec["answer"] = text

            if rec["status"] == "completed":
                rec["lines"] = parse_answer(
                    text,
                    source
                )["lines"]

        except HTTPError as e:

            rec["status"] = "failed"
            rec["error"] = "HTTPError"
            rec["http_code"] = e.code
            rec["error_message"] = (
                e.read()
                .decode("utf-8", errors="replace")
            )

            save(path, rec)

            print("HTTP error:", e.code)
            print(rec["error_message"])

            raise SystemExit(
                "API request failed; inspect receipt."
            )

        except Exception as e:

            rec["status"] = "failed"
            rec["error"] = type(e).__name__

            save(path, rec)

            raise SystemExit(
                "Request failed: " + type(e).__name__
            )

        save(path, rec)

        print(
            r["id"],
            arm,
            rec["status"],
            rec.get("lines"),
            "Free-tier test" if free_test else rec.get("usd"),
            flush=True
        )

        if rec["status"] != "completed":
            raise SystemExit(
                "Incomplete response; inspect receipt."
            )

        if not free_test:
            if (
                rec.get("usd") is None
                or Decimal(rec["usd"]) > reserve
            ):
                raise SystemExit(
                    "Unknown or excessive cost; "
                    "inspect receipt before continuing"
                )

    labels = load(
        ROOT / "localization/line_labels.json"
    )

    results = []

    for r in rows:

        base, _ = rerank(r, 0.75, True)
        for arm in (
            "original_union",
            "self",
            "python",
            "lean"
        ):

            ranking = base

            if (
                arm != "original_union"
                and r["status"] == "witness_checked"
            ):

                rec = load(
                    output_dir
                    / (r["id"] + "-" + arm + ".json")
                )

                if rec.get("lines"):

                    ranking, _ = rerank(
                        dict(r, proposed=rec["lines"]),
                        0.75,
                        True
                    )

            correct = set(
                labels[r["case"]]["lines"]
            )

            hit = (
                next(
                    (
                        i
                        for i, n in enumerate(ranking, 1)
                        if n in correct
                    ),
                    None
                )
                if r["version"] == "buggy"
                else None
            )

            results.append({
                "id": r["id"],
                "model": a.model,
                "arm": arm,
                "version": r["version"],
                "ranking": ranking,
                "hit_rank": hit
            })

    save(
        output_dir / "pilot_results.json",
        results
    )

    for arm in (
        "original_union",
        "self",
        "python",
        "lean"
    ):

        group = [
            r for r in results
            if r["arm"] == arm
            and r["version"] == "buggy"
        ]

        print(
            arm,
            "Top1",
            sum(r["hit_rank"] == 1 for r in group),
            "/",
            len(group)
        )


if __name__ == "__main__":
    main()