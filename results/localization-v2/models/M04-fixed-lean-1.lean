import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (start : Rat) : Rat := if 0 < start ∧ start ≤ 1 then 1 else 0
