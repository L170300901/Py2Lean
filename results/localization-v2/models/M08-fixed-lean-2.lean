import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (transposed a b : Rat) : Rat := if transposed = 1 then b else a
