"""Regression tests for evidence gating, input isolation and spend reservations."""

from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from py2lean import localize as loc
from py2lean import replay_baseline, diagnostic_edits
from py2lean import localization_study as study


class LocalizationTests(unittest.TestCase):
    def test_prompt_builder_only_reads_public_inputs(self):
        public = {loc.CONFIG / "public_rules.json", loc.ROOT / "benchmark/public/M04.json"}
        original = Path.open

        def only_public(path, *args, **kwargs):
            self.assertIn(path, public)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", only_public):
            for method in study.METHODS:
                prompt = loc.prompt("M04", "candidate", method)
                self.assertIn("1  candidate", prompt)
                self.assertNotIn("revision", prompt)

    def test_original_witness_fixed_control_and_wrong_translation(self):
        original = loc.ROOT / "inputs/M04/source.py"
        fixed = loc.ROOT / "reference/M04/source.py"
        rule = loc.read_json(loc.CONFIG / "public_rules.json")["M04"]["expected"]
        answer = dict(lines=[3], expr="if start < 0 ∨ 1 < start then 0 else 1")
        result, proof = loc.localize("M04", original, answer)
        self.assertEqual(result["ranking"][0], 3)
        self.assertIn("theorem witness", proof)
        self.assertEqual(result["witness"]["inputs"], {"start": "0"})
        for path, status in ((fixed, "agreement_on_grid"), (original, "translation_mismatch")):
            result, proof = loc.localize("M04", path, dict(lines=[3], expr=rule))
            self.assertEqual(result["status"], status)
            self.assertEqual(result["ranking"], [])
            self.assertIsNone(proof)

    def test_budget_subset_is_paired_and_uncertain_call_is_never_resent(self):
        plan = study.make_plan(3, Decimal("1.1"))
        self.assertLessEqual(Decimal(plan["reserved_usd"]), Decimal("1.1"))
        self.assertEqual(len(plan["jobs"]), 12 * len(plan["cases"]))
        with self.assertRaises(ValueError):
            study.make_plan(3, Decimal("20.01"))
        job = plan["jobs"][0]
        with TemporaryDirectory() as tmp, patch.object(study, "STUDY", Path(tmp)):
            path = Path(tmp) / "calls" / (job["id"] + ".json")
            study.save_json(path, {"status": "reserved"})
            with patch.object(
                study.gemini, "google", side_effect=AssertionError("Unexpected duplicate call")
            ):
                study.run_one(job)

    def test_expansion_has_distinct_upstream_fixes_and_reuses_only_matching_receipts(self):
        plan = study.make_plan()
        prior = study.read_json(study.INITIAL_STUDY / "plan.json")
        manifest = loc.read_json(loc.ROOT / "manifest.json")
        cases = [case for case in manifest["cases"] if case["id"] in plan["cases"]]
        self.assertEqual(len(cases), len({case["pr"] for case in cases}))
        self.assertEqual(len(cases), len({case["snapshots"]["fixed"]["commit"] for case in cases}))
        reused = {j["id"] for j in plan["jobs"] if "initial_receipt_sha256" in j}
        self.assertEqual(reused, {j["id"] for j in prior["jobs"]})
        new = [j for j in plan["jobs"] if j["id"] not in reused]
        self.assertEqual(len(new), 12 * (len(cases) - len(prior["cases"])))
        job = next(j for j in plan["jobs"] if j["id"] in reused)
        with patch.object(study.gemini, "google", side_effect=AssertionError("Duplicate API call")):
            study.run_one(job)
        with self.assertRaisesRegex(ValueError, "Initial receipt changed"):
            study.receipt_path(dict(job, initial_receipt_sha256="invalid"))

    def test_coverage_baseline_replays_both_revisions_on_all_cases(self):
        manifest = loc.read_json(loc.ROOT / "manifest.json")
        for case in manifest["cases"]:
            if case["id"] not in manifest["active"]:
                continue
            for variant, snapshot in case["snapshots"].items():
                with self.subTest(case=case["id"], variant=variant):
                    result = replay_baseline.coverage_result(
                        case["id"], loc.ROOT / snapshot["file"], snapshot["excerpt_sha256"]
                    )
                    self.assertEqual(bool(result["violating_inputs"]), variant == "buggy")
                    self.assertEqual(bool(result["ranking"]), variant == "buggy")

    def test_diagnostic_edits_are_local_and_clear_the_linear_boundary(self):
        path = loc.ROOT / "inputs/M04/source.py"
        original = path.read_text()
        changes = list(diagnostic_edits.edits(original, 3))
        self.assertTrue(any("start_factor <= 0" in line for _, line in changes))
        for candidate, _ in changes:
            changed = [
                i for i, (a, b) in enumerate(zip(original.splitlines(), candidate.splitlines()), 1) if a != b
            ]
            self.assertEqual(changed, [3])
        report = diagnostic_edits.diagnose(
            {"jobs": [{"case": "M04", "version": "buggy", "source": "inputs/M04/source.py"}]},
            [{"case": "M04", "version": "buggy", "method": "lean", "ranking": [3]}],
        )
        self.assertEqual(report["cases_with_clearing_edit"], 1)
        self.assertEqual(path.read_text(), original)

    def test_summary_counts_distinct_cases_and_keeps_inconclusive_repeats_visible(self):
        plan = {"cases": ["A", "B"], "repetitions": 2}
        scenarios = [
            ("A", "python", [1, 2], ["no_alarm", "unresolved"]),
            ("A", "lean", [1, 1], ["agreement_on_grid", "agreement_on_grid"]),
            ("B", "python", [1, None], ["ranked", "unresolved"]),
            ("B", "lean", [1, None], ["unresolved", "translation_mismatch"]),
        ]
        rows = []
        for case, method, ranks, fixed_statuses in scenarios:
            for rep, (rank, fixed_status) in enumerate(zip(ranks, fixed_statuses), 1):
                common = dict(case=case, method=method, repeat=rep, usd=None, api_seconds=None)
                buggy_status = "witness_checked" if method == "lean" else "ranked"
                rows.append(
                    dict(
                        common,
                        version="buggy",
                        hit_rank=rank,
                        ranking=[10] if rank else [],
                        status=buggy_status if rank else "unresolved",
                    )
                )
                rows.append(
                    dict(
                        common,
                        version="fixed",
                        status=fixed_status,
                        ranking=[10] if fixed_status == "ranked" else [],
                    )
                )

        report = study.summarize_localization(plan, rows)
        self.assertEqual(report["distinct_bug_fix_pairs"], 2)
        baseline = report["case_metrics"]["python"]
        guided = report["case_metrics"]["lean"]
        self.assertEqual(baseline["buggy_cases_with_top_k_hit_every_repeat"], {"1": 0, "3": 1, "5": 1})
        self.assertEqual(guided["buggy_cases_with_top_k_hit_every_repeat"], {"1": 1, "3": 1, "5": 1})
        self.assertEqual(guided["buggy_cases_with_checked_witness_every_repeat"], 1)
        self.assertEqual(report["paired_case_top1"], {"improved": 1, "tied": 1, "worse": 0})
        self.assertEqual(
            baseline["fixed_case_outcomes"],
            {
                "false_alarm_observed": 1,
                "no_alarm_every_repeat": 0,
                "no_alarm_and_inconclusive_repeats": 1,
                "inconclusive_every_repeat": 0,
            },
        )
        self.assertEqual(
            guided["fixed_case_outcomes"],
            {
                "false_alarm_observed": 0,
                "no_alarm_every_repeat": 1,
                "no_alarm_and_inconclusive_repeats": 0,
                "inconclusive_every_repeat": 1,
            },
        )
        self.assertEqual(
            report["repeat_metrics"]["python"]["fixed_repeat_outcomes"],
            {"false_alarm": 1, "no_alarm": 1, "inconclusive": 2},
        )
        with self.assertRaises(ValueError):
            study.summarize_localization(plan, rows[:-1])
        with self.assertRaises(ValueError):
            study.summarize_localization(plan, rows + [rows[-1]])

    def test_bad_rank_and_unsupported_expression_are_rejected(self):
        with self.assertRaises(ValueError):
            loc.parse_answer('{"lines":[3,3]}', "a\nb\nc")
        with self.assertRaises(ValueError):
            loc.definition("M01", "subject", "by decide")
