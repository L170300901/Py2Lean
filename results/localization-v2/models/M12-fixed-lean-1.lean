import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (bound x : Rat) : Rat := if bound < x then 1 else 0
