from fractions import Fraction
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from py2lean import formal_verification as f


def test_bounded_statement():
    text = f.bounded_theorem('M15', [(1,2),(2,2)])
    assert text.count('subject') == 2 and 'by decide' in text


def test_model_first_replay():
    events=[]
    def evaluate(*args):
        events.append('model')
        return [(Fraction(0),Fraction(1))]
    def load(*args):
        events.append('python')
        return lambda row: 0
    with TemporaryDirectory() as tmp, patch.object(f,'grid',return_value=[(2,2)]), patch.object(f,'lean',return_value=''), patch.object(f,'evaluate_model',side_effect=evaluate), patch.object(f,'pilot_function',side_effect=load):
        r=f.verify_model('M15',Path('unused'),'0','1',Path(tmp),'test')
    assert events==['model','python']
    assert r['status']=='counterexample_reproduced' and r['python_executions']==1


def test_model_proof_does_not_claim_python():
    with TemporaryDirectory() as tmp, patch.object(f,'grid',return_value=[(1,1)]), patch.object(f,'lean',return_value=''), patch.object(f,'evaluate_model',return_value=[(Fraction(1),Fraction(1))]), patch.object(f,'pilot_function',side_effect=AssertionError):
        r=f.verify_model('M15',Path('unused'),'1','1',Path(tmp),'test')
    assert r['status']=='model_proved' and r['python_executions']==0


def test_zero_budget():
    with TemporaryDirectory() as tmp, patch.object(f,'grid',return_value=[(2,2)]), patch.object(f,'lean',return_value=''), patch.object(f,'evaluate_model',return_value=[(Fraction(0),Fraction(1))]), patch.object(f,'pilot_function',side_effect=AssertionError):
        r=f.verify_model('M15',Path('unused'),'0','1',Path(tmp),'test',0)
    assert r['status']=='model_counterexample_only' and r['python_executions']==0


def test_replay_preserves_native_types():
    def run(row):
        assert type(row[0]) is int
        return 0
    with TemporaryDirectory() as tmp, patch.object(f,'grid',return_value=[(2,2)]), patch.object(f,'lean',return_value=''), patch.object(f,'evaluate_model',return_value=[(Fraction(0),Fraction(1))]), patch.object(f,'pilot_function',return_value=run):
        assert f.verify_model('M15',Path('unused'),'0','1',Path(tmp),'test')['status']=='counterexample_reproduced'


def test_derived_model_ignores_old_witness():
    with TemporaryDirectory() as tmp:
        base=Path(tmp)
        (base/'proofs').mkdir()
        path=base/'proofs/test.lean'
        path.write_text(f.program_for('M15','0','1')+'theorem witness : False := by sorry\n')
        job={'id':'test','case':'M15'}
        with patch.object(f,'BASE',base):
            expr, provenance=f.load_expression(job,Path('unused'),{'test':{'lean_file':'proofs/test.lean'}})
        assert expr=='0' and provenance['model_origin']=='derived_model'
