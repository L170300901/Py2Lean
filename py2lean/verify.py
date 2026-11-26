"""Verify a generated pilot implementation against a separately specified contract."""
import argparse
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import re
from runpy import run_path
import subprocess
from typing import List, Optional

if __package__:
    from . import numerical_replay
    from .extended_replay import PARAMETERS, extended_function, inputs
    from .replay import ROOT, TinyGraph
else:
    import numerical_replay
    from extended_replay import PARAMETERS, extended_function, inputs
    from replay import ROOT, TinyGraph


@dataclass(frozen=True)
class ScalarInterface:
    function: str
    parameters: str

    @property
    def signature(self):
        return f"def {self.function} ({self.parameters} : Rat) : Rat :="


INTERFACES = {
    **{k: ScalarInterface(name, params) for k, (name, params, _) in numerical_replay.CASES.items()},
    **{k: ScalarInterface(*v) for k, v in PARAMETERS.items()},
    "M01": ScalarInterface("singleTensorSgd", "p g lr weight_decay"),
    "M02": ScalarInterface("rreluBackward", "g noise lo hi"),
    "M03": ScalarInterface("addmmSymbolic", "bias a0 a1 b0 b1 beta alpha"),
}

# Handwritten rules for reproducing the original pilot experiment.
LEGACY_RULES = {
    "M01": ("0 ≤ lr ∧ 0 ≤ weight_decay", "p - lr * (-g + weight_decay * p)"),
    "M02": ("0 < lo ∧ lo ≤ noise ∧ noise ≤ hi", "g * noise"),
    "M03": ("True", "beta * bias + alpha * (a0 * b0 + a1 * b1)"),
}


def grid(case):
    if case in numerical_replay.CASES:
        return numerical_replay.inputs(case)
    if case in PARAMETERS:
        return inputs(case)
    if case == "M01":
        return product((0, 1, -1), (0, 1, -1), (0, 1, Fraction(1, 2)), (0, 1, Fraction(1, 2)))
    if case == "M02":
        rows = []
        for g, lo, width in product((0, 1, -1), (Fraction(1, 4), 1),
                                    (Fraction(0), Fraction(1, 2**21), Fraction(1, 2**20), Fraction(1, 2**19))):
            for noise in dict.fromkeys((lo, lo + width / 2, lo + width)):
                rows.append((g, noise, lo, lo + width))
        return rows
    if case == "M03":
        return product((0, 1), (0, 1), (1, -1), (0, 1), (1, -1), (0, 1, 2), (0, 1, 2))
    raise ValueError(f"No input grid for {case}")


def without_comments(source):
    # Lean block comments can nest. Preserve newlines for layout-sensitive lets.
    kept = []
    depth = i = 0
    while i < len(source):
        if source.startswith("/-", i):
            depth += 1
            kept.append(" ")
            i += 2
        elif depth and source.startswith("-/", i):
            depth -= 1
            i += 2
        elif not depth and source.startswith("--", i):
            end = source.find("\n", i)
            i = len(source) if end == -1 else end
        else:
            if not depth or source[i] == "\n":
                kept.append(source[i])
            i += 1
    if depth:
        raise ValueError("Unterminated Lean comment")
    return "".join(kept)


def implementation(source, contract):
    # Only an arithmetic expression enters Lean, in the standard Rat environment.
    # Model-supplied imports, tactics, proofs, witnesses and commands are excluded.
    pattern = rf"^def {contract.function}\b[^\n]*(?:\n(?:[ \t]+[^\n]*|(?=\n)))*"
    definitions = re.findall(pattern, without_comments(source), flags=re.MULTILINE)
    if len(definitions) != 1:
        raise ValueError(f"Expected one top-level {contract.function} definition")
    header, separator, body = definitions[0].partition(":=")
    if not separator or " ".join(header.split()) + " :=" != contract.signature:
        raise ValueError(f"Expected signature: {contract.signature}")
    tokens = re.findall(r"[A-Za-z_][A-Za-z_0-9]*|\d+|:=|!=|==|<=|>=|&&|\|\||\S", body)
    allowed = set(contract.parameters.split()) | set("let if then else Rat true false".split())
    allowed.update(re.findall(r"\blet\s+([A-Za-z_][A-Za-z_0-9]*)\s*(?::\s*Rat\s*)?:=", body))
    operators = set(":= != == <= >= && || + - * / ( ) : < > = ≠ ≤ ≥ ∧ ∨".split())
    for token in tokens:
        if not (token in allowed or token in operators or token.isdecimal()):
            raise ValueError(f"Unsupported token in scalar implementation: {token!r}")
    return contract.signature + body.rstrip() + "\n"


def lean(program):
    process = subprocess.run(["lean", "+leanprover/lean4:v4.17.0", "--stdin", "-M", "1024"],
                             input=program, text=True, capture_output=True, timeout=60)
    if process.returncode:
        raise ValueError((process.stdout + process.stderr).strip()[-2400:])
    return process.stdout


