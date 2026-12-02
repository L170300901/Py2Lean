import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (start : Rat) : Rat := if start > 1 ∨ start ≤ 0 then 0 else 1
