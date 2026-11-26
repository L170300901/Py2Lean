import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (exponent : Rat) : Rat := 1
def required (exponent : Rat) : Rat := if exponent > 0 then 1 else -1
theorem witness : subject (-3 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (-3 / 1 : Rat) ≠ required (-3 / 1 : Rat) := by decide
