# Advanced Software Engineering Final Project: Py2Lean

Py2Lean investigates whether automatic formalization and machine-checked verification improve source-level fault localization in Python/PyTorch. The project compares LLM predictions, execution evidence, symbolic checking, and Lean 4 proofs of restricted behavioral models.

## Research questions

- **RQ1:** Does formal verification improve fault localization beyond LLM and execution-based methods?
- **RQ2:** How does applicability change as program complexity increases?

## System workflow

```mermaid
flowchart TD
    A[Python source, input assumptions, requirements] --> B[Gemini analysis]
    B --> C[Initial suspicious-line ranking]
    B --> D[Restricted behavioral model]
    A --> E[Python execution: coverage, exceptions, violations]
    D --> F[Behavioral consistency checking]
    E --> F
    E --> G[Diagnostic mutations and replay]
    F --> H[Symbolic checking or Lean verification]
    G --> H
    C --> I[Evidence-based ranking]
    G --> I
    H --> I
    I --> J[Ranked locations and verification evidence]
```

This is a conceptual workflow. Historical and controlled runners differ in their verification paths. A proof establishes a property of the formal model, not equivalence to arbitrary Python source. Failed proof search alone is not evidence of a bug.

## Final comparative evaluation

| Method | Evidence |
| --- | --- |
| Gemini | Direct LLM ranking |
| Execution | LLM ranking, coverage, exceptions, Python diagnostic mutations |
| Symbolic | Execution evidence and finite-domain symbolic checking |
| Proposed | Execution evidence and machine-checked Lean verification of behavioral models |

Historical Symbolic and Proposed share model-evaluation evidence; the comparison isolates the verification gate rather than independent end-to-end systems. Controlled Proposed also uses symbolic checking.

The final paid evaluation includes 20 historical PyTorch bugs and 20 controlled bugs, each with a fixed counterpart and three repetitions: 240 paired tasks and 960 method records.

### Historical benchmark

| Method | Top-1 | Top-3 | Top-5 | MRR | False alarms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini | 57/60 (95%) | 60/60 | 60/60 | 0.975 | 0/59 |
| Execution | 57/60 (95%) | 60/60 | 60/60 | 0.975 | 0/59 |
| Symbolic | 57/60 (95%) | 60/60 | 60/60 | 0.975 | 0/59 |
| Proposed | 57/60 (95%) | 60/60 | 60/60 | 0.975 | 0/59 |

Each method achieved 19/20 Top-1 hits in each repetition. One fixed M05 evaluation was generation-incomplete and excluded from the false-alarm denominator. These are per-evaluation metrics; the original study below uses an all-repetitions criterion.

### Controlled benchmark

| Method | L1: Scalar | L2: Logic | L3: Arrays/loops | L4: Tensors | Applicability |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini | 15/15 | 15/15 | 15/15 | 15/15 | 100% |
| Execution | 15/15 | 15/15 | 15/15 | 15/15 | 100% |
| Symbolic | 15/15 | 15/15 | N/A | N/A | 50% |
| Proposed | 15/15 | 15/15 | N/A | N/A | 50% |

Each level contains five bugs evaluated three times. N/A means unsupported by the current formalization implementation, not an incorrect localization. All supported controlled buggy evaluations achieved Top-1 hits. Lean proved 30/30 supported fixed behavioral models and 0/30 buggy models; the latter is not itself a proof of incorrectness. No false alarms were observed on completed supported fixed cases.

## Discussion and limitations

- **Limited headroom:** Gemini already achieves 95% Top-1 on historical cases. Benchmark simplicity and possible training exposure may contribute, but neither explanation has been causally established.
- **Verification versus localization:** A correct diagnostic model need not identify the actual faulty source line. Different mutations can satisfy the same restricted observations.
- **Overlapping evidence:** Of 629 historical Lean diagnostic candidate instances, 54 underwent proof search, 27 were proved and 27 remained unresolved. Proposed and Execution rankings were identical on all 60 historical buggy evaluations. Symbolic and Proposed rankings were identical on all 90 commonly supported buggy evaluations across both benchmarks.
- **Opposing ranking effects:** M05 was demoted from rank one to rank two after a guard mutation cleared the observed violation without repairing the annotated missing epsilon. M15 improved from rank two to rank one after exception evidence identified the problematic `view` operation. Each transition occurred in all three repetitions, before Lean changed any ranking.
- **Semantic coverage:** The current scalar abstraction does not support the controlled array, loop and tensor cases. This is an implementation limitation, not an inherent limitation of Lean.
- **Cost and validity:** The 420 recorded final API calls have an estimated known cost of $4.644876; three archived failed requests have unknown cost. Recorded method times exclude generation and are not comparable end-to-end runtimes. The benchmark was used during development, and independent generalization has not been established.

