"""Fixed specification support for conditional proofs."""

from dataclasses import dataclass
import hashlib
import json


SELECTIVE_PRELUDE = """
import Mathlib.Data.Rat.Defs
import Mathlib.Tactic.Linarith
import Mathlib.Tactic.Ring
import Mathlib.Tactic.NormNum

set_option linter.unusedVariables false
"""


@dataclass(frozen=True)
class FormalSpec:

    case: str
    parameters: tuple
    subject: str
    required: str
    precondition: str = "True"
    parameter_type: str = "ℚ"
    return_type: str = "ℚ"

    @property
    def arguments(self):
        return " ".join(self.parameters)

    @property
    def fingerprint(self):

        payload = json.dumps(
            {
                "case": self.case,
                "parameters": self.parameters,
                "subject": self.subject,
                "required": self.required,
                "precondition": self.precondition,
                "parameter_type": self.parameter_type,
                "return_type": self.return_type
            },
            sort_keys=True,
            ensure_ascii=False
        )

        return hashlib.sha256(
            payload.encode("utf-8")
        ).hexdigest()

    def definitions(self):

        args = self.arguments
        ptype = self.parameter_type
        rtype = self.return_type

        return (
            SELECTIVE_PRELUDE
            + f"\ndef subject ({args} : {ptype}) "
              f": {rtype} := {self.subject}\n"
            + f"\ndef required ({args} : {ptype}) "
              f": {rtype} := {self.required}\n"
            + f"\ndef valid_input ({args} : {ptype}) "
              f": Prop := {self.precondition}\n"
        )

    def theorem_statement(self):

        args = self.arguments
        ptype = self.parameter_type

        return (
            f"theorem correctness ({args} : {ptype})\n"
            f"    (h_valid : valid_input {args}) :\n"
            f"    subject {args} = required {args} := by\n"
        )

    def program(self, proof_body):

        body = "\n".join(
            "  " + line
            for line in proof_body.strip("\n").splitlines()
        )

        return (
            self.definitions()
            + "\n"
            + self.theorem_statement()
            + body
            + "\n"
        )
