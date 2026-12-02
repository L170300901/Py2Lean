import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (dims : Rat) : Rat := if dims < 0 then 0 else 1
