import Std.Internal.Rat
open Std.Internal (Rat)
set_option linter.unusedVariables false
def subject (p g lr weight_decay : Rat) : Rat := p - lr * (-g + weight_decay * p)
