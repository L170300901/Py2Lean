import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (negative magnitude : Rat) : Rat := if negative = 1 ∧ magnitude > 0 ∧ magnitude < 1 then 1 else 0
