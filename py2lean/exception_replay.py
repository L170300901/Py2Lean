
"""Collect exception evidence from bounded Python replay."""

import sys
import hashlib
from pathlib import Path
from fractions import Fraction
from collections import Counter
from functools import lru_cache

from .verify import grid, pilot_function
from .replay_baseline import executable_rule


@lru_cache(maxsize=128)
def collect_exceptions(case, source_path, source_hash):

    source = Path(source_path).resolve()

    actual_hash = hashlib.sha256(
        source.read_bytes()
    ).hexdigest()

    if actual_hash != source_hash:
        raise ValueError("Unexpected source revision")

    run = pilot_function(case, source)
    rule = executable_rule(case)

    failed_count = 0
    passed_count = 0

    failed_exceptions = Counter()
    passed_exceptions = Counter()

    details = []

    for row in grid(case):

        exceptions = []
        executed = set()

        def trace(frame, event, arg):

            if frame.f_code.co_filename != str(source):
                return None

            if event in ("call", "line"):
                executed.add(frame.f_lineno)

            elif event == "exception":

                exc_type, exc_value, _ = arg

                exceptions.append({
                    "line": frame.f_lineno,
                    "type": exc_type.__name__,
                    "message": str(exc_value)
                })

            return trace

        wanted = Fraction(rule(row))
        previous = sys.gettrace()

        try:
            sys.settrace(trace)
            actual = Fraction(run(row))
        finally:
            sys.settrace(previous)

        passed = actual == wanted

        exception_lines = {
            e["line"] for e in exceptions
        }

        if passed:
            passed_count += 1
            passed_exceptions.update(exception_lines)
        else:
            failed_count += 1
            failed_exceptions.update(exception_lines)

        details.append({
            "inputs": [str(v) for v in row],
            "expected": str(wanted),
            "actual": str(actual),
            "passed": passed,
            "executed": sorted(executed),
            "exceptions": exceptions
        })

    scores = {}

    for line in sorted(
        set(failed_exceptions) |
        set(passed_exceptions)
    ):

        fail_rate = (
            failed_exceptions[line] / failed_count
            if failed_count else 0.0
        )

        pass_rate = (
            passed_exceptions[line] / passed_count
            if passed_count else 0.0
        )

        scores[line] = max(
            0.0,
            fail_rate - pass_rate
        )

    return {
        "case": case,
        "source_hash": source_hash,
        "passed": passed_count,
        "failed": failed_count,
        "failed_exceptions": dict(failed_exceptions),
        "passed_exceptions": dict(passed_exceptions),
        "exception_scores": scores,
        "details": details
    }
