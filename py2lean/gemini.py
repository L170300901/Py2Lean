"""Formalize a PyTorch excerpt in Lean or run the source-only localization baseline."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile
from decimal import Decimal
from urllib import error, request

if __package__:
    from .pytorch_benchmark import BENCH, grade
    from .pytorch_sources import RESULTS_ROOT, sha256
    from .verify import INTERFACES, verify
else:
    from pytorch_benchmark import BENCH, grade
    from pytorch_sources import RESULTS_ROOT, sha256
    from verify import INTERFACES, verify

HERE = Path(__file__).resolve().parent
MODEL = "gemini-4-neon"
API = "https://generativelanguage.googleapis.com/v1beta/"
# Standard text rates in USD per million tokens, verified 2026-11-24.
PRICING = "https://aistudio.google.com/docs/pricing#gemini-4-neon"
INPUT, CACHED, OUTPUT = Decimal("3"), Decimal("0.15"), Decimal("15")


def api_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    path = HERE.parent / ".env"
    if path.is_file():
        for line in path.read_text().splitlines():
            match = re.match(r"^\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*(.*)$", line)
            if match:
                values = shlex.split(match[1], comments=True)
                if len(values) == 1 and values[0]:
                    return values[0]
    raise ValueError("Set GEMINI_API_KEY in the project .env or environment.")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def google(endpoint, payload=None):
    headers = {"x-goog-api-key": api_key(), "Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers.update({"Content-Type": "application/json", "Api-Revision": "2026-05-20"})
    req = request.Request(API + endpoint, data=body, headers=headers)
    with request.build_opener(NoRedirect).open(req, timeout=90) as response:
        return json.load(response)


def estimate_usd(usage):
    """Estimate only when the reported counts reconcile for a text-only request."""
    if not usage or usage.get("total_tool_use_tokens", 0):
        return None
    prompt = usage.get("total_input_tokens")
    visible = usage.get("total_output_tokens")
    cached = usage.get("total_cached_tokens", 0)
    thoughts = usage.get("total_thought_tokens", 0)
    if any(type(n) is not int or n < 0 for n in (prompt, visible, cached, thoughts)):
        return None
    if cached > prompt or usage.get("total_tokens") != prompt + visible + thoughts:
        return None
    cost = ((prompt - cached) * INPUT + cached * CACHED + (visible + thoughts) * OUTPUT)
    return format(cost / 1_000_000, "f")


def case_input(case, legacy=False):
    folder = HERE / "inputs" / case
    source = (folder / "source.py").read_bytes()
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(source.decode().splitlines(), 1))
    if legacy:
        return "\n\nContract:\n" + (folder / "contract.json").read_text() + "\nSource:\n" + numbered
    material = json.loads((BENCH / "public" / f"{case}.json").read_text())
    if sha256(source) != material["source_sha256"]:
        raise ValueError("Public benchmark input and implementation have different revisions")
    return (f"\n\nScope\n{material['scope']}\n\nPyTorch {material['documentation_version']} "
            f"documentation for {material['api']}\n{material['api_documentation']}\n\nSource\n{numbered}")


def baseline_prompt(case, legacy=False):
    requirements = "supplied contract" if legacy else "supplied scope and public API documentation"
    return ("Localize a possible correctness bug in this PyTorch function under the "
            f"{requirements}. Rank up to five original excerpt line numbers, with "
            "one brief reason per line, or report unresolved." + case_input(case, legacy))


def formalization_prompt(case, legacy=False):
    interface = INTERFACES[case].signature
    if not legacy:
        return (f"""Translate the supplied PyTorch function into standalone Lean 4.17.0.
Return Lean source. Import Std.Internal.Rat and open Std.Internal (Rat).
Use this exact header for the implementation: {interface}
Model the executed operations on the supplied domain, including their order, signs
and branch conditions. Use parameters, let bindings, if/then/else, integer literals,
rational arithmetic, comparisons and parentheses. Flatten matrices into the given
scalar parameters. Map operations to original line numbers in comments and describe
where rational arithmetic is exact. After the implementation, state a property
supported by the public API description and the supplied assumptions. Explain any
additional inference you make, especially when deriving a backward rule from a
forward operation. Try to prove the property or give a kernel-checked counterexample.
If the description is insufficient, say what is missing. Use no sorry, axioms,
native_decide, external processes or commands that execute code.""" + case_input(case))
    return (f"""Translate the supplied Python implementation and contract into a standalone
