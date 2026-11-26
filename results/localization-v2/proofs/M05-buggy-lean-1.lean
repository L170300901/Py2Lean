import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (grad variance : Rat) : Rat := if grad = 0 ∧ variance = 0 then 0 else 1
def required (grad variance : Rat) : Rat := 1
theorem witness : subject (0 / 1 : Rat) (0 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (0 / 1 : Rat) (0 / 1 : Rat) ≠ required (0 / 1 : Rat) (0 / 1 : Rat) := by decide
