import Std.Internal.Rat

/-! Source-aligned reference models for the three mathematical pilot cases.
    Rat models exact arithmetic. The concrete witnesses are exactly representable
    in binary64. Each definition specializes the historical function to the
    domain in its case contract. Use inputs/ alone for localization experiments. -/
namespace MathPilot
open Std.Internal (Rat)

namespace SGD
/- M01, torch/optim/sgd.py, _single_tensor_sgd. One dense parameter,
   maximize=true and momentum=0. d.add(p, alpha=w) means d + w*p. -/
def buggy (p grad decay lr : Rat) : Rat :=
  let d := grad
  let d := if decay != 0 then d + decay * p else d
  p + lr * d

def fixed (p grad decay lr : Rat) : Rat :=
  let d := -grad
  let d := if decay != 0 then d + decay * p else d
  p + (-lr) * d

-- Under ascent, a positive L2 penalty still shrinks a positive parameter.
example : buggy 4 2 1 1 = 10 ∧ fixed 4 2 1 1 = 2 := by decide
end SGD

namespace Backward
/- M02, rrelu_with_noise_backward. With self<0 and self_is_result=false,
   leaky_relu_backward multiplies the upstream gradient by the slope. -/
def buggy (g noise lo hi : Rat) (training : Bool) : Rat :=
  if training && decide (hi - lo > (1 / 1000000 : Rat)) then g * noise
  else g * ((lo + hi) / 2)

def fixed (g noise lo hi : Rat) (training : Bool) : Rat :=
  if training then g * noise else g * ((lo + hi) / 2)

example (g noise lo hi : Rat) : fixed g noise lo hi true = g * noise := rfl

-- The saved slope is the lower endpoint of a narrow, nonempty interval.
example :
    let lo : Rat := 1 / 4
    let hi := lo + 1 / 1048576
    buggy 2 lo lo hi true = 1/2 + 1/1048576 ∧ fixed 2 lo lo hi true = 1/2 := by
  decide
end Backward

namespace Addmm
/- M03, Addmm.symbolic. A is 1×2, B is 2×1, and C has one entry.
   The two positional coefficients are beta (bias) then alpha (product).
   FC with the transposed weight computes the same two-term dot as A @ B. -/
abbrev Pair := Int × Int
def scale (k : Int) (v : Pair) : Pair := (k * v.1, k * v.2)
def dot (a b : Pair) : Int := a.1 * b.1 + a.2 * b.2

def buggy (bias : Int) (a b : Pair) (first second : Int) : Int :=
  let a := if first != 1 then scale first a else a
  let bias := if second != 1 then second * bias else bias
  dot a b + bias

def fixed (bias : Int) (a b : Pair) (beta alpha : Int) : Int :=
  alpha * dot a b + beta * bias

example : buggy 5 (1, 2) (2, 3) 2 3 = 31 ∧ fixed 5 (1, 2) (2, 3) 2 3 = 34 := by
  decide
end Addmm
end MathPilot
