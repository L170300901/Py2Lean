"""Offline diagnostic: rank lines using Python replay and Ochiai coverage alone."""

import ast
from fractions import Fraction
import math
import re

if __package__:
    from .localize import CONFIG, INTERFACES, ROOT, execution, read_json
else:
    from localize import CONFIG, INTERFACES, ROOT, execution, read_json


def executable_rule(case):
    """Translate the restricted, checked-in requirement to Python over Fractions."""
    text = read_json(CONFIG / "public_rules.json")[case]["expected"]
    conditional = re.fullmatch(r"if (.+) then (.+) else (.+)", text)
    if conditional:
        test, yes, no = conditional.groups()
        text = f"({yes}) if ({test}) else ({no})"
    text = re.sub(r"(?<![<>=!])=(?!=)", "==", text)
    text = text.replace("∧", " and ").replace("∨", " or ").replace("≤", "<=").replace("≥", ">=")
    names = INTERFACES[case].parameters.split()
    tree = ast.parse(text, mode="eval")
    allowed = (
        ast.Expression,
        ast.Load,
        ast.Name,
        ast.Constant,
        ast.IfExp,
        ast.UnaryOp,
        ast.USub,
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Compare,
        ast.Lt,
        ast.Gt,
        ast.Eq,
        ast.LtE,
        ast.GtE,
        ast.BoolOp,
        ast.And,
        ast.Or,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed) or (isinstance(node, ast.Name) and node.id not in names):
            raise ValueError(f"Unsupported public requirement node {type(node).__name__}")
        if isinstance(node, ast.Constant) and type(node.value) is not int:
            raise ValueError("Expected an integer literal")
    code = compile(tree, "<frozen public requirement>", "eval")

    def observe(row):
        return Fraction(eval(code, {"__builtins__": {}}, dict(zip(names, map(Fraction, row)))))

    return observe


def coverage_result(case, path, digest):
    requirement = executable_rule(case)
    rows = execution(case, path, digest)
    counts = {}
    failed = 0
    for inputs, observed, lines in rows:
        violates = observed != requirement(inputs)
        failed += violates
        for line in lines:
            nbad, total = counts.get(line, (0, 0))
            counts[line] = (nbad + violates, total + 1)
    scores = {line: bad / math.sqrt(failed * total) for line, (bad, total) in counts.items() if bad}
    ranking = sorted(scores, key=lambda line: (-scores[line], line))[:5]
    return dict(tested=len(rows), violating_inputs=failed, ranking=ranking)


def replay_scores(plan, labels):
    result = {}
    for job in plan["jobs"]:
        case = job["case"]
        version = job["version"]
        pair = result.setdefault(case, {})
        if version in pair:
            continue
        row = coverage_result(case, ROOT / job["source"], job["source_sha256"])
        if version == "buggy":
            row["hit_rank"] = next(
                (i for i, n in enumerate(row["ranking"], 1) if n in labels[case]["lines"]), None
            )
        pair[version] = row
    return dict(
        cases=result,
        distinct_fixes=len(result),
        top_k={
            str(k): sum(0 < (pair["buggy"]["hit_rank"] or 100) <= k for pair in result.values())
            for k in (1, 3, 5)
        },
        fixed_alarms=sum(bool(pair["fixed"]["ranking"]) for pair in result.values()),
    )
