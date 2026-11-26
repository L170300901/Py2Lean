"""Budgeted paired PyTorch localization experiment. Estimate before model calls."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import fcntl
import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError, URLError

if __package__:
    from .diagnostic_edits import diagnose
    from .replay_baseline import replay_scores
    from . import gemini
    from .localize import CONFIG, ROOT, PRELUDE, definition, localize, parse_answer, prompt, read_json
    from .pytorch_sources import RESULTS_ROOT, save_bytes, save_json, sha256
else:
    from diagnostic_edits import diagnose
    from replay_baseline import replay_scores
    import gemini
    from localize import CONFIG, ROOT, PRELUDE, definition, localize, parse_answer, prompt, read_json
    from pytorch_sources import RESULTS_ROOT, save_bytes, save_json, sha256

INITIAL_STUDY = RESULTS_ROOT / "localization-v1"
STUDY = RESULTS_ROOT / "localization-v2"
LIMIT = Decimal("20")
OUTPUT_LIMIT = 2048
METHODS = ("python", "lean")


def make_plan(repetitions=3, budget=LIMIT):
    if not 0 < budget <= LIMIT or not 1 <= repetitions <= 3:
        raise ValueError("Budget must be in (0,20] and repetitions in [1,3]")
    cases = read_json(ROOT / "manifest.json")
    initial = read_json(INITIAL_STUDY / "plan.json")
    if (initial["model"], initial["max_output_tokens"], initial["thinking_level"]) != (gemini.MODEL, OUTPUT_LIMIT, "low"):
        raise ValueError("The initial cohort used different generation settings")
    prior_jobs = {j["id"]: j for j in initial["jobs"]}
    jobs = []
    selected = []
    reserved = Decimal(0)
    for case in (c for c in cases["cases"] if c["id"] in cases["active"]):
        batch = []
        for version, snapshot in case["snapshots"].items():
            path = ROOT / snapshot["file"]
            source = path.read_bytes()
            if sha256(source) != snapshot["excerpt_sha256"]:
                raise ValueError("Unexpected source revision")
            for method in METHODS:
                message = prompt(case["id"], source.decode(), method)
                # A byte per input token plus framing margin; reserve twice the
                # configured generation ceiling for billed output and thinking.
                ceiling = (
                    (len(message.encode()) + 1024) * gemini.INPUT + 2 * OUTPUT_LIMIT * gemini.OUTPUT
                ) / 1_000_000
                for rep in range(1, repetitions + 1):
                    name = f"{case['id']}-{version}-{method}-{rep}"
                    batch.append(
                        dict(
                            id=name,
                            case=case["id"],
                            version=version,
                            method=method,
                            repeat=rep,
                            source=snapshot["file"],
                            source_sha256=sha256(source),
                            prompt_sha256=sha256(message.encode()),
                            reserve_usd=str(ceiling),
                        )
                    )
        for job in batch:
            prior = prior_jobs.get(job["id"])
            if prior is None:
                continue
            if prior != job:
                raise ValueError(f"Job differs from initial cohort: {job['id']}")
            receipt = INITIAL_STUDY / "calls" / (job["id"] + ".json")
            data = receipt.read_bytes()
            call = json.loads(data)
            if (call["id"] != job["id"] or call.get("model") != gemini.MODEL
                    or sha256(call["prompt"].encode()) != job["prompt_sha256"]
                    or call.get("usd") is None or call["usd"] != gemini.estimate_usd(call["usage"])):
                raise ValueError(f"Could not reconcile initial receipt: {job['id']}")
            job["initial_receipt_sha256"] = sha256(data)
        cost = sum(Decimal(j["reserve_usd"]) for j in batch)
        if reserved + cost > budget:
            break
        jobs.extend(batch)
        reserved += cost
        selected.append(case["id"])
    if not jobs:
        raise ValueError("Budget cannot fit a complete paired case")
    random.Random(90210).shuffle(jobs)
    frozen_files = [CONFIG / name for name in ("public_rules.json", "line_labels.json")]
    frozen_files += [ROOT / name for name in ("localize.py", "verify.py", "replay.py", "extended_replay.py", "numerical_replay.py")]
    return dict(
        model=gemini.MODEL,
        max_output_tokens=OUTPUT_LIMIT,
        thinking_level="low",
        repetitions=repetitions,
        cases=selected,
        budget_usd=str(budget),
        reserved_usd=str(reserved),
        standard_usd_per_million=dict(
            input=str(gemini.INPUT), output=str(gemini.OUTPUT), cached=str(gemini.CACHED)
        ),
        pricing=gemini.PRICING,
        frozen={str(p.relative_to(ROOT)): sha256(p.read_bytes()) for p in frozen_files},
        jobs=jobs,
    )


def receipt_path(job):
    name = job["id"] + ".json"
    if "initial_receipt_sha256" in job:
        path = INITIAL_STUDY / "calls" / name
        if sha256(path.read_bytes()) != job["initial_receipt_sha256"]:
            raise ValueError(f"Initial receipt changed: {name}")
        return path
    return STUDY / "calls" / name


def run_one(job):
    path = receipt_path(job)
    if path.exists():
        return  # An interrupted or uncertain request already owns its reservation.
    message = prompt(job["case"], (ROOT / job["source"]).read_text(), job["method"])
    if sha256(message.encode()) != job["prompt_sha256"]:
        raise ValueError("Prompt changed after preflight")
    record = dict(id=job["id"], status="reserved", usd=None, prompt=message)
    save_json(path, record)
    start = time.monotonic()
    try:
        response = gemini.google(
            "interactions",
            dict(
                model=gemini.MODEL,
                input=message,
                store=False,
                generation_config=dict(max_output_tokens=OUTPUT_LIMIT, thinking_level="low"),
            ),
        )
        usage = response.get("usage", {})
        answer = "\n".join(
            part["text"]
            for step in response.get("steps", [])
            if step["type"] == "model_output"
            for part in step.get("content", [])
            if part["type"] == "text"
        )
        record.update(
            status=response["status"],
            answer=answer,
            usage=usage,
            model=response.get("model"),
            usd=gemini.estimate_usd(usage),
        )
    except HTTPError as exc:
        record.update(status="http_error", http_code=exc.code)
    except (TimeoutError, OSError, URLError) as exc:
        record.update(status="network_error", error_type=type(exc).__name__)
    finally:
        record["seconds"] = round(time.monotonic() - start, 3)
        save_json(path, record)
    print(job["id"], record["status"], record["usd"], flush=True)
    if record["usd"] is not None and Decimal(record["usd"]) > Decimal(job["reserve_usd"]):
        raise RuntimeError("Receipt exceeded per-request reserve; stop further submissions")


def run(plan):
    STUDY.mkdir(parents=True, exist_ok=True)
    with (STUDY / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = STUDY / "plan.json"
        if path.exists() and read_json(path) != plan:
            raise ValueError("Stored experiment differs from requested plan")
        save_json(path, plan)
        with ThreadPoolExecutor(max_workers=4) as pool:
            # Small waves bound outstanding charges. Stop before issuing the next wave on error.
            pending = [j for j in plan["jobs"] if not receipt_path(j).exists()]
            for i in range(0, len(pending), 4):
                wave = pending[i : i + 4]
                list(pool.map(run_one, wave))
                failures = [j["id"] for j in wave
                            if read_json(receipt_path(j))["status"] in ("network_error", "http_error")]
                if failures:
                    raise RuntimeError(f"Stopped after API errors in {failures}. See the saved receipts.")


def summarize_localization(plan, results):
    """Count each bug/fix pair once. Keep repeat outcomes available for audit."""
    repeats = plan["repetitions"]
    expected_ids = list(range(1, repeats + 1))
    by_case = {case: {} for case in plan["cases"]}
    case_metrics = {}
    repeat_metrics = {}
    diagnostic_fields = ("proposed_hit_rank", "coverage_only_hit_rank", "hit_rank")
    diagnostic_top1 = dict.fromkeys(diagnostic_fields, 0)

    for method in METHODS:
        arm = [r for r in results if r["method"] == method]
        for case, methods in by_case.items():
            buggy = [r for r in arm if r["case"] == case and r["version"] == "buggy"]
            fixed = [r for r in arm if r["case"] == case and r["version"] == "fixed"]
            for group in (buggy, fixed):
                if sorted(r["repeat"] for r in group) != expected_ids:
                    raise ValueError(
                        f"Expected one score per planned repeat for each revision of {case}/{method}"
                    )

            alarms = sum(bool(r["ranking"]) for r in fixed)
            no_alarms = sum(
                r["status"] in ("no_alarm", "agreement_on_grid") and not r["ranking"] for r in fixed
            )
            if alarms:
                fixed_outcome = "false_alarm_observed"
            elif no_alarms == repeats:
                fixed_outcome = "no_alarm_every_repeat"
            elif no_alarms:
                fixed_outcome = "no_alarm_and_inconclusive_repeats"
            else:
                fixed_outcome = "inconclusive_every_repeat"

            methods[method] = dict(
                buggy_repeats_with_top_k_hit={
                    str(k): sum(r["hit_rank"] in range(1, k + 1) for r in buggy) for k in (1, 3, 5)
                },
                fixed_repeat_outcomes=dict(
                    false_alarm=alarms, no_alarm=no_alarms, inconclusive=repeats - alarms - no_alarms
                ),
                fixed_case_outcome=fixed_outcome,
            )
            if method == "lean":
                methods[method]["buggy_repeats_with_checked_witness"] = sum(
                    r["status"] == "witness_checked" for r in buggy
                )
                for field in diagnostic_fields:
                    diagnostic_top1[field] += all(r.get(field) == 1 for r in buggy)

        cases = [methods[method] for methods in by_case.values()]
        fixed_outcomes = Counter(c["fixed_case_outcome"] for c in cases)
        case_metrics[method] = dict(
            buggy_cases_with_top_k_hit_every_repeat={
                str(k): sum(c["buggy_repeats_with_top_k_hit"][str(k)] == repeats for c in cases)
                for k in (1, 3, 5)
            },
            fixed_case_outcomes={
                key: fixed_outcomes[key]
                for key in (
                    "false_alarm_observed",
                    "no_alarm_every_repeat",
                    "no_alarm_and_inconclusive_repeats",
                    "inconclusive_every_repeat",
                )
            },
        )
        if method == "lean":
            case_metrics[method]["buggy_cases_with_checked_witness_every_repeat"] = sum(
                c["buggy_repeats_with_checked_witness"] == repeats for c in cases
            )
        durations = [r["api_seconds"] for r in arm if r["api_seconds"] is not None]
        repeat_metrics[method] = dict(
            buggy_repeats=len(cases) * repeats,
            fixed_repeats=len(cases) * repeats,
            buggy_repeats_with_top_k_hit={
                str(k): sum(c["buggy_repeats_with_top_k_hit"][str(k)] for c in cases) for k in (1, 3, 5)
            },
            buggy_inconclusive_repeats=sum(
                r["version"] == "buggy" and r["status"] in ("unresolved", "translation_mismatch") for r in arm
            ),
            fixed_repeat_outcomes={
                key: sum(c["fixed_repeat_outcomes"][key] for c in cases)
                for key in ("false_alarm", "no_alarm", "inconclusive")
            },
            median_api_seconds=statistics.median(durations) if durations else None,
            usd=str(sum(Decimal(r["usd"] or 0) for r in arm)),
        )

    paired = Counter()
    for methods in by_case.values():
        python_hit = methods["python"]["buggy_repeats_with_top_k_hit"]["1"] == repeats
        lean_hit = methods["lean"]["buggy_repeats_with_top_k_hit"]["1"] == repeats
        if python_hit == lean_hit:
            paired["tied"] += 1
        elif lean_hit:
            paired["improved"] += 1
        else:
            paired["worse"] += 1
    return dict(
        distinct_bug_fix_pairs=len(by_case),
        case_scoring_rule=(
            "Count a bug as a Top-k hit only if every planned repeat ranks a labeled line within the first k. "
            "An inconclusive repeat counts as a miss."
        ),
        fixed_case_rule=(
            "Any alarm flags the fixed case. Otherwise report whether every repeat returned no alarm, "
            "some returned no alarm and others were inconclusive, or every repeat was inconclusive."
        ),
        case_metrics=case_metrics,
        paired_case_top1={key: paired[key] for key in ("improved", "tied", "worse")},
        diagnostic_lean_arm_cases_top1_every_repeat=diagnostic_top1,
        by_case=by_case,
        repeat_metrics=repeat_metrics,
    )


def score(plan):
    for name, digest in plan["frozen"].items():
        if sha256((ROOT / name).read_bytes()) != digest:
            raise ValueError(f"Frozen file changed: {name}")
    cases = read_json(CONFIG / "line_labels.json")
    results = []
    confirmed = upper = Decimal(0)
    tokens = Counter()
    for j in plan["jobs"]:
        path = receipt_path(j)
        call = read_json(path) if path.exists() else {}
        if call and call.get("id") != j["id"]:
            raise ValueError(f"Receipt ID differs from planned job: {j['id']}")
        usd = call.get("usd")
        tokens.update({k: v for k, v in call.get("usage", {}).items() if type(v) is int})
        if usd is not None:
            confirmed += Decimal(usd)
        if call:
            upper += Decimal(usd if usd is not None else j["reserve_usd"])
        target = ROOT / j["source"]
        if sha256(target.read_bytes()) != j["source_sha256"]:
            raise ValueError("Source changed after preflight")
        result = dict(
            id=j["id"],
            case=j["case"],
            version=j["version"],
            method=j["method"],
            repeat=j["repeat"],
            status="unresolved",
            ranking=[],
            usd=usd,
            api_seconds=call.get("seconds"),
            call_status=call.get("status", "not_attempted"),
        )
        before = time.monotonic()
        if call.get("status") == "completed":
            try:
                if sha256(call["prompt"].encode()) != j["prompt_sha256"]:
                    raise ValueError("Stored prompt differs from frozen plan")
                answer = parse_answer(call["answer"], target.read_text())
                result["proposed"] = answer["lines"]
                if j["method"] == "python":
                    result.update(status="ranked" if answer["lines"] else "no_alarm", ranking=answer["lines"])
                else:
                    evidence, proof = localize(j["case"], target, answer)
                    result.update(evidence)
                    if proof:
                        outfile = STUDY / "proofs" / (j["id"] + ".lean")
                        save_bytes(outfile, proof.encode())
                        result["proof"] = str(outfile.relative_to(STUDY))
                        result["lean_file"] = result["proof"]
                    else:
                        outfile = STUDY / "models" / (j["id"] + ".lean")
                        model = PRELUDE + definition(j["case"], "subject", answer["expr"])
                        save_bytes(outfile, model.encode())
                        result["lean_file"] = str(outfile.relative_to(STUDY))
            except (ValueError, OSError, TypeError, subprocess.TimeoutExpired) as exc:
                result.update(status="unresolved", ranking=[], detail=str(exc)[:800])
        result["grading_seconds"] = round(time.monotonic() - before, 3)
        if j["version"] == "buggy":
            label = cases[j["case"]]
            if label["source_sha256"] != j["source_sha256"]:
                raise ValueError("Line labels refer to a different revision")

            def hit(lines):
                return next((i for i, n in enumerate(lines, 1) if n in label["lines"]), None)

            result["hit_rank"] = hit(result["ranking"])
            result["proposed_hit_rank"] = hit(result.get("proposed", []))
            if "coverage_scores" in result:
                spectrum = result["coverage_scores"]
                result["coverage_only_hit_rank"] = hit(sorted(spectrum, key=lambda n: (-spectrum[n], n))[:5])
        results.append(result)
    report = dict(
        **summarize_localization(plan, results),
        call_status_counts=dict(Counter(r["call_status"] for r in results)),
        usage=dict(tokens),
        python_coverage_only=replay_scores(plan, cases),
        cases=plan["cases"],
        repetitions=plan["repetitions"],
        planned_requests=len(results),
        reconciled_receipts=sum(r["usd"] is not None for r in results),
        receipt_usd=str(confirmed),
        upper_including_unknown_usd=str(upper),
    )
    reused = {j["id"] for j in plan["jobs"] if "initial_receipt_sha256" in j}
    if "numerical_replay.py" in plan["frozen"]:
        report["case_metrics"]["lean"]["buggy_cases_with_any_checked_witness"] = sum(
            methods["lean"]["buggy_repeats_with_checked_witness"] > 0
            for methods in report["by_case"].values()
        )
        report["initial_cohort_receipts"] = len(reused)
        report["initial_cohort_usd"] = str(sum(Decimal(r["usd"]) for r in results if r["id"] in reused))
        report["new_cohort_receipt_usd"] = str(confirmed - Decimal(report["initial_cohort_usd"]))
    diagnostic_edits = diagnose(plan, results)
    save_json(STUDY / "diagnostic_edits.json", diagnostic_edits)
    report["edit_diagnostic"] = {k: v for k, v in diagnostic_edits.items() if k != "cases"}
    save_json(STUDY / "scores.json", results)
    save_json(STUDY / "summary.json", report)
    return report


def score_initial():
    """Recheck the archived cohort in isolation with its original frozen modules and rules."""
    plan = read_json(INITIAL_STUDY / "plan.json")
    with TemporaryDirectory() as work:
        package = Path(work) / "py2lean"
        package.mkdir()
        for module in ROOT.glob("*.py"):
            shutil.copyfile(module, package / module.name)
        for name, digest in plan["frozen"].items():
            archived = INITIAL_STUDY / "frozen" / name
            source = archived if archived.exists() else ROOT / name
            if sha256(source.read_bytes()) != digest:
                raise ValueError(f"Cannot reconstruct frozen initial study file: {name}")
            target = package / name
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source, target)
        for name in ("inputs", "reference"):
            (package / name).symlink_to(ROOT / name, target_is_directory=True)
        # The child scores a temporary study. It can read the original receipts,
        # while generated scores, diagnostic edits and proofs stay in the scratch directory.
        output = Path(work) / "results" / STUDY.name
        output.mkdir(parents=True)
        shutil.copyfile(INITIAL_STUDY / "plan.json", output / "plan.json")
        (output / "calls").symlink_to(INITIAL_STUDY / "calls", target_is_directory=True)
        subprocess.run([sys.executable, "-m", "py2lean.localization_study", "score"], cwd=work, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("estimate", "run", "score"))
    parser.add_argument("--budget", type=Decimal, default=LIMIT)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--initial", action="store_true", help="recheck the original ten-case score offline")
    args = parser.parse_args()
    if args.initial:
        if args.action != "score":
            parser.error("--initial is only available for offline scoring")
        score_initial()
        return
    if args.action == "score":
        print(json.dumps(score(read_json(STUDY / "plan.json")), indent=2))
        return
    plan = make_plan(args.repetitions, args.budget)
    print(
        json.dumps(
            dict(
                cases=plan["cases"],
                requests=len(plan["jobs"]),
                reserve_usd=plan["reserved_usd"],
                initial_receipts=sum("initial_receipt_sha256" in j for j in plan["jobs"]),
                new_request_reserve_usd=str(sum(Decimal(j["reserve_usd"]) for j in plan["jobs"]
                                                if "initial_receipt_sha256" not in j)),
                max_budget=plan["budget_usd"],
            )
        ),
        flush=True,
    )
    if args.action == "run":
        run(plan)


if __name__ == "__main__":
    main()
