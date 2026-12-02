import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (bias a0 a1 b0 b1 beta alpha : Rat) : Rat := beta * bias + alpha * (a0 * b0 + a1 * b1)
