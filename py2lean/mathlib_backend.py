"""Mathlib verification backend for Py2Lean."""

import os
import re
import subprocess
import time
from pathlib import Path

MATHLIB_ROOT = Path(
    os.environ.get(
        "PY2LEAN_MATHLIB_ROOT",
        str(Path.home() / "projects" / "py2lean-mathlib")
    )
)

ALLOWED_AXIOMS = {
    "propext",
    "Classical.choice",
    "Quot.sound",
}


def run_lean(program, timeout=120):
    start = time.monotonic()

    if not (MATHLIB_ROOT / "lakefile.toml").is_file():
        raise FileNotFoundError(
            f"Mathlib project not found: {MATHLIB_ROOT}"
        )

    try:
        result = subprocess.run(
            ["lake", "env", "lean", "--stdin"],
            cwd=str(MATHLIB_ROOT),
            input=program,
            text=True,
            capture_output=True,
            timeout=timeout
        )

        output = result.stdout + "\n" + result.stderr

        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "output": output,
            "seconds": round(time.monotonic() - start, 3),
            "timeout": False
        }

    except subprocess.TimeoutExpired:
        return {
            "returncode": None,
            "stdout": "",
            "stderr": "Lean timeout",
            "output": "Lean timeout",
            "seconds": round(time.monotonic() - start, 3),
            "timeout": True
        }


def check_proof(program, theorem_name, timeout=120):

    if not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]*", theorem_name
    ):
        raise ValueError("Invalid theorem name")

    program += f"\n#print axioms {theorem_name}\n"

    result = run_lean(program, timeout)

    result["proved"] = False
    result["axioms"] = []
    result["unexpected_axioms"] = []

    if result["returncode"] != 0:
        result["status"] = "lean_error"
        return result

    output = result["output"]

    pattern = (
        rf"'{re.escape(theorem_name)}'"
        r" depends on axioms: \[([^\]]*)\]"
    )

    match = re.search(pattern, output)

    if match:
        axioms = {
            x.strip()
            for x in match.group(1).split(",")
            if x.strip()
        }

    elif (
        f"'{theorem_name}' does not depend on any axioms"
        in output
    ):
        axioms = set()

    else:
        result["status"] = "axiom_report_missing"
        return result

    unexpected = axioms - ALLOWED_AXIOMS

    result["axioms"] = sorted(axioms)
    result["unexpected_axioms"] = sorted(unexpected)

    if unexpected or "sorryAx" in output:
        result["status"] = "rejected_axioms"
        return result

    result["proved"] = True
    result["status"] = "proved"

    return result
