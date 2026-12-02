"""Bounded proof refinement loop."""

import time

from .mathlib_backend import check_proof
from .proof_validator import validate_response


def refine(
    spec,
    proposer,
    initial_attempts=None,
    max_rounds=3,
    timeout=15,
    total_timeout=60,
    use_feedback=True,
    validator=validate_response
):

    fingerprint = spec.fingerprint
    attempts = []
    previous = list(initial_attempts or [])
    used = set()

    start = time.monotonic()

    for round_id in range(1, max_rounds + 1):

        remaining = total_timeout - (
            time.monotonic() - start
        )

        if remaining <= 0:
            break

        if spec.fingerprint != fingerprint:
            raise RuntimeError(
                "Formal specification changed"
            )

        context = {
            "case": spec.case,
            "fingerprint": fingerprint,
            "subject": spec.subject,
            "required": spec.required,
            "precondition": spec.precondition,
            "theorem": spec.theorem_statement(),
            "previous_proofs": [
                r.get("proof") for r in previous
            ],
            "used_strategies": sorted(used),
            "feedback": (
                previous[-1].get("output", "")
                if use_feedback and previous
                else ""
            )
        }

        response = proposer(context)

        try:
            proposal = validator(response)

        except ValueError as exc:
            attempts.append({
                "round": round_id,
                "status": "invalid_proposal",
                "error": str(exc)
            })
            continue

        strategy = proposal["strategy"]

        if strategy in used:
            attempts.append({
                "round": round_id,
                "strategy": strategy,
                "status": "duplicate_strategy"
            })
            continue

        used.add(strategy)

        remaining = total_timeout - (
            time.monotonic() - start
        )

        if remaining <= 0:
            break

        result = check_proof(
            spec.program(proposal["proof"]),
            "correctness",
            timeout=min(timeout, remaining)
        )

        record = {
            "round": round_id,
            "strategy": strategy,
            "proof": proposal["proof"],
            "proved": result["proved"],
            "status": result["status"],
            "output": result["output"],
            "axioms": result["axioms"],
            "seconds": result["seconds"]
        }

        attempts.append(record)
        previous.append(record)

        if result["proved"]:
            return {
                "case": spec.case,
                "fingerprint": fingerprint,
                "status": "proved",
                "proof": proposal["proof"],
                "attempts": attempts,
                "seconds": round(
                    time.monotonic() - start, 3
                )
            }

    return {
        "case": spec.case,
        "fingerprint": fingerprint,
        "status": "unresolved",
        "proof": None,
        "attempts": attempts,
        "seconds": round(
            time.monotonic() - start, 3
        )
    }
