"""Plan a mathematical pilot case, or explicitly replay its two source excerpts."""
import argparse
import ast
import json
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent


def sgd(step, torch):
    p = torch.tensor([4.0], dtype=torch.float64, device="cpu")
    step([p], [torch.full_like(p, 2)], [None], weight_decay=1, momentum=0,
         lr=1, dampening=0, nesterov=False, maximize=True, has_sparse_grad=False)
    return p.item()


def backward(fn, torch):
    def tensor(value):
        return torch.tensor([value], dtype=torch.float64, device="cpu")
    lower = 0.25
    upper = lower + 2 ** -20
    return fn(tensor(2), tensor(-1), tensor(lower), lower, upper, True, False).item()


class TinyGraph:
    """Interpret the four graph nodes emitted by the historical Addmm.symbolic methods."""
    def op(self, name, *args, **attrs):
        if name == "Scale":
            k = attrs["scale_f"]
            values = args[0]
            if isinstance(values[0], list):
                return [[k * x for x in row] for row in values]
            return [k * x for x in values]
        if name == "Transpose":
            return list(zip(*args[0]))
        matrix, weight, bias = args
        if name == "FC":
            column = weight[0]  # FC takes its weights transposed
            return [[sum(x * y for x, y in zip(matrix[0], column)) + bias[0]]]
        if name == "Gemm":
            product = sum(x * row[0] for x, row in zip(matrix[0], weight))
            return [[attrs["alpha_f"] * product + attrs["beta_f"] * bias[0]]]
        raise ValueError(f"Unsupported graph node {name!r}")


def addmm(symbolic, _torch):
    return symbolic(TinyGraph(), [5], [[1, 2]], [[2], [3]], 2, 3)[0][0]


# Exact integer or dyadic outcomes. The buggy side must exhibit the particular
# historical wrong result; arbitrary exceptions and other mismatches are failures.
WITNESSES = {
    "M01": (sgd, 10, 2),
    "M02": (backward, 0.5 + 2 ** -20, 0.5),
    "M03": (addmm, 31, 34),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", choices=WITNESSES)
    parser.add_argument("--execute", action="store_true", help="run the chosen source pair")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "manifest.json").read_text())
    cases = {c["id"]: c for c in manifest["cases"]}
    if args.case is None:
        if args.execute:
            parser.error("supply a pilot ID with --execute")
        for key in manifest["active"]:
            print(key, cases[key]["title"])
        return 0
    case = cases[args.case]
    probe, buggy, fixed = WITNESSES[args.case]
    print(case["title"], "| predicted buggy:", buggy, "| contract:", fixed)
    if not args.execute:
        print("Dry run. Add --execute to replay the saved source excerpts.")
        return 0

    torch = None
    env = {}
    if args.case in ("M01", "M02"):
        import torch
        print("CPU tensor primitives from torch", torch.__version__)
        env.update(torch=torch, Tensor=torch.Tensor, List=List, Optional=Optional,
                   aten=torch.ops.aten)
    success = True
    for variant, expected in (("buggy", buggy), ("fixed", fixed)):
        path = ROOT / case["snapshots"][variant]["file"]
        # The excerpts contain exactly one function. Decorators from the original
        # module were omitted so import-time dispatcher registration is unnecessary.
        tree = ast.parse(path.read_text(), filename=str(path))
        if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
            raise ValueError(f"Expected one source function in {path}")
        namespace = dict(env)
        exec(compile(tree, str(path), "exec"), namespace)
        result = probe(namespace[tree.body[0].name], torch)
        print(variant, case["snapshots"][variant]["commit"], "observed", result)
        success = success and result == expected
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
