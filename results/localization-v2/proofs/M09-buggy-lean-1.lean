import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (dims : Rat) : Rat := 1
def required (dims : Rat) : Rat := if dims < 0 then 0 else 1
theorem witness : subject (-2 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (-2 / 1 : Rat) ≠ required (-2 / 1 : Rat) := by decide
