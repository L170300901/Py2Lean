"""Verify a proposed translation, replay its witnesses and rank executed Python lines."""
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from fractions import Fraction
from functools import lru_cache

if __package__:
    from .verify import ROOT, INTERFACES, grid, implementation, lean, pilot_function, rat, ScalarInterface
else:
    from verify import ROOT, INTERFACES, grid, implementation, lean, pilot_function, rat, ScalarInterface

CONFIG = ROOT / "localization"
PRELUDE = "import Std.Internal.Rat\nopen Std.Internal (Rat)\nset_option linter.unusedVariables false\n"


def read_json(path):
    return json.loads(path.read_text())


def prompt(case, source, method):
    material = read_json(ROOT / "benchmark/public" / f"{case}.json")
    rule = read_json(CONFIG / "public_rules.json")[case]
    names = INTERFACES[case].parameters
    numbered = "\n".join(f"{n}  {line}" for n, line in enumerate(source.splitlines(), 1))
    common = ("Assess whether this PyTorch excerpt meets the frozen requirement on the specified domain. "
              "It may already be correct. Return JSON. 'lines' is an ordered list of up to five distinct "
              "original line numbers most likely responsible for a violation, or [] if none. For an omitted "
              "check, use the next executed statement as insertion anchor. 'reason' is a short explanation. ")
    task = ("Also return 'expr', a single Lean 4 expression for the OBSERVED behavior of the provided "
            "code on this scope, retaining any errors. The frozen expected expression is separate. Use "
            "only the named Rat inputs, integers, arithmetic, comparisons, ∧, ∨ and if/then/else. "
            "Use 1/1000000 for 1e-6. No definitions, tactics, casts or Markdown. "
            if method == "lean" else "Read the supplied Python directly to produce your ranking. ")
    return (common + task + f"\nInputs in order: {names}\nScope: {material['scope']}\n"
            f"Requirement: {rule['description']}\nExpected scalar observation: {rule['expected']}\n"
            f"API description:\n{material['api_documentation']}\nNumbered Python:\n{numbered}")


def parse_answer(text, source):
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
    answer = json.loads(text)
    if not isinstance(answer, dict) or not isinstance(answer.get("lines"), list):
        raise ValueError("Missing JSON line ranking")
    lines = answer["lines"]
    if (len(lines) > 5 or any(type(n) is not int or n < 1 or n > len(source.splitlines()) for n in lines)
            or len(set(lines)) != len(lines)):
        raise ValueError("Invalid line ranking")
    return answer


def definition(case, name, expr):
    if not isinstance(expr, str) or len(expr) > 1500:
        raise ValueError("Missing or oversized scalar expression")
    interface = ScalarInterface(name, INTERFACES[case].parameters)
    # Only a scalar expression enters Lean. A candidate cannot add commands or proofs.
    expr = " ".join(expr.split())
    if any(s in expr for s in ("--", "/-", ":=", ":")) or re.search(r"\b(let|Rat)\b", expr):
        raise ValueError("Unsupported scalar expression")
    return implementation(interface.signature + " " + expr, interface)


@lru_cache(maxsize=32)
def execution(case, source_path, source_hash):
    if hashlib.sha256(source_path.read_bytes()).hexdigest() != source_hash:
        raise ValueError("Unexpected source revision")
    run = pilot_function(case, source_path)
    rows = []
    for row in grid(case):
        active = set()

        def trace(frame, event, arg):
            if frame.f_code.co_filename != str(source_path):
                return None
            if event in ("call", "line"):
                active.add(frame.f_lineno)
            return trace

        previous = sys.gettrace()
        try:
            sys.settrace(trace)
            actual = Fraction(run(row))
        finally:
            sys.settrace(previous)
        rows.append((tuple(row), actual, active))
    return rows


@lru_cache(maxsize=128)
def verification(case, source_path, source_hash, expr, expected):
    rows = execution(case, source_path, source_hash)
    program = PRELUDE + definition(case, "subject", expr) + definition(case, "required", expected)
    args = [" ".join(rat(x) for x in row) for row, _, _ in rows]
    commands = [f'#eval s!"{{subject {a}}} {{required {a}}}"' for a in args]
    values = [tuple(map(Fraction, json.loads(s).split())) for s in lean(program + "\n".join(commands)).splitlines()
              if s.startswith('"')]
    if len(values) != len(rows):
        raise ValueError("Incomplete Lean evaluation")
    matches = sum(model == observed for (model, _), (_, observed, _) in zip(values, rows))
    record = dict(tested=len(rows), matching_python=matches)
    if matches != len(rows):
        return dict(record, status="translation_mismatch"), None
    failures = [i for i, (model, spec) in enumerate(values) if model != spec]
    if not failures:
        return dict(record, status="agreement_on_grid"), None
    i = failures[0]
    proof = program + (f"theorem witness : subject {args[i]} = {rat(rows[i][1])} ∧ "
                       f"subject {args[i]} ≠ required {args[i]} := by decide\n")
    lean(proof)
    # Ochiai over executed source lines. Include function entry for parameter-binding defects.
    coverage = {}
    for j, (_, _, lines) in enumerate(rows):
        for line in lines:
            counts = coverage.setdefault(line, [0, 0])
            counts[0] += int(j in failures)
            counts[1] += 1
    suspiciousness = {line: bad / math.sqrt(len(failures) * total)
                      for line, (bad, total) in coverage.items() if bad}
    return dict(record, status="witness_checked", violating_inputs=len(failures),
                witness=dict(inputs=dict(zip(INTERFACES[case].parameters.split(), map(str, rows[i][0]))),
                             python=str(rows[i][1]), expected=str(values[i][1]), executed=sorted(rows[i][2])),
                coverage_scores=suspiciousness), proof


def localize(case, source_path, answer):
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    expected = read_json(CONFIG / "public_rules.json")[case]["expected"]
    expr = answer.get("expr")
    if not isinstance(expr, str):
        raise ValueError("Missing Lean expression")
    result, proof = verification(case, source_path, source_hash, expr, expected)
    ranking = []
    if result["status"] == "witness_checked":
        base = {line: 0.5 / rank for rank, line in enumerate(answer["lines"], 1)}
        scores = result["coverage_scores"]
        ranking = sorted(scores, key=lambda line: (-(scores[line] + base.get(line, 0)), line))[:5]
    return dict(result, ranking=ranking, proposed=answer["lines"]), proof
