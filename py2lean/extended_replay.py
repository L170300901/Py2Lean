"""Bounded CPU observations for the seven additional historical function pairs."""
from fractions import Fraction
from itertools import product
import math
from runpy import run_path
from types import SimpleNamespace
from typing import List

PARAMETERS = {
    "M04": ("linearStart", "start"),
    "M05": ("radamFinite", "grad variance"),
    "M06": ("cyclicInit", "cycle momentum"),
    "M07": ("thresholdDtype", "integral above"),
    "M08": ("squeezeEntry", "transposed a b"),
    "M09": ("contractionAccept", "dims"),
    "M10": ("packedAccept", "k kw n scales"),
}


def inputs(case):
    axes = {
        "M04": [(-1, 0, Fraction(1, 4), Fraction(1, 2), 1, 2)],
        "M05": [(-1, 0, 1), (0, 1, 4)],
        "M06": [(0, 1), (0, 1)],
        "M07": [(0, 1), (0, 1)],
        "M08": [(0, 1), (-1, 0, 1), (-1, 0, 1)],
        "M09": [(-2, -1, 0, 1, 2)],
        "M10": [(1, 2), (1, 2), (1, 2), (1, 2)],
    }
    return product(*axes[case])


def extended_function(case, source):
    import torch

    # Constructor-only scope. Base scheduler bookkeeping starts after this boundary.
    class Scheduler:
        def __init__(self, *args):
            pass

    class LinearLR(Scheduler):
        pass

    class CyclicLR(Scheduler):
        _triangular_scale_fn = staticmethod(lambda _: 1)

        def _format_param(self, _, optimizer, value):
            return [value for _ in optimizer.param_groups]

    env = dict(torch=torch, Tensor=torch.Tensor, List=List, LinearLR=LinearLR, CyclicLR=CyclicLR,
               Optimizer=torch.optim.Optimizer, _get_value=lambda t: t.item(),
               _group_tensors_by_device_and_dtype=lambda lists: {"cpu": lists},
               _dispatch_sqrt=math.sqrt, _stack_if_compiling=lambda values: values)
    functions = run_path(str(source), init_globals=env)
    if case == "M04":
        def start(row):
            try:
                functions["__init__"](object.__new__(LinearLR), None, start_factor=float(row[0]))
            except ValueError as exc:
                if "Starting multiplicative factor" not in str(exc):
                    raise
                return 0
            return 1
        return start
    if case == "M05":
        def finite(row):
            grad, variance = row
            tensors = [[torch.tensor([float(v)], dtype=torch.float64)] for v in (1, grad, 0, variance, 10)]
            functions["_multi_tensor_radam"](*tensors, beta1=0.5, beta2=0.9, lr=0.1,
                weight_decay=0, eps=0.125, differentiable=False)
            return int(math.isfinite(tensors[0][0].item()))
        return finite
    if case == "M06":
        def cyclic(row):
            cycle, momentum = row
            defaults = {"momentum": 0.9} if momentum else {}
            optimizer = torch.optim.Optimizer([torch.nn.Parameter(torch.zeros(1))], defaults)
            try:
                functions["__init__"](object.__new__(CyclicLR), optimizer, 0.01, 0.1,
                                      cycle_momentum=bool(cycle))
            except KeyError as exc:
                if exc.args != ("momentum",):
                    raise
                return 0
            except ValueError as exc:
                if "must support momentum" not in str(exc):
                    raise
                return 0
            return 1
        return cyclic
    if case == "M07":
        def dtype(row):
            integral, above = row
            dtype = torch.int64 if integral else torch.float32
            result = functions["threshold_backward"](torch.tensor([2], dtype=dtype),
                torch.tensor([int(above)], dtype=dtype), 0)
            return int(result.dtype == dtype)
        return dtype
    if case == "M08":
        def squeeze(row):
            transposed, a, b = row
            x = torch.tensor([[0, int(a)], [int(b), 0]])
            grad = x.T if transposed else x
            return functions["backward"](SimpleNamespace(numel=4, input_size=(1, 2, 2)), grad)[0, 0, 1].item()
        return squeeze
    if case == "M09":
        def contraction(row):
            x = torch.ones(2, 2)
            try:
                functions["tensordot"](x, x, dims=int(row[0]))
            except RuntimeError as exc:
                if "expects dims >= 0" not in str(exc):
                    raise
                return 0
            return 1
        return contraction
    if case == "M10":
        # Historical new_empty exposes two positional sizes; use a meta tensor
        # with a compatible allocation signature. No packed kernel is invoked.
        class Activation(torch.Tensor):
            def new_empty(self, m, n, **kwargs):
                return torch.empty((m, n), device="meta", **kwargs)

        def packed(row):
            k, kw, n, scales = map(int, row)
            x = torch.empty(1, k, device="meta").as_subclass(Activation)
            w = torch.empty(n, kw, dtype=torch.int8, device="meta")
            try:
                out = functions["meta__weight_int8pack_mm"](x, w, torch.empty(scales, device="meta"))
            except RuntimeError as exc:
                if not str(exc).startswith(("expected w.size", "expected q_scales")):
                    raise
                return 0
            assert tuple(out.shape) == (1, n)
            return 1
        return packed
    raise ValueError(f"Unknown case {case}")
