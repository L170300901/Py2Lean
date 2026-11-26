import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (draws batch : Rat) : Rat := if draws = 1 ∨ batch = 1 then 1 else 0
def required (draws batch : Rat) : Rat := 1
theorem witness : subject (2 / 1 : Rat) (2 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (2 / 1 : Rat) (2 / 1 : Rat) ≠ required (2 / 1 : Rat) (2 / 1 : Rat) := by decide
