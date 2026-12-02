"""Offline external scalar case integration. Run only trusted local sources/adapters."""
import argparse
import json
import time
from fractions import Fraction
from pathlib import Path
from .custom_case import load, evaluate, parse
from .source_mapping import discover, mutate
from .general_proof_strategies import STRATEGIES
from .mathlib_backend import check_proof, run_lean


def observations(case, source, function):
    ns={'__name__':'custom_subject'}
    exec(compile(source,str(case.root/'source.py'),'exec'),ns)
    adapter={'__name__':'custom_adapter'}
    exec(compile((case.root/'adapter.py').read_text(),str(case.root/'adapter.py'),'exec'),adapter)
    values=[]
    for row in case.rows:
        args=tuple(int(x) if x.denominator==1 else x for x in row)
        values.append(Fraction(adapter['observe'](ns[function],args)))
    return values


def lean_values(case,spec,timeout):
    def arg(x): return f'({x.numerator} / {x.denominator} : ℚ)'
    program=spec.definitions()
    for row in case.rows:
        args=' '.join(map(arg,row))
        program+=f'\n#eval s!"{{subject {args}}} {{required {args}}}"\n'
    result=run_lean(program,timeout)
    if result['returncode']!=0: raise RuntimeError(result['output'])
    import json
    pairs = []

    for line in result['stdout'].splitlines():
        line = line.strip()

        if not line:
            continue

        if line.startswith('"') and line.endswith('"'):
            line = json.loads(line)

        values = line.split()

        if len(values) != 2:
            raise ValueError(
                f"Unexpected Lean output: {line!r}"
            )

        pairs.append(tuple(map(Fraction, values)))
    if len(pairs)!=len(case.rows) or any(len(p)!=2 for p in pairs): raise ValueError('Unexpected Lean evaluation output')
    return [p[0] for p in pairs],[p[1] for p in pairs]


def prove(spec,folder,rounds,timeout):
    attempts=[]
    for name,body in list(STRATEGIES.items())[:rounds]:
        program=spec.program(body.strip())
        result=check_proof(program,'correctness',timeout)
        attempts.append(dict(strategy=name,status=result['status'],output=result['output']))
        if result['proved']:
            (folder/'correctness.lean').write_text(program)
            return dict(proved=True,attempts=attempts)
    return dict(proved=False,attempts=attempts)


def assess(case,source,expr,function,folder,rounds,timeout):
    folder.mkdir(parents=True,exist_ok=True)
    spec=case.spec(expr)
    (folder/'model.lean').write_text(spec.definitions())
    actual=observations(case,source,function)
    expected=[evaluate(parse(case.expected,case.names),dict(zip(case.names,row))) for row in case.rows]
    model,required=lean_values(case,spec,timeout)
    bad=[i for i,(a,b) in enumerate(zip(actual,expected)) if a!=b]
    consistent=actual==model and expected==required
    proof=prove(spec,folder,rounds,timeout) if consistent else dict(proved=False,attempts=[])
    witness=None
    if consistent and bad:
        i=bad[0]; row=case.rows[i]; args=' '.join(f'({x.numerator} / {x.denominator} : ℚ)' for x in row)
        program=spec.definitions()+f'\ntheorem witness : valid_input {args} ∧ subject {args} ≠ required {args} := by\n  norm_num [valid_input, subject, required]\n'
        checked=check_proof(program,'witness',timeout)
        replay=observations(case,source,function)[i]
        if checked['proved'] and replay==actual[i] and replay!=expected[i]:
            witness=dict(inputs=list(map(str,row)),actual=str(replay),expected=str(expected[i]))
            (folder/'witness.lean').write_text(program)
    if proof['proved'] and bad: raise RuntimeError('Contradictory proof and observations')
    return dict(consistent=consistent,violations=bad,proof=proof,witness=witness,rows=len(case.rows))


def run(case,expr,function,out,rounds=9,timeout=15):
    out.mkdir(parents=True,exist_ok=False)
    source=(case.root/'source.py').read_text()
    original=assess(case,source,expr,function,out,rounds,timeout)
    maps=discover(source,expr,case.names); trials=[]
    if original['witness']:
        for m in maps:
            try: edit=mutate(source,expr,case.names,m)
            except ValueError: continue
            result=assess(case,edit['python_source'],edit['lean_expr'],function,out/f'mutation-{len(trials)}',rounds,timeout)
            trials.append(dict(edit=edit,result=result,supported=result['consistent'] and not result['violations'] and result['proof']['proved']))
    ranking=sorted({t['edit']['line'] for t in trials if t['supported']})
    status='translation_mismatch' if not original['consistent'] else 'bug_reproduced' if original['witness'] else 'scalar_model_proved' if original['proof']['proved'] else 'unresolved'
    report=dict(case=case.name,fingerprint=case.fingerprint,status=status,original=original,mappings=maps,trials=trials,ranking=ranking,new_api_calls=0)
    (out/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('case'); p.add_argument('--subject',required=True); p.add_argument('--function',required=True); p.add_argument('--rounds',type=int,default=9); p.add_argument('--timeout',type=int,default=15); a=p.parse_args()
    out=Path('results/custom-v824')/str(time.time_ns())
    r=run(load(a.case),a.subject,a.function,out,a.rounds,a.timeout)
    print(json.dumps(dict(status=r['status'],ranking=r['ranking'],original_violations=len(r['original']['violations']),supported_mutations=sum(t['supported'] for t in r['trials']),report=str(out/'report.json'),new_api_calls=0),indent=2))

if __name__=='__main__': main()
