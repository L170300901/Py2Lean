import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (bias a0 a1 b0 b1 beta alpha : Rat) : Rat := alpha * bias + beta * (a0 * b0 + a1 * b1)
def required (bias a0 a1 b0 b1 beta alpha : Rat) : Rat := beta * bias + alpha * (a0*b0 + a1*b1)
theorem witness : subject (0 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (0 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) ≠ required (0 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) := by decide
