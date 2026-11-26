# Advanced Sofware Engineering Final Project: Py2Lean

Py2Lean asks whether translating a PyTorch function into Lean can help locate a bug in its Python source. Given a function and a description of its expected behavior, it checks the translation against real Python executions, searches for an input that violates the requirement, and ranks the Python lines involved.

Currently, 20 samples are used for initial experiment.

## Reproduce the results locally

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

## How localization works

1. **Choose the behavior to observe.** Each case specifies a function, an input domain and a rule. For example, the LinearLR constructor should reject a starting factor of zero. The benchmark builder runs the original and repaired Python excerpts on identical inputs and saves both outputs. The separate frozen rule lets the localizer test the supplied revision without seeing its counterpart or the evaluator's fault-line labels. [Public rules](py2lean/localization/public_rules.json) · [Evaluator labels](py2lean/localization/line_labels.json)
2. **Translate and check.** Gemini receives the numbered Python source, the scope, the PyTorch API description and the frozen requirement. The Lean arm proposes a scalar Lean expression for the implementation and up to five suspicious lines. The checker requires the expression to match Python on every tested input. If a tested input also violates the rule, Lean must verify the concrete counterexample. [Checker and localizer](py2lean/localize.py)
3. **Rank the executed lines.** The localizer traces the passing and failing Python executions. It ranks lines by their Ochiai coverage score, adding a bonus of `0.5 / rank` for lines that Gemini proposed. A failed translation yields an unresolved result. A checked witness establishes the behavior of the model at that input. The source-line ranking is a hypothesis. [Individual rankings and witnesses](results/localization-v2/scores.json)
4. **Try a diagnostic change.** A follow-up tries small guard or literal changes at the top-ranked line and reruns the grid. For LinearLR, changing `start_factor < 0` to `start_factor <= 0` corrected the zero case and preserved the other five observations. The edit search produced a change that passed the grid for 6/20 bugs. [Edit generator](py2lean/diagnostic_edits.py) · [Attempted edits](results/localization-v2/diagnostic_edits.json)

The separation between a frozen requirement, a proposed model and an independent proof checker draws on AlphaProof Code. Py2Lean tests the connection between Python and Lean on finite inputs. [AlphaProof Code](https://google-deepmind.github.io/code-verification/)

## Study and results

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

## Gemini configuration

Only generation needs credentials. Copy the template once, then set `GEMINI_API_KEY` in the local `.env`. An exported environment variable takes precedence. [Configuration template](env.example)

```bash
cp -n env.example .env
python -m py2lean.localization_study estimate --budget 20
```

To send **missing** requests for the paired study, run `python -m py2lean.localization_study run --budget 20`. It checks the frozen plan, reserves spend before each call and resumes from saved receipts. The two study directories together hold all 240 receipts. The plan references each initial receipt at its original location. To generate a **new standalone** translation, preview a case with `python -m py2lean.gemini --case M01 --formalize`. Adding `--execute` sends one billable request and writes to `results/pilots/`. The paired study's budget applies to the study runner. [Study runner](py2lean/localization_study.py) · [Standalone generator](py2lean/gemini.py)

## Repository map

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