
from py2lean import symbolic_verification as v4


def test_symbolic_success_skips_grid(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(
        v4, "grid",
        lambda case: [(1, 1), (2, 2)]
    )

    monkeypatch.setattr(
        v4, "program_for",
        lambda *args: ""
    )

    monkeypatch.setattr(
        v4, "symbolic_theorem",
        lambda case: "theorem test : True := by trivial"
    )

    monkeypatch.setattr(
        v4, "lean",
        lambda program: ""
    )

    def forbidden(*args, **kwargs):
        raise AssertionError(
            "Unnecessary execution after symbolic proof"
        )

    monkeypatch.setattr(
        v4, "evaluate_model", forbidden
    )

    monkeypatch.setattr(
        v4, "pilot_function", forbidden
    )

    result = v4.verify_model(
        "M15",
        tmp_path / "source.py",
        "1",
        "1",
        tmp_path,
        "test-symbolic",
        budget=1
    )

    assert result["status"] == "model_proved"
    assert result["symbolic_identity"] == "proved"
    assert result["bounded_proof"] == "not_needed"
    assert result["verification_method"] == "symbolic"
    assert result["python_executions"] == 0
    assert result["lean_model_evaluations"] == 0


def test_symbolic_failure_uses_fallback(
    monkeypatch, tmp_path
):
    from fractions import Fraction

    monkeypatch.setattr(
        v4, "grid",
        lambda case: [(1, 1)]
    )

    monkeypatch.setattr(
        v4, "program_for",
        lambda *args: ""
    )

    monkeypatch.setattr(
        v4, "symbolic_theorem",
        lambda case: "SYMBOLIC"
    )

    def fake_lean(program):
        if program == "SYMBOLIC":
            raise ValueError("Unsolved goal")
        return ""

    monkeypatch.setattr(
        v4, "lean", fake_lean
    )

    monkeypatch.setattr(
        v4, "evaluate_model",
        lambda *args: [
            (Fraction(1), Fraction(1))
        ]
    )

    result = v4.verify_model(
        "M15",
        tmp_path / "source.py",
        "1",
        "1",
        tmp_path,
        "test-fallback",
        budget=1
    )

    assert result["status"] == "model_proved"
    assert result["symbolic_identity"] == "unresolved"
    assert result["bounded_proof"] == "proved"
    assert result["verification_method"] == "finite_grid"
    assert result["lean_model_evaluations"] == 1
    assert result["python_executions"] == 0
