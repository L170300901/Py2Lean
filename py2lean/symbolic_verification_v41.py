"""V4.1 solver-assisted symbolic-first formal verification."""
import argparse
import hashlib
import json
import time
from fractions import Fraction
from pathlib import Path
import subprocess
from .localize import CONFIG, ROOT, PRELUDE, definition, parse_answer
from .verify import INTERFACES, grid, lean, pilot_function, rat

BASE = ROOT.parent / 'results/localization-v2'
OUT = ROOT.parent / 'results/formal-v41'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def program_for(case, expr, expected):
    return PRELUDE + definition(case, 'subject', expr) + definition(case, 'required', expected)


def bounded_theorem(case, rows):
    # Explicit conjunction proves every tuple in the frozen finite domain.
    # No extrapolation to arbitrary Rat inputs is implied.
    clauses = [f'(subject {a} = required {a})' for a in
               (' '.join(map(rat, row)) for row in rows)]
    if not clauses:
        raise ValueError('Empty domain')
    return 'theorem bounded_correctness :\n  ' + ' ∧\n  '.join(clauses) + ' := by decide\n'


def symbolic_theorem(case):
    names = INTERFACES[case].parameters
    return (f'theorem scalar_identity ({names} : Rat) : '
            f'subject {names} = required {names} := by\n'
            '  first | rfl | simp [subject, required]\n')


def evaluate_model(program, rows):
    args = [' '.join(map(rat, row)) for row in rows]
    commands = [f'#eval s!"{{subject {a}}} {{required {a}}}"' for a in args]
    values = [tuple(map(Fraction, json.loads(s).split()))
              for s in lean(program + '\n'.join(commands)).splitlines() if s.startswith('"')]
    if len(values) != len(rows) or any(len(v) != 2 for v in values):
        raise ValueError('Incomplete Lean evaluation')
    return values


