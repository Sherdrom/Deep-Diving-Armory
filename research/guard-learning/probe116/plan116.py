"""Plan trust and offline import. A digest supplied on the CLI is never execution permission."""
import json,hashlib,sys,shutil
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'policy110'))
import head
from head import encode,digest,need,sha

ANCHOR='46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'
SYNTHETIC='a578ed5d5fcee05285f698c74e6321e98572834bf18565162191010fb8b56349'
TESTS={'eight':'339220de52146bc74dca8feed36a8e9f1c954afed127ffa590d19d4645f9ee27',
       'nine':'abf0208e9b5dcc0bed9ac8a75978fe29f0f2b2db8acb4a4bca3218a150a45edf',
       'clock':'61fdb60e35202d5a71de6b1d3ae5af2659fcb8f1c0681004e2ca0578a35245e4'}
# A future reviewed release pins approved run plans here, never in user-provided input.
NATIVE=frozenset()
B=SimpleNamespace()

def read(path):
    raw=path.read_bytes()
    obj=json.loads(raw,object_pairs_hook=head.strict)
    need(encode(obj)==raw,'noncanonical '+path.name)
    return obj

def plan(scope,source,jobs,cp):
    job,=jobs
    return dict(schema='probe-plan/116',scope=scope,source=source,job=digest(jobs),episode=job['episode'],
                state=digest(cp),model=cp['policy'],previous=cp['previous'],parent=cp['model']['parent'],
                step=cp['step'],cursor=cp['cursor'],seed=cp['seed'])

def chain(cp,model,parent):
    head.restore(parent,ANCHOR)
    head.restore(cp,digest(cp))
    need(encode(model)==encode(cp['model']) and cp['policy']==digest(model),'full model')
    need(type(cp['seed']) is int and cp['seed']==parent['seed']==head.SEED and cp['cursor']<2**63-1
         and encode(cp['optimizer'])==encode(parent['optimizer']),'seed or optimizer')
    if digest(cp)!=ANCHOR:
        need(cp['previous']==ANCHOR and model['parent']==parent['policy'] and cp['step']==parent['step']+1
             and cp['cursor']>parent['cursor'] and cp['model']['base']==parent['model']['base'],'parent chain')

def inspect(p,scope,expected):
    r=read(p/'plan.json')
    need(expected==digest(r),'external plan pin')
    jobs=read(p/'jobs.json')
    model,cp,parent=[read(p/(k+'.json')) for k in ('policy','state','parent')]
    chain(cp,model,parent)
    need(encode(r)==encode(plan(scope,r['source'],jobs,cp)) and r['episode'] and
         r['episode'].startswith('fixture-')==(scope=='fixture'),'plan binding')
    need(jobs[0]['seed']==27255 and jobs[0]['mode']=='N' and jobs[0]['lifeRule']=='n8-single-life/1','job scope')
    if scope=='native':
        need(r['source']=='native-reviewed' and r['model']!=SYNTHETIC and r['state']!=ANCHOR,'fixture exclusion')
    return r

def bind(p,fixture):
    scope='fixture' if fixture else 'native'
    pin=sha((p/'plan.json').read_bytes())
    need(pin in (TESTS.values() if fixture else NATIVE),'unapproved '+scope+' plan')
    r=inspect(p,scope,pin)
    need(not vars(B) or B.pin==pin,'one plan per process')
    vars(B).update(r,pin=pin)
    return B

def check(p,fixture):
    need(sha((p/'plan.json').read_bytes())==B.pin and fixture==(B.scope=='fixture'),'bound plan')
    bind(p,fixture)

def draft(previous,model_file,state_file,episode,out):
    """Produce an unsigned review request only. No engine path."""
    parent=read(previous/'state.json')
    model,cp=read(model_file),read(state_file)
    chain(cp,model,parent)
    need(model['parent']==parent['policy'] and cp['policy']!=SYNTHETIC and
         episode and not episode.startswith('fixture-') and episode!=read(previous/'jobs.json')[0]['episode'],'new native parent')
    jobs=[dict(read(previous/'jobs.json')[0],episode=episode)]
    obj=plan('native','native-reviewed',jobs,cp)
    out.mkdir(mode=0o700)
    for k,data in [('parent',parent),('state',cp),('policy',model),('jobs',jobs),('plan',obj)]:
        (out/(k+'.json')).write_bytes(encode(data))
    inspect(out,'native',digest(obj))
    print('REVIEW_ONLY',digest(obj))

if __name__=='__main__':
    args=sys.argv[1:]
    if len(args)==6 and args[0]=='draft':
        draft(*[Path(x) for x in args[1:4]],args[4],Path(args[5]))
    elif len(args)==4 and args[0]=='inspect' and args[2] in ('native','fixture'):
        print('CHECK_ONLY',inspect(Path(args[1]),args[2],args[3]))
    elif len(args)==2 and args[0]=='gate':
        print(bind(Path(args[1]),False).pin)
    else:raise SystemExit('draft PREVIOUS MODEL STATE EPISODE OUT | inspect DIR native|fixture PIN | gate DIR')
