"""Build and grade the historical PyTorch benchmark using the upstream fixes."""
import argparse
import csv
from fractions import Fraction
import inspect
import io
import json
from pathlib import Path
import subprocess

if __package__:
    from .pytorch_sources import ROOT, collect_catalog, excerpt, save_bytes, save_json, sha256
    from .verify import INTERFACES, grid, implementation, lean, pilot_function, rat
else:
    from pytorch_sources import ROOT, collect_catalog, excerpt, save_bytes, save_json, sha256
    from verify import INTERFACES, grid, implementation, lean, pilot_function, rat

BENCH = ROOT / "benchmark"


def public_material(case, torch):
    api = torch
    for part in case["public_api"].split(".")[1:]:
        api = getattr(api, part)
    doc = inspect.getdoc(api)
    if not doc:
        raise ValueError(f"Missing API documentation for {case['public_api']}")
    version = torch.__version__.split("+")[0]
    series = ".".join(version.split(".")[:2])
    api_name = case["public_api"]
    if api_name.startswith("torch.distributions."):
        anchor = ("module-torch.distributions.constraints"
                  if api_name.startswith("torch.distributions.constraints.") else api_name)
        doc_url = f"https://docs.pytorch.org/docs/{series}/distributions.html#{anchor}"
    else:
        doc_url = f"https://docs.pytorch.org/docs/{series}/generated/{api_name}.html"
    return dict(api=api_name, scope=case["replay_scope"],
                api_documentation=doc.partition("Args:")[0].strip(),
                documentation_version=version, documentation_commit=torch.version.git_version,
                documentation_url=doc_url,
                source_sha256=case["snapshots"]["buggy"]["excerpt_sha256"])


def prepare_case(case, torch, fetch):
    key = case["id"]
    interface = INTERFACES[key]
    original = pilot_function(key, excerpt(case, "buggy", fetch))
    fixed = pilot_function(key, excerpt(case, "fixed", fetch))
    data = io.StringIO()
    writer = csv.writer(data, lineterminator="\n")
    writer.writerow([*interface.parameters.split(), "original_output", "fixed_output"])
    total = differences = 0
    for row in grid(key):
        left, right = Fraction(original(row)), Fraction(fixed(row))
        writer.writerow([*row, left, right])
        total += 1
        differences += left != right
    public_path = BENCH / "public" / f"{key}.json"
    data_path = BENCH / "evaluator" / f"{key}.csv"
    save_json(public_path, public_material(case, torch))
    content = data.getvalue().encode()
    save_bytes(data_path, content)
    return dict(case=key, origin="pytorch/pytorch", pr=case["pr"], snapshots=case["snapshots"],
                public=str(public_path.relative_to(BENCH)), public_sha256=sha256(public_path.read_bytes()),
                observations=str(data_path.relative_to(BENCH)), observations_sha256=sha256(content),
                inputs_tested=total, original_fixed_differences=differences,
                runtime=case["replay_runtime"],
                requirements_review=case["contract_review"])


def prepare(fetch=False):
    import torch
    manifest = json.loads((ROOT / "manifest.json").read_text())
    catalog = collect_catalog(fetch)
    records = [prepare_case(case, torch, fetch) for case in manifest["cases"]
               if case["id"] in manifest["active"]]
    save_json(BENCH / "evaluator" / "bugsindlls.json", catalog)
    index = dict(catalog="evaluator/bugsindlls.json", catalog_rows=catalog["catalog_rows"],
                 catalog_candidates=catalog["candidate_count"], torch_version=torch.__version__,
                 torch_commit=torch.version.git_version, generation_requests=0, cases=records)
    save_json(BENCH / "index.json", index)
    return index