def verify_model(case, source, expr, expected, out, job_id, budget=1):
    rows = [tuple(r) for r in grid(case)]
    program = program_for(case, expr, expected)
    record = dict(status='unresolved', domain_size=len(rows), python_executions=0,
                  lean_model_evaluations=0, symbolic_identity='not_attempted',
                  bounded_proof='not_attempted', replay=[])
    start = time.monotonic()
    def check(name, theorem):
        path = out / f'{job_id}-{name}.lean'
        path.write_text(program + theorem)
        try:
            lean(program + theorem)
            return True
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            record[name + '_error'] = str(exc)[:2400]
            return False
    try:
        # Stronger, unrestricted scalar identity is optional, not the benchmark contract.
        record['symbolic_identity'] = 'proved' if check('symbolic', symbolic_theorem(case)) else 'unresolved'

        # V4: A proved universal identity implies equality
        # on every input in the finite benchmark domain.
        if record['symbolic_identity'] == 'proved':
            record.update(
                status='model_proved',
                verification_method='symbolic',
                proof_scope='all_rational_inputs',
                bounded_proof='not_needed',
                model_violations=0
            )
            return record

        # Solver proposes a candidate; Lean independently checks actual values.
        from .symbolic_constraints import search
        record.update(solver_calls=0, solver_status='not_attempted',
                      solver_candidate_evaluations=0, fallback_used=False)
        try:
            candidate, info = search(INTERFACES[case].parameters, expr, expected, rows)
            record.update(info)
            if candidate is not None:
                record['solver_candidate_evaluations'] = 1
                actual, required = evaluate_model(program, [candidate])[0]
                args = ' '.join(map(rat, candidate))
                theorem = (f'theorem witness : subject {args} = {rat(actual)} ∧ '
                           f'subject {args} ≠ required {args} := by decide\n')
                if actual != required and check('solver-witness', theorem):
                    record.update(verification_method='solver', status='model_counterexample_only',
                                  model_violations=None)
                    if budget == 0:
                        return record
                    run = pilot_function(case, source)
                    record['python_executions'] += 1
                    observed = Fraction(run(candidate))
                    record['replay'].append(dict(inputs=list(map(str,candidate)), model=str(actual),
                                                 expected=str(required), python=str(observed)))
                    record['status'] = ('counterexample_reproduced' if observed == actual and observed != required
                                        else 'translation_mismatch')
                    # Do not spend extra Python budget or hide a translation mismatch.
                    return record
                record['solver_rejection'] = 'Lean candidate validation failed'
        except (ImportError, ValueError, KeyError, TypeError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            if record['python_executions']:
                raise
            record['solver_error'] = str(exc)[:2400]
        record['fallback_used'] = True

        # Fallback when symbolic proof is unresolved.
        record['verification_method'] = 'finite_grid'
        record['lean_model_evaluations'] = len(rows)  # attempted evaluations
        values = evaluate_model(program, rows)
        bad = [i for i, (actual, required) in enumerate(values) if actual != required]
        record['model_violations'] = len(bad)
        if not bad:
            record['bounded_proof'] = 'proved' if check('bounded', bounded_theorem(case, rows)) else 'unresolved'
            record['status'] = 'model_proved' if record['bounded_proof'] == 'proved' else 'unresolved'
            # No claim about Python correctness without translation validation.
            return record
        record['status'] = 'model_counterexample_only'
        run = None
        for i in bad[:budget]:
            args = ' '.join(map(rat, rows[i]))
            actual, required = values[i]
            theorem = (f'theorem witness : subject {args} = {rat(actual)} ∧ '
                       f'subject {args} ≠ required {args} := by decide\n')
            if not check(f'witness-{i}', theorem):
                continue
            if run is None:
                run = pilot_function(case, source)
            record['python_executions'] += 1
            observed = Fraction(run(rows[i]))
            record['replay'].append(dict(inputs=list(map(str, rows[i])), model=str(actual),
                                         expected=str(required), python=str(observed)))
            if observed == actual and observed != required:
                record['status'] = 'counterexample_reproduced'
                break
            record['status'] = 'translation_mismatch'
        return record
    except (ValueError, OSError, TypeError, RuntimeError, subprocess.TimeoutExpired) as exc:
        record.update(status='replay_error' if record['python_executions'] else 'verification_error', error=str(exc)[:2400])
        return record
    finally:
        record['seconds'] = round(time.monotonic() - start, 3)


class ModelLoadError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def load_expression(job, source, scores):
    """Use original receipt or its recorded derived model; never reuse proofs."""
    path = BASE / 'calls' / (job['id'] + '.json')
    if path.exists():
        call = json.loads(path.read_text())
        if call['status'] != 'completed':
            raise ModelLoadError('generation_incomplete', 'Original model generation incomplete')
        if digest(call['prompt'].encode()) != job['prompt_sha256']:
            raise ValueError('Frozen prompt changed')
        expr = parse_answer(call['answer'], source.read_text())['expr']
        kind = 'original_receipt'
    else:
        score = scores.get(job['id'], {})
        if score.get('call_status') == 'incomplete':
            raise ModelLoadError('generation_incomplete', 'Original model generation incomplete')
        relative = score.get('lean_file')
        if relative not in ('models/'+job['id']+'.lean', 'proofs/'+job['id']+'.lean'):
            raise ModelLoadError('model_missing', 'No recorded model artifact')
        path = BASE / relative
        if not path.is_file():
            raise ModelLoadError('model_missing', str(path))
        from .verify import ScalarInterface, implementation
        interface = ScalarInterface('subject', INTERFACES[job['case']].parameters)
        expr = implementation(path.read_text(), interface).partition(':=')[2].strip()
        kind = 'derived_model'
    definition(job['case'], 'subject', expr)
    return expr, dict(model_origin=kind, model_path=str(path.relative_to(BASE)),
                      model_sha256=digest(path.read_bytes()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases', nargs='+', choices=sorted(INTERFACES))
    p.add_argument('--repeat', type=int, choices=[1,2,3])
    p.add_argument('--budget', type=int, default=1, help='Maximum Python witness replays per job')
    p.add_argument('--plan', action='store_true')
    args = p.parse_args()
    if args.budget < 0:
        p.error('budget must be nonnegative')
    plan = json.loads((BASE/'plan.json').read_text())
    rules_path = CONFIG/'public_rules.json'
    if digest(rules_path.read_bytes()) != plan['frozen']['localization/public_rules.json']:
        raise ValueError('Frozen requirements changed')
    rules = json.loads(rules_path.read_text())
    scores = {r['id']: r for r in json.loads((BASE/'scores.json').read_text())}
    jobs = sorted((j for j in plan['jobs'] if j['method']=='lean' and
                   (not args.cases or j['case'] in args.cases) and
                   (not args.repeat or j['repeat']==args.repeat)), key=lambda j:j['id'])
    print('Jobs:', len(jobs), 'Python budget per job:', args.budget, 'New API calls: 0')
    if args.plan:
        for j in jobs: print(j['id'])
        return
    from shutil import which
    if not which('lean'):
        p.error('Lean executable not found; activate the original WSL environment')
    out = OUT / ('-'.join(sorted(args.cases or ['all'])) + f'-r{args.repeat or "all"}-b{args.budget}')
    out.mkdir(parents=True, exist_ok=True)
    records = []
    for j in jobs:
        try:
            source = ROOT / j['source']
            if digest(source.read_bytes()) != j['source_sha256']:
                raise ValueError('Frozen source changed')
            expr, provenance = load_expression(j, source, scores)
            result = verify_model(j['case'], source, expr, rules[j['case']]['expected'], out, j['id'], args.budget)
            result.update(provenance)
        except ModelLoadError as exc:
            result = dict(status=exc.status, error=str(exc), python_executions=0)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            result = dict(status='model_load_error', error=str(exc), python_executions=0)
        result.update(id=j['id'], case=j['case'], version=j['version'], repeat=j['repeat'])
        records.append(result)
        print(j['id'], result['status'], 'Python:', result['python_executions'], flush=True)
        (out/'report.json').write_text(json.dumps(records, indent=2))
    from collections import Counter
    summary = {v:dict(Counter(r['status'] for r in records if r['version']==v)) for v in ('buggy','fixed')}
    print(json.dumps(summary, indent=2)); print('Results:', out)


if __name__ == '__main__':
    main()
