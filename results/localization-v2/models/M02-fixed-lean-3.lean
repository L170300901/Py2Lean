import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (g noise lo hi : Rat) : Rat := g * noise
