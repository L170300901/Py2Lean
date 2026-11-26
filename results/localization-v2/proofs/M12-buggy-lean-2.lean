import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (bound x : Rat) : Rat := if bound <= x then 1 else 0
def required (bound x : Rat) : Rat := if x > bound then 1 else 0
theorem witness : subject (-1 / 1 : Rat) (-1 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (-1 / 1 : Rat) (-1 / 1 : Rat) ≠ required (-1 / 1 : Rat) (-1 / 1 : Rat) := by decide
