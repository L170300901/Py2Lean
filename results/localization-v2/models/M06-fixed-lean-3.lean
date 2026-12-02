import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (cycle momentum : Rat) : Rat := if cycle = 0 ∨ momentum = 1 then 1 else 0
