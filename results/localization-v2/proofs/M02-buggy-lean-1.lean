import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (g noise lo hi : Rat) : Rat := if hi - lo > 1/1000000 then g * noise else g * ((lo + hi) / 2)
def required (g noise lo hi : Rat) : Rat := g * noise
theorem witness : subject (1 / 1 : Rat) (1 / 4 : Rat) (1 / 4 : Rat) (524289 / 2097152 : Rat) = (1048577 / 4194304 : Rat) ∧ subject (1 / 1 : Rat) (1 / 4 : Rat) (1 / 4 : Rat) (524289 / 2097152 : Rat) ≠ required (1 / 1 : Rat) (1 / 4 : Rat) (1 / 4 : Rat) (524289 / 2097152 : Rat) := by decide
