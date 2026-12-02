# V9.1 controlled development benchmark

Run from project root after installing V9.0.1 and V9.0.2. No paid mode is exposed.

    python -m pytest -q tests/test_controlled_v91.py
    python -m py2lean.controlled_v91 --out results/controlled-v91/validation-01 --validate-only
    python -m py2lean.controlled_v91 --out results/controlled-v91/pilot-01

40 programs, 20 pairs. Levels 1–2 use scalar inputs and executable rational requirements. Levels 3–4 are deliberately out of the current input contract: their JSON domains contain arrays/tensors and requirements are natural language. They are not submitted to the scalar runner, including Gemini-only, because the existing runner loads a scalar case before dispatch. This is a framework coverage limitation, not a measured failure of each method. These are illustrative related variants, not independent historical bugs. Level 3 repeats a loop-bound bug with different multipliers; Level 4 repeats a reduction-axis bug with different offsets. Level 3/4 labels are authored, not empirically verified by this runner. Mock ranking contains ground truth; do not interpret accuracy as LLM performance. Ground truth is separate on disk but merged into the local runner manifest; existing runner does not pass labels into prompts. No API calls. Full grid validation occurs before evaluation and is not counted in method execution counts. Timings exclude mock preparation. Supported-only metrics include runtime errors as misses; all-case Top-1 counts unsupported bugs as misses. FPR is supported-only, never treats unsupported fixed cases as verified. Existing runner requires Z3 and Lean/Mathlib for full execution. Use a new output directory each run.
