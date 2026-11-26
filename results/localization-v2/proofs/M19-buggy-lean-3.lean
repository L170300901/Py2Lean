import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (code grad : Rat) : Rat := if code < 1 then grad else 0
def required (code grad : Rat) : Rat := if code < 2 then grad else 0
theorem witness : subject (1 / 1 : Rat) (-1 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (1 / 1 : Rat) (-1 / 1 : Rat) ≠ required (1 / 1 : Rat) (-1 / 1 : Rat) := by decide
