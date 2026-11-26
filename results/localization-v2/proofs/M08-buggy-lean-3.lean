import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (transposed a b : Rat) : Rat := a
def required (transposed a b : Rat) : Rat := if transposed = 1 then b else a
theorem witness : subject (1 / 1 : Rat) (-1 / 1 : Rat) (0 / 1 : Rat) = (-1 / 1 : Rat) ∧ subject (1 / 1 : Rat) (-1 / 1 : Rat) (0 / 1 : Rat) ≠ required (1 / 1 : Rat) (-1 / 1 : Rat) (0 / 1 : Rat) := by decide
