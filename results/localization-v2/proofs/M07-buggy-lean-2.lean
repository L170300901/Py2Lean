import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (integral above : Rat) : Rat := if integral = 1 then 0 else 1
def required (integral above : Rat) : Rat := 1
theorem witness : subject (1 / 1 : Rat) (0 / 1 : Rat) = (0 / 1 : Rat) ∧ subject (1 / 1 : Rat) (0 / 1 : Rat) ≠ required (1 / 1 : Rat) (0 / 1 : Rat) := by decide
