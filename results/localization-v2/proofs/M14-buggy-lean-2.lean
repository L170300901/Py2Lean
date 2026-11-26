import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (negative magnitude : Rat) : Rat := if negative = 1 ∧ magnitude < 1 then 1 else 0
def required (negative magnitude : Rat) : Rat := if negative = 1 ∧ magnitude > 0 ∧ magnitude < 1 then 1 else 0
theorem witness : subject (1 / 1 : Rat) (0 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (1 / 1 : Rat) (0 / 1 : Rat) ≠ required (1 / 1 : Rat) (0 / 1 : Rat) := by decide
