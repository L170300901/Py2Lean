"""Test bounded source edits at a predicted line against the frozen public requirement."""

import ast
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from .localize import ROOT
    from .replay_baseline import executable_rule
    from .verify import grid, pilot_function
else:
    from localize import ROOT
    from replay_baseline import executable_rule
    from verify import grid, pilot_function


def replacements(node):
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        opposite = {ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">"}.get(type(node.ops[0]))
        if opposite:
            yield f"({ast.unparse(node.left)} {opposite} {ast.unparse(node.comparators[0])})"
    if isinstance(node, ast.BoolOp) and len(node.values) == 2:
        for child in node.values:
            yield "(" + ast.unparse(child) + ")"
    if isinstance(node, ast.Constant) and type(node.value) in (int, float) and node.value == 0:
        yield "0" if type(node.value) is float else "0.0"


def edits(source, line_number):
    lines = source.splitlines(keepends=True)
    for node in ast.walk(ast.parse(source)):
        if getattr(node, "lineno", -1) != line_number or node.end_lineno != line_number:
            continue
        # AST source offsets are UTF-8 byte offsets.
        raw = lines[line_number - 1].encode()
        for substitute in replacements(node):
            replacement = (raw[: node.col_offset] + substitute.encode() + raw[node.end_col_offset :]).decode()
            changed = lines.copy()
            changed[line_number - 1] = replacement
            yield "".join(changed), replacement.rstrip()


def diagnose(plan, scores):
    results = {}
    original_paths = {job["case"]: ROOT / job["source"] for job in plan["jobs"] if job["version"] == "buggy"}
    for case, path in sorted(original_paths.items()):
        top = sorted(
            {
                r["ranking"][0]
                for r in scores
                if r["case"] == case and r["version"] == "buggy" and r["method"] == "lean" and r["ranking"]
            }
        )
        source = path.read_text()
        rows = list(grid(case))
        rule = executable_rule(case)
        expected = [rule(row) for row in rows]
        run_original = pilot_function(case, path)
        original_ok = [Fraction(run_original(row)) == wanted for row, wanted in zip(rows, expected)]
        trials = []
        with TemporaryDirectory() as scratch:
            for number in top:
                for changed, replacement in edits(source, number):
                    variant = Path(scratch) / f"candidate{len(trials)}.py"
                    variant.write_text(changed)
                    run = pilot_function(case, variant)
                    trial = dict(line=number, before=source.splitlines()[number - 1], after=replacement)
                    try:
                        ok = [Fraction(run(row)) == wanted for row, wanted in zip(rows, expected)]
                    except (ValueError, RuntimeError, TypeError, KeyError, ArithmeticError) as exc:
                        trial.update(status="replay_error", error=type(exc).__name__)
                    else:
                        trial.update(
                            status="clears_grid" if all(ok) else "remaining_violations",
                            repaired=sum(y and not x for x, y in zip(original_ok, ok)),
                            regressed=sum(x and not y for x, y in zip(original_ok, ok)),
                        )
                    trials.append(trial)
        results[case] = dict(
            top_lines=top, inputs=len(rows), original_violations=original_ok.count(False), trials=trials
        )
    return dict(
        cases=results,
        cases_with_candidates=sum(bool(v["trials"]) for v in results.values()),
        cases_with_clearing_edit=sum(
            any(t["status"] == "clears_grid" for t in v["trials"]) for v in results.values()
        ),
    )
