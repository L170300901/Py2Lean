import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (code grad : Rat) : Rat := if code < 2 then grad else 0
