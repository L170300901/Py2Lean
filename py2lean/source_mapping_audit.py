"""Offline source mapping audit."""

import ast
import json
import hashlib
from collections import Counter
from pathlib import Path

from .symbolic_verification_v41 import (
    BASE,
    load_expression
)

from .localize import ROOT, CONFIG
from .verify import INTERFACES, grid


SUPPORTED_NODES = (
    ast.Compare,
    ast.BoolOp,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.If,
    ast.IfExp,
    ast.Assign,
    ast.AnnAssign,
    ast.Return,
    ast.Subscript,
    ast.Constant
)


def extract_nodes(source):

    tree = ast.parse(source)
    records = []

    for node in ast.walk(tree):

        if not isinstance(node, SUPPORTED_NODES):
            continue

        if not hasattr(node, "lineno"):
            continue

        expression = ast.get_source_segment(
            source, node
        )

        records.append({
            "line": node.lineno,
            "end_line": getattr(
                node, "end_lineno", node.lineno
            ),
            "column": node.col_offset,
            "type": type(node).__name__,
            "expression": expression
        })

    return sorted(
        records,
        key=lambda x: (
            x["line"],
            x["column"],
            x["type"]
        )
    )


def main():

    plan = json.loads(
        (BASE / "plan.json").read_text()
    )

    scores = {
        row["id"]: row
        for row in json.loads(
            (BASE / "scores.json").read_text()
        )
    }

    rules = json.loads(
        (CONFIG / "public_rules.json").read_text()
    )

    records = []

    jobs = sorted(
        [
            job for job in plan["jobs"]
            if job["method"] == "lean"
            and job["version"] == "buggy"
            and job["repeat"] == 2
        ],
        key=lambda x: x["case"]
    )

    for job in jobs:

        case = job["case"]
        path = ROOT / job["source"]

        print("=" * 70)
        print("CASE:", case)

        try:

            source = path.read_text()

            if (
                hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
                != job["source_sha256"]
            ):
                raise RuntimeError(
                    "Source fingerprint mismatch"
                )

            expr, provenance = load_expression(
                job,
                path,
                scores
            )

            nodes = extract_nodes(source)

            specification = json.loads(
                (
                    ROOT
                    / "benchmark"
                    / "public"
                    / f"{case}.json"
                ).read_text()
            )

            counts = dict(Counter(
                node["type"]
                for node in nodes
            ))

            record = {
                "id": job["id"],
                "case": case,
                "status": "audited",
                "source": source,
                "lean_subject": expr,
                "required": rules[case]["expected"],
                "description": rules[case]["description"],
                "parameters": INTERFACES[case].parameters,
                "domain_size": len(list(grid(case))),
                "public_specification": specification,
                "ast_nodes": nodes,
                "ast_counts": counts,
                "provenance": provenance
            }

            print("Parameters:", record["parameters"])
            print("Lean subject:", expr)
            print("Required:", record["required"])
            print("AST counts:", counts)

        except Exception as exc:

            record = {
                "id": job["id"],
                "case": case,
                "status": "audit_error",
                "error": str(exc)
            }

            print("ERROR:", exc)

        records.append(record)

    folder = Path("results/source-mapping-audit")
    folder.mkdir(parents=True, exist_ok=True)

    (folder / "report.json").write_text(
        json.dumps(
            records,
            indent=2,
            ensure_ascii=False
        )
    )

    sections = []

    for record in records:

        sections.append("=" * 80)
        sections.append("CASE: " + record["case"])
        sections.append("STATUS: " + record["status"])

        if record["status"] != "audited":
            sections.append(record["error"])
            continue

        sections.append("\n[PYTHON SOURCE]")

        for i, line in enumerate(
            record["source"].splitlines(), 1
        ):
            sections.append(f"{i:3d}: {line}")

        sections.append("\n[LEAN SUBJECT]")
        sections.append(record["lean_subject"])

        sections.append("\n[REQUIRED PROPERTY]")
        sections.append(record["required"])

        sections.append("\n[PARAMETERS]")
        sections.append(str(record["parameters"]))

        sections.append("\n[PUBLIC SPECIFICATION]")
        sections.append(json.dumps(
            record["public_specification"],
            indent=2,
            ensure_ascii=False
        ))

        sections.append("\n[AST EXPRESSIONS]")

        for node in record["ast_nodes"]:
            sections.append(
                f"Line {node['line']} "
                f"[{node['type']}]: "
                f"{node['expression']}"
            )

    (folder / "audit.txt").write_text(
        "\n".join(sections)
    )

    print("\n" + "=" * 70)
    print("Total jobs:", len(records))
    print("Audited:", sum(
        r["status"] == "audited"
        for r in records
    ))
    print("New API calls: 0")
    print("Results:", folder)


if __name__ == "__main__":
    main()
