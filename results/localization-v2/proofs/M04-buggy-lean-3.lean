import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (start : Rat) : Rat := if 0 ≤ start ∧ start ≤ 1 then 1 else 0
def required (start : Rat) : Rat := if 0 < start ∧ start ≤ 1 then 1 else 0
theorem witness : subject (0 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (0 / 1 : Rat) ≠ required (0 / 1 : Rat) := by decide
