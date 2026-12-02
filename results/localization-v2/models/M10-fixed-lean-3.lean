import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (k kw n scales : Rat) : Rat := if k = kw ∧ n = scales then 1 else 0