def observations(case):
    index = json.loads((BENCH / "index.json").read_text())
    record = next((r for r in index["cases"] if r["case"] == case), None)
    if record is None:
        raise ValueError(f"{case} is absent from the prepared benchmark")
    data = (BENCH / record["observations"]).read_bytes()
    if sha256(data) != record["observations_sha256"]:
        raise ValueError("Observation file differs from the benchmark index. Rebuild the benchmark.")
    reader = csv.DictReader(io.StringIO(data.decode()))
    names = INTERFACES[case].parameters.split()
    if reader.fieldnames != names + ["original_output", "fixed_output"]:
        raise ValueError("Unexpected observation columns")
    rows = [(tuple(Fraction(row[k]) for k in names), Fraction(row["original_output"]),
             Fraction(row["fixed_output"])) for row in reader]
    if not rows or len(rows) != record["inputs_tested"]:
        raise ValueError("Incomplete observation file")
    if sum(original != fixed for _, original, fixed in rows) != record["original_fixed_differences"]:
        raise ValueError("Revision difference count disagrees with the benchmark index")
    return record, rows


def check_model(case, path):
    interface = INTERFACES[case]
    record, rows = observations(case)
    model = implementation(path.read_text(), interface)
    program = ("import Std.Internal.Rat\nopen Std.Internal (Rat)\n"
               "set_option linter.unusedVariables false\n" + model)
    calls = [interface.function + " " + " ".join(map(rat, row)) for row, _, _ in rows]
    output = lean(program + "\n".join(f'#eval s!"{{{call}}}"' for call in calls))
    values = [Fraction(json.loads(line)) for line in output.splitlines() if line.startswith('"')]
    if len(values) != len(rows):
        raise ValueError("Unexpected number of Lean evaluations")
    original_matches = sum(value == row[1] for value, row in zip(values, rows))
    fixed_matches = sum(value == row[2] for value, row in zip(values, rows))
    result = dict(inputs_tested=len(rows), lean_matches_original=original_matches,
                  lean_matches_fixed=fixed_matches, observations_sha256=record["observations_sha256"],
                  original_fixed_differences=record["original_fixed_differences"])
    if original_matches < len(rows):
        index = next(i for i, row in enumerate(rows) if values[i] != row[1])
        verdict = "translation_mismatch"
    elif fixed_matches < len(rows):
        index = next(i for i, row in enumerate(rows) if values[i] != row[2])
        verdict = "bug_reproduced"
    else:
        return dict(result, verdict="no_difference_on_tested_inputs"), None
    row, original, fixed = rows[index]
    result.update(verdict=verdict, witness=dict(inputs=dict(zip(interface.parameters.split(), map(str, row))),
                  lean=str(values[index]), original=str(original), fixed=str(fixed)))
    if verdict == "translation_mismatch":
        return result, None
    proof = (f"\ntheorem observed_difference :\n"
             f"    {calls[index]} = {rat(original)} ∧\n"
             f"    {calls[index]} ≠ {rat(fixed)} := by decide\n")
    lean(program + proof)
    return result, program + proof


def grade(case, path):
    try:
        result, proof = check_model(case, path)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        result, proof = dict(verdict="verification_failed", detail=str(exc)), None
    evidence = path.with_suffix(".benchmark.lean")
    if proof is not None:
        save_bytes(evidence, proof.encode())
        result["lean_evidence"] = evidence.name
    else:
        evidence.unlink(missing_ok=True)
    result.update(case=case, model_file=path.name)
    save_json(path.with_suffix(".benchmark.json"), result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("discover", "prepare"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--download", action="store_true", help="fetch pinned sources from GitHub")
    cmd = commands.add_parser("grade")
    cmd.add_argument("case", choices=INTERFACES)
    cmd.add_argument("model", type=Path)
    args = parser.parse_args()
    if args.action == "grade":
        result = grade(args.case, args.model)
        print(json.dumps(result, indent=2))
        return int(result["verdict"] in ("verification_failed", "translation_mismatch"))
    if args.action == "discover":
        catalog = collect_catalog(args.download)
        save_json(BENCH / "evaluator" / "bugsindlls.json", catalog)
        print(f"{catalog['catalog_rows']} catalog rows, {catalog['candidate_count']} candidates")
    else:
        index = prepare(args.download)
        print(f"{index['catalog_rows']} catalog rows, {index['catalog_candidates']} candidates")
        for case in index["cases"]:
            print(f"{case['case']}  {case['inputs_tested']} inputs, "
                  f"{case['original_fixed_differences']} different outputs across revisions")
        print(f"Saved {BENCH / 'index.json'}")


if __name__ == "__main__":
    raise SystemExit(main())
