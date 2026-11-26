import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (cycle momentum : Rat) : Rat := if momentum = 1 then 1 else 0
def required (cycle momentum : Rat) : Rat := if cycle = 0 ∨ momentum = 1 then 1 else 0
theorem witness : subject (0 / 1 : Rat) (0 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (0 / 1 : Rat) (0 / 1 : Rat) ≠ required (0 / 1 : Rat) (0 / 1 : Rat) := by decide
