import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (batched target : Rat) : Rat := 1
def required (batched target : Rat) : Rat := batched
theorem witness : subject (0 / 1 : Rat) (0 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (0 / 1 : Rat) (0 / 1 : Rat) ≠ required (0 / 1 : Rat) (0 / 1 : Rat) := by decide
