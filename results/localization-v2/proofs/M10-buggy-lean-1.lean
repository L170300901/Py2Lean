import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (k kw n scales : Rat) : Rat := 1
def required (k kw n scales : Rat) : Rat := if k = kw ∧ n = scales then 1 else 0
theorem witness : subject (1 / 1 : Rat) (1 / 1 : Rat) (1 / 1 : Rat) (2 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (1 / 1 : Rat) (1 / 1 : Rat) (1 / 1 : Rat) (2 / 1 : Rat) ≠ required (1 / 1 : Rat) (1 / 1 : Rat) (1 / 1 : Rat) (2 / 1 : Rat) := by decide