Lean 4.17.0 source file. Return only Lean source, without Markdown fences. Use
Lean's bundled library (import Std.Internal.Rat and open Std.Internal (Rat)
for exact scalar arithmetic). Specialize the model to the contract's domain:
eliminate unreachable branches, preserving the order, guards and signs of
the remaining operations even if the code is faulty. Keep the source concise.
Use this exact top-level header for the implementation: {interface}
Keep its body self-contained. Use only parameters, let bindings, if/then/else,
integer literals, rational arithmetic, comparisons and parentheses. For example
use 1/1000000 for a decimal threshold. Flatten the matrix entries into those
scalar parameters when applicable. Put other definitions and proofs afterwards.
Map those operations to numbered Python lines in comments. State the domain
restrictions and arithmetic abstraction, including where the abstraction is exact.
Define the implementation and the expected result independently. State the
universal correctness property as a named Prop with the contract's assumptions.
Try to prove it. If it is false, give concrete admissible inputs, prove the two
computed values and use that witness to prove the negation of the universal
property. Prefer tiny integer-valued witnesses and kernel-checked proofs
using 'by decide' for concrete arithmetic. For a negated universal, introduce
the alleged property and apply a decidable concrete disequality to its
specialization at the witness. If unresolved, keep the definitions
and explain the open goal in a comment. Use no sorry, axioms, native_decide,
external processes or commands that execute code.""" + case_input(case, legacy))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    active = json.loads((HERE / "manifest.json").read_text())["active"]
    parser.add_argument("--case", choices=active, default=active[0])
    parser.add_argument("--formalize", action="store_true",
                        help="generate a Lean file from the Python source and public API description")
    parser.add_argument("--legacy-contract", action="store_true",
                        help="use the original handwritten pilot prompt and verifier")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="look up model metadata")
    mode.add_argument("--execute", action="store_true", help="send one billable request")
    args = parser.parse_args()
    if args.legacy_contract and args.case not in ("M01", "M02", "M03"):
        parser.error("The legacy verifier supports M01–M03")
    if args.check:
        metadata = google("models/" + MODEL)
        print(json.dumps({"name": metadata["name"], "version": metadata.get("version"),
                          "generation_requests": 0, "generation_cost_usd": "0.00"}))
        return 0
    prompt_builder = formalization_prompt if args.formalize else baseline_prompt
    prompt = prompt_builder(args.case, args.legacy_contract)
    input_mode = "handwritten" if args.legacy_contract else "public_api_documentation"
    if not args.execute:
        print(json.dumps({"model": MODEL, "case": args.case, "mode": "preview",
                          "task": "formalization" if args.formalize else "source-only",
                          "input_mode": input_mode, "generation_requests": 0, "generation_cost_usd": "0.00"}))
        return 0
    config = {"max_output_tokens": 8192 if args.formalize else 1024, "thinking_level": "low"}
    response = google("interactions", {"model": MODEL, "input": prompt, "store": False,
                                       "generation_config": config})
    usage = response.get("usage", {})
    answer = "\n".join(part["text"] for step in response.get("steps", [])
                       if step["type"] == "model_output" for part in step.get("content", [])
                       if part["type"] == "text")
    record = {"model": response.get("model", MODEL), "case": args.case,
              "status": response.get("status"), "interaction_id": response.get("id"),
              "answer": answer, "prompt": prompt, "input_mode": input_mode,
              "usage": usage, "estimated_usd": estimate_usd(usage),
              "pricing_source": PRICING, "pricing_as_of": "2026-11-24"}
    complete = response.get("status") == "completed" and bool(answer.strip())
    if args.formalize:
        results = RESULTS_ROOT / "pilots"
        results.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=results, prefix=f"{args.case}-formalization-"))
        record.update(task="formalization")
        (folder / "generation.json").write_text(json.dumps(record, indent=2) + "\n")
        verdict = None
        if complete:
            code = answer.strip()
            fenced = re.fullmatch(r"```(?:lean4?)?\s*\n(.*?)\n```", code, re.DOTALL)
            model_path = folder / f"{args.case}.lean"
            model_path.write_text((fenced[1] if fenced else code) + "\n")
            checker = verify if args.legacy_contract else grade
            verdict = checker(args.case, model_path)["verdict"]
        print(json.dumps({"artifacts": str(folder), "status": record["status"],
                          "verification": verdict, "estimated_usd": record["estimated_usd"]}))
        return 0 if verdict in ("bug_reproduced", "model_property_proved") else 1
    else:
        print(json.dumps(record, indent=2))
    return 0 if complete else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except error.HTTPError as exc:
        sys.exit(f"Gemini returned HTTP {exc.code}. No usage receipt available.")
    except error.URLError as exc:
        reason = "DNS lookup failed" if isinstance(exc.reason, socket.gaierror) else type(exc.reason).__name__
        sys.exit(f"Could not contact the Gemini API ({reason}).")
    except TimeoutError:
        sys.exit("Gemini request timed out. Check account usage before retrying.")
    except ValueError as exc:
        sys.exit(str(exc))