def rat(value):
    value = Fraction(value)
    return f"({value.numerator} / {value.denominator} : Rat)"


def pilot_function(case, source):
    """Load one pinned excerpt and give it the same inputs on either revision."""
    if case in numerical_replay.CASES:
        return numerical_replay.observer(case, source)
    if case in PARAMETERS:
        return extended_function(case, source)
    if case == "M03":
        symbolic = run_path(str(source))["symbolic"]

        def addmm(row):
            bias, a0, a1, b0, b1, beta, alpha = row
            return symbolic(TinyGraph(), [bias], [[a0, a1]], [[b0], [b1]], beta, alpha)[0][0]

        return addmm

    import torch
    functions = run_path(str(source), init_globals=dict(torch=torch, Tensor=torch.Tensor,
                         List=List, Optional=Optional, aten=torch.ops.aten))

    def tensor(value):
        return torch.tensor([float(value)], dtype=torch.float64, device="cpu")

    if case == "M01":
        def sgd(row):
            p, g, lr, decay = row
            param = tensor(p)
            functions["_single_tensor_sgd"]([param], [tensor(g)], [None], weight_decay=float(decay),
                momentum=0, lr=float(lr), dampening=0, nesterov=False, maximize=True, has_sparse_grad=False)
            return param.item()
        return sgd
    if case == "M02":
        def backward(row):
            g, noise, lo, hi = row
            return functions["rrelu_with_noise_backward"](tensor(g), tensor(-1), tensor(noise),
                                                         float(lo), float(hi), True, False).item()
        return backward
    raise ValueError(f"No replay adapter for {case}")


def python_result(case, row):
    return pilot_function(case, ROOT / "inputs" / case / "source.py")(row)


def check(case, path):
    contract = INTERFACES[case]
    admissible, expected = LEGACY_RULES[case]
    model = implementation(path.read_text(), contract)
    names = contract.parameters
    program = ("import Std.Internal.Rat\nopen Std.Internal (Rat)\nset_option linter.unusedVariables false\n" + model +
               f"def admissible ({names} : Rat) : Prop := {admissible}\n" +
               f"def required ({names} : Rat) : Rat := {expected}\n" +
               f"def Correct : Prop := ∀ {names} : Rat, admissible {names} → " +
               f"{contract.function} {names} = required {names}\n")
    rows = list(grid(case))
    arguments = [" ".join(map(rat, row)) for row in rows]
    probes = [f'#eval s!"{{{contract.function} {args}}} {{required {args}}}"' for args in arguments]
    output = lean(program + "\n".join(probes))
    values = [json.loads(line).split() for line in output.splitlines() if line.startswith('"')]
    if len(values) != len(rows):
        raise ValueError("Lean returned an unexpected number of evaluations")
    for row, args, (actual, expected) in zip(rows, arguments, values):
        if Fraction(actual) == Fraction(expected):
            continue
        proof = (
            "theorem counterexample : ¬ Correct := by\n"
            "  intro claim\n"
            f"  have legal : admissible {args} := by unfold admissible; decide\n"
            f"  have differs : {contract.function} {args} ≠ required {args} := by decide\n"
            f"  exact differs (claim {args} legal)\n"
        )
        lean(program + proof)
        result = dict(lean_verdict="refuted", inputs=dict(zip(names.split(), map(str, row))),
                      lean_result=actual, expected=expected, grid_size=len(rows))
        try:
            observed = Fraction(python_result(case, row))
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            return dict(result, verdict="replay_unavailable", detail=str(exc)), program + proof
        verdict = "bug_reproduced" if observed == Fraction(actual) else "translation_mismatch"
        return dict(result, verdict=verdict, python_result=str(observed)), program + proof

    # A clean finite search is inconclusive. Try a universal proof using only
    # definitional equality and simplification; Lean decides whether it closes.
    proof = (f"theorem verified : Correct := by\n  intro {names} _h\n"
             f"  first | rfl | simp [{contract.function}, required]\n")
    try:
        lean(program + proof)
    except ValueError:
        return dict(verdict="unresolved", grid_size=len(rows),
                    detail="No grid counterexample and the universal proof did not close."), program
    return dict(verdict="model_property_proved", grid_size=len(rows)), program + proof


def verify(case, path):
    try:
        result, evidence = check(case, path)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        result, evidence = dict(verdict="verification_failed", detail=str(exc)), None
    result.update(case=case, model_file=path.name)
    evidence_file = path.with_suffix(".verification.lean")
    if evidence is not None:
        evidence_file.write_text(evidence)
        result["evidence_file"] = evidence_file.name
    else:
        evidence_file.unlink(missing_ok=True)
    path.with_suffix(".verification.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=LEGACY_RULES)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    result = verify(args.case, args.file)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["verdict"] in ("bug_reproduced", "model_property_proved") else 1)
