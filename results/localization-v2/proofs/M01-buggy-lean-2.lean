import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (p g lr weight_decay : Rat) : Rat := p + lr * (g + weight_decay * p)
def required (p g lr weight_decay : Rat) : Rat := p - lr * (-g + weight_decay * p)
theorem witness : subject (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (1 / 1 : Rat) = (2 / 1 : Rat) ∧ subject (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (1 / 1 : Rat) ≠ required (1 / 1 : Rat) (0 / 1 : Rat) (1 / 1 : Rat) (1 / 1 : Rat) := by decide
