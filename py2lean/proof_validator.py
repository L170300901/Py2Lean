"""Restricted proof strategy validator."""

from types import MappingProxyType


STRATEGIES = MappingProxyType({
    "simplify": """
simp [subject, required, valid_input] at *
""",

    "linear_arithmetic": """
unfold subject required
unfold valid_input at h_valid
linarith
""",

    "conditional_simplify": """
unfold subject required
unfold valid_input at h_valid
simp_all [not_lt.mpr]
""",

    "propositional_cases": """
unfold subject required
split <;> split <;> simp_all
""",

    "interval_cases": """
unfold subject required
by_cases h1 : 0 < start
· by_cases h2 : start ≤ 1
  · simp [h1, h2, not_lt.mpr h2, not_le.mpr h1]
  · simp [h1, h2, lt_of_not_ge h2]
· simp [h1, le_of_not_gt h1]
"""
})


def validate_response(response):

    if not isinstance(response, dict):
        raise ValueError("Response must be a dictionary")

    if set(response) != {"strategy"}:
        raise ValueError("Unexpected response fields")

    strategy = response["strategy"]

    if not isinstance(strategy, str):
        raise ValueError("Invalid strategy type")

    if strategy not in STRATEGIES:
        raise ValueError(
            f"Unknown proof strategy: {strategy}"
        )

    return {
        "strategy": strategy,
        "proof": STRATEGIES[strategy].strip()
    }
