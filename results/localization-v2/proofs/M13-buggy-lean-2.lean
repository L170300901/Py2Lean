import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (x : Rat) : Rat := if x = -100 ∨ x = 100 then 0 else 1
def required (x : Rat) : Rat := 1
theorem witness : subject (-100 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (-100 / 1 : Rat) ≠ required (-100 / 1 : Rat) := by decide
