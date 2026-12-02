"""Bounded static proof search for fixed formal specifications."""

import time

from .mathlib_backend import check_proof


BASIC_TACTICS = (
    "rfl",
    "simp [subject, required]",
)

EXTENDED_TACTICS = BASIC_TACTICS + (
    "simp [subject, required, valid_input] at *",
    "unfold subject required\nring",
    "unfold subject required\n"
    "unfold valid_input at h_valid\nlinarith",
    "unfold subject required\n"
    "unfold valid_input at h_valid\n"
    "simp_all [not_lt.mpr]",
    "unfold subject required\n"
    "split <;> split <;> simp_all <;> linarith",
)


def search(
    spec,
    extended=True,
    max_attempts=7,
    timeout=15,
    total_timeout=60
):

    tactics = (
        EXTENDED_TACTICS
        if extended
        else BASIC_TACTICS
    )

    fingerprint = spec.fingerprint
    attempts = []
    start = time.monotonic()

    for index, tactic in enumerate(
        tactics[:max_attempts], 1
    ):

        remaining = total_timeout - (
            time.monotonic() - start
        )

        if remaining <= 0:
            break

        if spec.fingerprint != fingerprint:
            raise RuntimeError(
                "Formal specification changed"
            )

        result = check_proof(
            spec.program(tactic),
            "correctness",
            timeout=min(timeout, remaining)
        )

        attempts.append({
            "attempt": index,
            "proof": tactic,
            "proved": result["proved"],
            "status": result["status"],
            "seconds": result["seconds"],
            "output": result["output"],
            "axioms": result["axioms"]
        })

        if result["proved"]:
            return {
                "case": spec.case,
                "fingerprint": fingerprint,
                "status": "proved",
                "proof": tactic,
                "attempts": attempts,
                "seconds": round(
                    time.monotonic() - start, 3
                ),
                "api_calls": 0
            }

    return {
        "case": spec.case,
        "fingerprint": fingerprint,
        "status": "unresolved",
        "proof": None,
        "attempts": attempts,
        "seconds": round(
            time.monotonic() - start, 3
        ),
        "api_calls": 0
    }
