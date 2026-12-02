import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (upper diagonal : Rat) : Rat := if upper = 0 ∧ diagonal > 0 then 1 else 0
