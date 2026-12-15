"""Re-bind the private projection to one explicit W1 pair. Run the final scope check before dispatch."""
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import frozen
from policy import adapter, sha, need

RUNS={'ist9be03dc47c97':dict(window=1, guarded='a', seeds=[210442,211159]),
      'istef5f72e01c1a':dict(window=2, guarded='b', seeds=[210442,211159])}
PLAN=sha((HERE/'W1.md').read_bytes())
PAIR='0f057fedcc160d6b96947820e404177a57977152ff3adc97f5df6fdefa0bfbed'
FILE='e2939b91ae4f40058e34a77a622482d77fcae7244fff5bbf0745860e0bcec75b'
JOBS={210442:'db079d540872b460dbabfdcbddf4df265d0854513c4f13303665cf177356a6b9',
      211159:'582c0a19ab37627406307eb17ed2e2b6b709620bda138a934f2cf782dedc0399'}


def forward_verifier(source):
    """Move the original assertion to a shared function. Replace only its registry predicate."""
    once=adapter()['once']
    start=source.index("    need(manifest['schema']==")
    stop=source.index("    need(inventory(root/'source')",start)
    original=source[start:stop]
    updated=once(original,"e['registry']['set'].startswith('ctxdev-')",
                 "(e['registry']['set']=='n8dev02' and s.key(e['registry'])=="+repr(PAIR)+
                 " and e['seeds']==[210442,211159])")
    source=once(source,original,'    observation_scope(manifest, fixture, e, s)\n')
    return once(source,'def verify(t, pin, fixture, approval=None):',
                'def observation_scope(manifest, fixture, e, s):\n'+updated+
                '\n\ndef verify(t, pin, fixture, approval=None):')


def precheck(d, v, e, spec):
    from copy import deepcopy
    import runpy
    # Exact archived routine. Use the new candidate's real observation, plan and published contracts.
    scope=runpy.run_path(str(d/'source/verify.py'))['observation_scope']
    obs=spec.load(d/'observation.json',v['observation'])
    engine=spec.load(d/'engine.json')
    def check(m,plan):
        scope(m,False,plan,spec)
        spec.validate(plan,engine)
    check(obs,e)
    for k in ('oldPrefix','otherSet','wrongSub','wrongTarget','order','role','fixture','training','lane'):
        plan,m=deepcopy(e),deepcopy(obs)
        reg=plan['registry']
        if k=='oldPrefix':
            reg['set']='ctxdev-w107'
        elif k=='otherSet':
            reg['set']='n8dev01'
        elif k=='wrongSub':
            reg['openings'][0]['sub']='0'*64
        elif k=='wrongTarget':
            reg['openings'][0]['fixture']['target']+=1
        elif k=='order':
            plan['seeds'].reverse()
        elif k=='role':
            plan['lanes']['a']['role']='N'
        elif k=='fixture':
            m['fixture']=True
        elif k=='training':
            m['training']=True
        elif k=='lane':
            plan['study']['guarded']='b' if plan['study']['guarded']=='a' else 'a'
        plan['allow']=spec.key(reg)
        m['evaluation']=spec.key(plan)
        try:
            check(m,plan)
        except ValueError as ex:
            need(str(ex)==('lane or seed order' if k=='lane' else 'observation scope'),'unrelated rejection '+k)
        else:
            raise ValueError('unblocked '+k)
    return 9


def generate():
    files=frozen.generate()
    old=json.loads((HERE/'matrix.json').read_bytes())
    once=adapter()['once']
    text=files['intent_spec.py']
    for a,b in [(repr(old),repr(RUNS)),(sha((HERE/'PLAN.md').read_bytes()),PLAN),
                ('[210058,210398]','[210442,211159]'),
                ('adb035cd65b06b77485749b8de122ec1c41d699683b0207dd4e9a537bbc09251',PAIR),
                (text[text.index('extra={'):text.index("    if job['seed'] in extra:")],'extra='+repr(JOBS)+'\n')]:
        text=once(text,a,b)
    files['intent_spec.py']=text
    text=files['window.py']
    for a,b in [
        ("import intent_spec as gate", """import intent_spec as gate
sys.path.insert(0,str(ROOT/'intent_stability'))
from layout import forward_verifier"""),
        ("'intent_stability/PLAN.md',", "'intent_stability/W1.md', 'intent_stability/layout.py', 'eval_splits/openings-02.json',"),
        ("pins['intent_stability/PLAN.md']", "pins['intent_stability/W1.md']"),
        ('eval_splits/openings-01.json','eval_splits/openings-02.json'),
        ('9a05ac0f36d012758c842a3604cae43cdf53a3eb6012ec50b15a4d650386e549',FILE),
        ('a = super().verifier()', 'a = forward_verifier(super().verifier())')]:
        text=once(text,a,b)
    files['window.py']=text
    files['verify_gate.py']=once(files['verify_gate.py'],
        "pins['intent_stability/PLAN.md']", "pins['intent_stability/W1.md']")
    files['preflight.py']=once(once(files['preflight.py'],'    diagnostic.check(test, v, e)',
        "    diagnostic.check(test, v, e)\n    from layout import precheck\n    negative_scope=precheck(d,v,e,spec)"),
        'return dict(request=request, study=', 'return dict(request=request,scopeDenied=negative_scope, study=')
    return files


if __name__=='__main__':
    import types
    writer=types.FunctionType(frozen.issue.__code__,dict(vars(frozen),generate=generate))
    writer(Path(sys.argv[1]))