The results demonstrate model-level verification capability, but no incremental localization accuracy benefit from Lean on the evaluated cases. Future work should expand semantic coverage, use independent harder benchmarks, and investigate diagnostic mutations that distinguish causal defects from alternative ways to satisfy a specification.

## Setup (Linux / WSL)

The recorded environment used Python 3.9.25, PyTorch 2.8.0 CPU, Lean 4.17.0 and Mathlib v4.17.0. Python dependencies include NumPy, Matplotlib, Z3 and pytest. Install Python 3.9 and [elan](https://lean-lang.org/install/) first. From the repository root:

```bash
python3.9 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
elan toolchain install leanprover/lean4:v4.17.0
```

The requirements file should include the PyTorch CPU index if it pins `torch==2.8.0+cpu`. The recorded environment is Linux/WSL; other platforms have not been validated.

### Mathlib backend

Create a separate Mathlib project (do not overwrite an existing project):

```bash
mkdir -p ~/projects/py2lean-mathlib
cd ~/projects/py2lean-mathlib
```

For a new directory, create `lean-toolchain` containing:

```text
leanprover/lean4:v4.17.0
```

Create `lakefile.toml` containing:

```toml
name = "py2lean_mathlib"
version = "0.1.0"

[[require]]
name = "mathlib"
git = "https://github.com/leanprover-community/mathlib4.git"
rev = "v4.17.0"
```

```bash
lake update
lake exe cache get
export PY2LEAN_MATHLIB_ROOT="$HOME/projects/py2lean-mathlib"
cd ~/projects/advanced-swe-project  # adjust to your clone location
python -m pytest -q
```

## Reproduce final paper results without API calls

The saved final results belong in `results/final-comparative/final-paid-r123-complete/`. If they are not included in your clone, obtain the final results archive from the team and extract its contents into that directory. At minimum, the analysis script requires `results.json`, `proof_contribution.json` and `cost.json`.

```bash
python paper_analysis.py --input results/final-comparative/final-paid-r123-complete --out results/paper-analysis
python paper_analysis/export_tables.py
```

These commands analyze saved results and export figures/tables; they do not rerun the paid evaluation. See `results/paper-analysis/` for outputs.

## Run new evaluations

Start with a mock smoke test (no Gemini calls; mock accuracy is not empirical LLM performance):

```bash
python -m py2lean.final_comparative --dataset both --mode mock --repeats 1 --out results/final-comparative/new-mock
```

For a fresh paid evaluation, set `GEMINI_API_KEY` locally (never commit it). The recorded model was `gemini-4-neon`. Model availability and billing may change.

```bash
read -rsp "Gemini API key: " GEMINI_API_KEY; export GEMINI_API_KEY; echo
python -m py2lean.final_comparative --dataset both --mode paid --paid --repeats 3 --max-calls 420 --budget 35.00 --max-tokens 2048 --out results/final-comparative/new-paid
```

**Warning:** this sends billable requests. The budget is a reservation guard, not a guarantee of billed cost. Use a new output directory; do not overwrite the archived final results. See `evaluation/README_final_comparative.md` for runner details.

## Added components

| Path | Purpose |
| --- | --- |
| `cases/controlled/` | Controlled buggy/fixed programs, adapters, assumptions and requirements |
| `evaluation/` | Evaluation configuration and ground truth |
| `py2lean/final_comparative.py` | Final four-method evaluation runner |
| `py2lean/mathlib_backend.py` | Lean/Mathlib verification backend |
| `paper_analysis.py` | Final results analysis |
| `paper_analysis/` | Table export tools |
| `results/final-comparative/final-paid-r123-complete/` | Archived final evaluation |
| `tests/` | Regression tests |

---

# Initial study (original implementation)

Py2Lean asks whether translating a PyTorch function into Lean can help locate a bug in its Python source. Given a function and a description of its expected behavior, it checks the translation against real Python executions, searches for an input that violates the requirement, and ranks the Python lines involved.

This section documents the original two-method study, not the final four-method evaluation.

### Reproduce the results locally

First, please install the Lean Programming Language [https://lean-lang.org/install/](https://lean-lang.org/install/)

Run these commands from the repository root on Linux. The recorded study used Python 3.9, CPU tensor operations from PyTorch 2.8.0, and Lean 4.17.0. To set up a Python environment and install the Lean toolchain with elan:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install pytest
elan toolchain install leanprover/lean4:v4.17.0
```

With the dependencies installed, the following commands work offline using the saved API responses. They require no Gemini key.

```bash
python -m py2lean.localization_study score
python -m pytest -q
```

Scoring replays Python, checks the Lean witnesses and writes the summary, individual scores and diagnostic edits under `results/localization-v2/`. Add `--initial` to the score command to reproduce the original ten-case results offline with the original verifier and rules. Per-run grading times can vary. To check a single saved witness directly, or rebuild the dataset from the cached revision pairs, use:

```bash
lean +leanprover/lean4:v4.17.0 results/localization-v2/proofs/M04-buggy-lean-1.lean
python -m py2lean.pytorch_benchmark prepare
```

The dataset builder records the local PyTorch version and documentation. Add `--download` to `prepare` to refresh pinned public sources from GitHub and check their hashes. [Dataset index](py2lean/benchmark/index.json) · [Source revisions](py2lean/manifest.json)

### How localization works

1. **Choose the behavior to observe.** Each case specifies a function, an input domain and a rule. For example, the LinearLR constructor should reject a starting factor of zero. The benchmark builder runs the original and repaired Python excerpts on identical inputs and saves both outputs. The separate frozen rule lets the localizer test the supplied revision without seeing its counterpart or the evaluator's fault-line labels. [Public rules](py2lean/localization/public_rules.json) · [Evaluator labels](py2lean/localization/line_labels.json)
2. **Translate and check.** Gemini receives the numbered Python source, the scope, the PyTorch API description and the frozen requirement. The Lean arm proposes a scalar Lean expression for the implementation and up to five suspicious lines. The checker requires the expression to match Python on every tested input. If a tested input also violates the rule, Lean must verify the concrete counterexample. [Checker and localizer](py2lean/localize.py)
3. **Rank the executed lines.** The localizer traces the passing and failing Python executions. It ranks lines by their Ochiai coverage score, adding a bonus of `0.5 / rank` for lines that Gemini proposed. A failed translation yields an unresolved result. A checked witness establishes the behavior of the model at that input. The source-line ranking is a hypothesis. [Individual rankings and witnesses](results/localization-v2/scores.json)
4. **Try a diagnostic change.** A follow-up tries small guard or literal changes at the top-ranked line and reruns the grid. For LinearLR, changing `start_factor < 0` to `start_factor <= 0` corrected the zero case and preserved the other five observations. The edit search produced a change that passed the grid for 6/20 bugs. [Edit generator](py2lean/diagnostic_edits.py) · [Attempted edits](results/localization-v2/diagnostic_edits.json)

The separation between a frozen requirement, a proposed model and an independent proof checker draws on AlphaProof Code. Py2Lean tests the connection between Python and Lean on finite inputs. [AlphaProof Code](https://google-deepmind.github.io/code-verification/)

### Study and results

The sample contains **20 distinct PyTorch bugs from 20 upstream pull requests**. The initial ten cover optimizers, learning-rate schedules, backpropagation and matrix operations. The ten additions cover the norm gradient at zero, a strict distribution bound, sigmoid log-Jacobian stability, signed zero in `frac`, categorical sampling on an expanded batch, the rank of an unreduced loss, dropout at zero keep probability, matrix positive definiteness, a bfloat16 hardtanh gradient and the direction of a power transform. Each original and fixed pair has at least one input that distinguishes them. The fixed versions pass the expected rule on all **561 case/input combinations per revision**. A separate scan of 144 BugsInDLLs records identified three candidates awaiting review. [Source revisions and upstream PRs](py2lean/manifest.json) · [Observed outputs](py2lean/benchmark/evaluator/) · [BugsInDLLs selection](py2lean/benchmark/evaluator/bugsindlls.json)

Each method checked each version three times. Across 20 pairs, two revisions and two methods, this yields 240 model responses. The expanded study reuses the original 120 by matching the prompts, source revisions and generation settings. The plan pins each reused receipt by SHA-256. We count a bug once for Top-1 if the first ranked line matched a frozen evaluator label in **every** repetition. A missed or inconclusive repetition prevents that bug from earning the hit. Both methods received the same public information and token cap.

| Outcome across distinct bugs or fixes | Gemini reading Python | Gemini with Lean and execution traces |
| --- | ---: | ---: |
| Faulty line ranked first in all three repetitions | 19/20 | 17/20 |
| Faulty line in the first three in all repetitions | 20/20 | 18/20 |
| Faulty line in the first five in all repetitions | 20/20 | 18/20 |
| Fixed versions flagged at least once | 0/20 | 0/20 |
| Fixed versions with no alarm every time | 19/20 | 19/20 |
| Fixed versions with both no-alarm and inconclusive checks | 1/20 | 1/20 |
| Fixed versions with three inconclusive checks | 0/20 | 0/20 |
| Estimated API cost | $1.832475 | $2.090565 |

On the ten additions alone, Python ranked the faulty line first every time for **9/10** and Lean with traces did so for **7/10**. Both methods scored 10/10 on the initial cohort. Lean checked a witness in all three repetitions for **19/20** across the full dataset. A witness verifies the translated observation at one concrete input. Identifying the responsible Python line is scored separately. [Case breakdown](results/localization-v2/summary.json) · [Individual checks and proof paths](results/localization-v2/scores.json)

One case shows why finding a violation and locating its source are separate results. For the power transform (M20), all three Lean witnesses show that the old implementation reports an increasing function for a negative exponent. Gemini identified the faulty class attribute `sign = +1` each time. The final ranker considers lines executed while observing an instance, so it dropped the class attribute, which Python had already initialized when loading the excerpt. [Faulty declaration](py2lean/inputs/M20/source.py#L8) · [Checked counterexample](results/localization-v2/proofs/M20-buggy-lean-1.lean) · [Rankings](results/localization-v2/scores.json)

Both methods gave no alarm on all three attempts for 19 fixed versions. For the remaining fixed version, RAdam (M05), Python gave one no-alarm verdict and two incomplete responses. The Lean method confirmed agreement on the grid twice and returned one incomplete response. [Per-case outcomes](results/localization-v2/summary.json)

The Python coverage-only baseline ranked a labeled line first for 2/20 bugs and in the first five for 13/20. The study selects small, reproducible historical fixes. The project supplies the rules and derives fault labels from upstream changes. Independent label review remains open. Three of the initial cases were used during development. A fixed version passing all our inputs can still receive an inconclusive Lean result when the translation fails. The results apply to the stated input grids and scalar observations. [Experiment plan](results/localization-v2/plan.json) · [Coverage baseline](py2lean/replay_baseline.py) · [Initial receipts](results/localization-v1/calls/) · [New receipts](results/localization-v2/calls/)

### Gemini configuration

Only generation needs credentials. Copy the template once, then set `GEMINI_API_KEY` in the local `.env`. An exported environment variable takes precedence. [Configuration template](env.example)

```bash
cp -n env.example .env
python -m py2lean.localization_study estimate --budget 20
```

To send **missing** requests for the paired study, run `python -m py2lean.localization_study run --budget 20`. It checks the frozen plan, reserves spend before each call and resumes from saved receipts. The two study directories together hold all 240 receipts. The plan references each initial receipt at its original location. To generate a **new standalone** translation, preview a case with `python -m py2lean.gemini --case M01 --formalize`. Adding `--execute` sends one billable request and writes to `results/pilots/`. The paired study's budget applies to the study runner. [Study runner](py2lean/localization_study.py) · [Standalone generator](py2lean/gemini.py)

### Repository map

| Path | Contents |
| --- | --- |
| [py2lean/](py2lean/) | Python package containing the localizer, Lean checker, replay adapters, dataset builder and experiment runners. |
| [py2lean/inputs/](py2lean/inputs/), [reference/](py2lean/reference/), [localization/](py2lean/localization/) | Original source excerpts, repaired excerpts and hand-written reference model, and frozen study rules and labels, respectively. |
| [py2lean/benchmark/](py2lean/benchmark/), [data/bugsindlls/](data/bugsindlls/) | Prepared public inputs and evaluator outputs, plus the pinned upstream catalog, tests, checksums and notices used to rebuild them. |
| [results/localization-v2/](results/localization-v2/) | The 20-case plan and results, 120 new call receipts, generated Lean models, proofs, scores and diagnostic edits. |
| [results/localization-v1/](results/localization-v1/) | The first ten cases’ 120 receipts, original results and archived verifier inputs needed for offline reproduction. |
| [results/pilots/](results/pilots/), [results/external/](results/external/) | Saved runs from the early math pilots and the separate VeriBench and Vericoding comparison. |
| [tests/](tests/), [reproduction/](reproduction/), [scripts/](scripts/), [experiments/](experiments/) | Regression tests and the original BugsInDLLs preparation tools, replay runner and first helper example. |
| [draft/paper.tex](draft/paper.tex), [proposal/](proposal/), [research/](research/) | Course proposal body, earlier pitch and supporting literature review. The root Makefile builds the earlier pitch and reviews. |