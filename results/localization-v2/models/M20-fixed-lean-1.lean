import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (exponent : Rat) : Rat := if exponent > 0 then 1 else -1
