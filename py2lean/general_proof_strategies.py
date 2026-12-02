"""General proof strategies independent of benchmark labels."""

from types import MappingProxyType


STRATEGIES = MappingProxyType({

    "simplify": """
simp [subject, required, valid_input] at *
""",

    "arithmetic": """
unfold subject required
unfold valid_input at h_valid
linarith
""",

    "algebra": """
unfold subject required
ring
""",

    "conditional": """
unfold subject required
unfold valid_input at h_valid
simp_all [not_lt.mpr]
""",

    "split_conditions": """
unfold subject required
split <;> split <;> simp_all
""",

    "split_arithmetic": """
unfold subject required
split <;> split <;> simp_all <;> linarith
""",

    "logical_arithmetic": """
unfold subject required
split <;> split <;> simp_all <;>
  rcases ‹_ ∨ _› with h | h <;> linarith
""",

    "propositional": """
unfold subject required
split <;> split <;> simp_all <;> tauto
""",

    "normalize": """
norm_num [subject, required, valid_input] at *
"""

})


def validate_response(response):

    if not isinstance(response, dict):
        raise ValueError("Expected JSON object")

    if set(response) != {"strategy"}:
        raise ValueError("Unexpected response fields")

    strategy = response["strategy"]

    if not isinstance(strategy, str):
        raise ValueError("Invalid strategy type")

    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy")

    return {
        "strategy": strategy,
        "proof": STRATEGIES[strategy].strip()
    }
