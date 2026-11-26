"""Collect pinned upstream benchmark materials without running catalog test code."""
import ast
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import tempfile
import textwrap
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
RESULTS_ROOT = ROOT.parent / "results"
CATALOG = ROOT.parent / "data" / "bugsindlls"


def save_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == content:
        return
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            tmp.chmod(mode)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def save_json(path, value):
    save_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def download(url):
    with urlopen(url, timeout=45) as response:
        return response.read()


def test_observations(source):
    """Retain assertion context, including when a test expects a check to fail."""
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    observations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            name = ast.unparse(node.value.func).rsplit(".", 1)[-1]
            if not name.startswith("assert"):
                continue
        elif not isinstance(node, ast.Assert):
            continue
        contexts = []
        parent = parents.get(node)
        while parent:
            if isinstance(parent, ast.With):
                contexts.extend(ast.unparse(item.context_expr) for item in parent.items)
            parent = parents.get(parent)
        observations.append(dict(line=node.lineno, expression=ast.get_source_segment(source, node),
                                 within=contexts))
    return sorted(observations, key=lambda item: item["line"])


def regression_edits(evidence):
    """Link each changed upstream test hunk to its exact fixed-revision lines."""
    tests = []
    for file in evidence["files"]:
        if not file["filename"].startswith("test/"):
            continue
        base = f"https://github.com/pytorch/pytorch/blob/{evidence['fixed_commit']}/{file['filename']}"
        hunks = []
        for line in file.get("patch", "").splitlines():
            header = re.match(r"^@@ -[0-9,]+ \+(\d+)(?:,(\d+))? @@(.*)", line)
            if header:
                start = int(header[1])
                size = int(header[2] or 1)
                hunks.append(dict(context=header[3].strip(), additions=[],
                                  url=f"{base}#L{start}-L{start + max(1, size) - 1}"))
            elif hunks and line.startswith("+"):
                hunks[-1]["additions"].append(line[1:])
        tests.append(dict(file=file["filename"], fixed_source_url=base, changed_sections=hunks))
    return tests


def collect_catalog(fetch=False):
    lock = json.loads((CATALOG / "snapshot.json").read_text())
    tree = json.loads((CATALOG / "tree.json").read_text())
    if tree["sha"] != lock["commit"] or tree.get("truncated"):
        raise ValueError("Catalog tree does not match the pinned full tree")
    blobs = {item["path"]: item["sha"] for item in tree["tree"] if item["type"] == "blob"}
    upstream = "https://raw.githubusercontent.com/ncsu-swat/bugsindlls/" + lock["commit"] + "/"

    def read_blob(name):
        url = upstream + name
        path = CATALOG / name
        content = download(url) if fetch else path.read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
        if digest != blobs[name]:
            raise ValueError(f"Catalog checksum mismatch for {name}")
        if fetch:
            save_bytes(path, content)
        return content.decode("utf-8-sig"), dict(path=name, url=url, git_blob=digest)

    raw, provenance = read_blob("bug_dataset_pytorch.csv")
    lines = io.StringIO(raw)
    next(lines)  # The upstream CSV starts with a description of its search.
    rows = list(csv.DictReader(lines))
    reproduced = [r for r in rows if r["Reproduced"].strip().casefold() == "yes"]
    candidates = []
    for row in reproduced:
        paths = [p.strip() for p in row["Buggy File(s)"].split(",")]
        if (row["Type"].strip().casefold() != "incorrect output"
                or row["Device"].strip().casefold() != "cpu"
                or not any(p.startswith("torch/") and p.endswith(".py") for p in paths)):
            continue
        issue = row["Issue #"].strip()
        prefix = f"pytorch/issue_{issue}/"
        checks = []
        for name in sorted(blobs):
            if name.startswith(prefix) and Path(name).match("test*.py"):
                source, origin = read_blob(name)
                checks.append(dict(source=origin, assertions=test_observations(source)))
        entry = dict(issue=issue, title=row["Title"], issue_url=row["Issue Link"],
                     reported_functions=row["Buggy Function(s)"], reported_files=paths,
                     upstream_tests=checks, catalog_pr_url=row["PR Link"].strip(),
                     status="awaiting_scope_and_requirements_review")
        evidence_file = CATALOG / "evaluator" / f"issue_{issue}" / "evidence.json"
        if evidence_file.exists():
            evidence = json.loads(evidence_file.read_text())
            entry["revision_pair"] = dict(pr=evidence["pull_request_url"],
                original=evidence["buggy_parent_commit"], fixed=evidence["fixed_commit"],
                evidence=str(evidence_file.relative_to(ROOT.parent)),
                upstream_regression_tests=regression_edits(evidence))
        candidates.append(entry)
    return dict(source=provenance, revision=lock["commit"], catalog_rows=len(rows),
                upstream_marked_reproduced=len(reproduced), filters=["CPU", "Incorrect Output", "torch/*.py (including subdirectories)"],
                candidate_count=len(candidates), candidates=candidates)


def excerpt(case, variant, fetch=False):
    snapshot = case["snapshots"][variant]
    path = ROOT / snapshot["file"]
    if fetch:
        url = f"https://raw.githubusercontent.com/pytorch/pytorch/{snapshot['commit']}/{case['path']}"
        lines = download(url).decode().splitlines(keepends=True)
        selected = "".join(lines[snapshot["first_line"] - 1:snapshot["last_line"]])
        content = textwrap.dedent(selected).encode()
    else:
        content = path.read_bytes()
    if sha256(content) != snapshot["excerpt_sha256"]:
        raise ValueError(f"Excerpt checksum mismatch for {case['id']} {variant}")
    if fetch:
        save_bytes(path, content)
    return path
