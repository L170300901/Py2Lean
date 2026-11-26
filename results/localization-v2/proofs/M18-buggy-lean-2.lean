import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (upper diagonal : Rat) : Rat := if diagonal > 0 then 1 else 0
def required (upper diagonal : Rat) : Rat := if upper = 0 ∧ diagonal > 0 then 1 else 0
theorem witness : subject (-1 / 1 : Rat) (1 / 1 : Rat) = (1 / 1 : Rat) ∧ subject (-1 / 1 : Rat) (1 / 1 : Rat) ≠ required (-1 / 1 : Rat) (1 / 1 : Rat) := by decide
