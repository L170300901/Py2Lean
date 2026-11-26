"""CPU observations of ten pinned PyTorch numerical and shape fixes (M11–M20)."""
from fractions import Fraction
from itertools import product
from types import SimpleNamespace
import __future__

# A grid is shared by the original and repaired implementation of each function.
CASES = {
    "M11": ("normFinite", "x grad", ((-1, 0, 1), (-1, 0, 1))),
    "M12": ("strictLower", "bound x", ((-1, 0, 1), (-1, 0, 1))),
    "M13": ("jacobianFinite", "x", ((-100, -2, 0, 2, 100),)),
    "M14": ("fractionSign", "negative magnitude", ((0, 1), (0, Fraction(1, 2), 1))),
    "M15": ("categoricalShape", "draws batch", ((1, 2, 3), (1, 2, 3))),
    "M16": ("marginRank", "batched target", ((0, 1), (0, 1))),
    "M17": ("dropoutReturns", "keep x", ((0, 1), (-1, 0, 1))),
    "M18": ("positiveDefinite", "upper diagonal", ((-1, 0, 1), (-1, 1, 2))),
    "M19": ("hardtanhGradient", "code grad", ((0, 1, 2), (-1, 0, 1))),
    "M20": ("powerDirection", "exponent", ((-3, -1, 1, 3),)),
}


def inputs(case):
    return product(*CASES[case][2])


def observer(case, source):
    import torch
    from torch.distributions import constraints
    from torch.distributions.transforms import Transform
    from torch.distributions.utils import broadcast_all, lazy_property
    from torch._decomp.decompositions import pw_cast_for_opmath, Reduction
    from torch._prims_common import ELEMENTWISE_TYPE_PROMOTION_KIND, elementwise_dtypes

    env = dict(torch=torch, Tensor=torch.Tensor, F=torch.nn.functional,
               Reduction=Reduction, pw_cast_for_opmath=pw_cast_for_opmath,
               utils=SimpleNamespace(elementwise_dtypes=elementwise_dtypes,
                                     ELEMENTWISE_TYPE_PROMOTION_KIND=ELEMENTWISE_TYPE_PROMOTION_KIND),
               Constraint=constraints.Constraint, Transform=Transform, constraints=constraints,
               lazy_property=lazy_property, broadcast_all=broadcast_all)
    # Postpone annotations for source excerpts written for a newer Python.
    exec(compile(source.read_text(), str(source), "exec",
                 flags=__future__.annotations.compiler_flag, dont_inherit=True), env)
    if case == "M11":
        def norm(row):
            x, grad = row
            value = torch.tensor([float(x)])
            ctx = SimpleNamespace(dim=0, keepdim=True, p=2, saved_variables=(value, value.abs()))
            result = env["backward"](ctx, torch.tensor([float(grad)]))[0]
            return int(torch.isfinite(result).item())
        return norm
    if case == "M12":
        return lambda row: int(env["check"](SimpleNamespace(lower_bound=row[0]), torch.tensor(row[1])))
    if case == "M13":
        def jacobian(row):
            x = torch.tensor(float(row[0]), dtype=torch.float32)
            result = env["log_abs_det_jacobian"](None, x, x.sigmoid())
            return int(torch.isfinite(result))
        return jacobian
    if case == "M14":
        def frac(row):
            negative, magnitude = row
            x = torch.tensor(-float(magnitude) if negative else float(magnitude))
            return int(torch.signbit(env["frac"](x)))
        return frac
    if case == "M15":
        def categorical(row):
            draws, batch = map(int, row)
            # Degenerate probabilities make the sample deterministic for every draw.
            probs = torch.tensor([1., 0.]).repeat(1, batch, 1)
            dist = torch.distributions.Categorical(probs=probs)
            try:
                value = env["sample"](dist, torch.Size([draws]))
            except RuntimeError as exc:
                if "view size is not compatible" not in str(exc):
                    raise
                return 0
            return int(value.shape == (draws, 1, batch) and (value == 0).all())
        return categorical
    if case == "M16":
        def margin(row):
            batched, target = row
            x = torch.tensor([1., -1.])
            label = torch.tensor(target)
            if batched:
                x, label = x.unsqueeze(0), label.unsqueeze(0)
            return env["multi_margin_loss"](x, label, reduction=Reduction.NONE.value).dim()
        return margin
    if case == "M17":
        def dropout(row):
            keep, x = row
            try:
                env["_fused_dropout_decomposition"](torch.tensor([float(x)]), float(keep))
            except ZeroDivisionError:
                return 0
            return 1
        return dropout
    if case == "M18":
        def definite(row):
            upper, diagonal = row
            x = torch.tensor([[1., float(upper)], [0., float(diagonal)]])
            return int(env["_PositiveDefinite"]().check(x).item())
        return definite
    if case == "M19":
        def hardtanh(row):
            code, grad = row
            x = torch.tensor([0.5, 0.69921875, 0.75][code], dtype=torch.bfloat16)
            g = torch.tensor(float(grad), dtype=torch.bfloat16)
            return int(env["hardtanh_backward"](g, x, 0.0, 0.7).item())
        return hardtanh
    if case == "M20":
        return lambda row: int(env["PowerTransform"](torch.tensor(float(row[0]))).sign)
    raise ValueError(f"Unknown case {case}")
