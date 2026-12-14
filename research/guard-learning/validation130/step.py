"""Private worker. Exactly one native pair, no generation selection or mutable authorization."""
from pathlib import Path
import math
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import parent, PARENT, require, key, sha, encode, readonly
from native import SOURCE, FIXED
from protocol import ROOT, ORIGIN, once_or_cached, write, read, guard, validate_design, GRAD


def dispatch():
    require(ROOT==ORIGIN and sys.flags.isolated and sys.dont_write_bytecode,'original output root only')
    design=validate_design()
    intent=read('intent')
    require(intent['design']==design and intent['expected']==key(read('expected')) and intent['gradient']==GRAD,
            'locked expectation')
    identity=dict(identity=key([SOURCE['batch'],SOURCE['bindings']]),source=SOURCE,
                  intent=key(intent),design=design,oneStep=[11,12])
    if (ROOT/'claim.json').exists():
        sys.addaudithook(readonly)
        return once_or_cached(identity)
    require(not (ROOT/'STOP.json').exists() and all(not (ROOT/(n+'.json')).exists()
            for n in ('state-12','model-12','spent','receipt','update-start')),'no overwrite')
    cp=parent()
    audit=read('independent')
    proof=read('optimizer-proof')
    guard(SOURCE,cp,audit,proof)
    require(key(proof)==intent['proof'] and key(audit)==intent['audit'],'locked inputs')
    replay=once_or_cached(identity)
    if replay is not None:
        return replay
    write('update-start',dict(claim=key(identity),grant=FIXED['bindings'],gradient=GRAD))
    # Same post-outputOnly momentum ascent as 113 whole and 126 pair.child.
    start=time.perf_counter_ns()
    opt=cp['optimizer']
    require(cp['step']>=opt['outputOnly'],'unfreeze')
    v=[opt['momentum']*old+g for old,g in zip(cp['velocity'],proof['full']['gradient'])]
    theta=[w+opt['rate']*d for w,d in zip(cp['model']['theta'],v)]
    model=dict(cp['model'],parent=cp['policy'],step=cp['step']+1,theta=theta)
    child=dict(cp,previous=key(cp),policy=key(model),model=model,velocity=v,step=model['step'],
               cursor=proof['full']['next'])
    elapsed=time.perf_counter_ns()-start
    require(len(theta)==len(v)==64 and all(map(math.isfinite,theta+v)) and
            [key(x) for x in (model,child,v,theta)]==[intent[k] for k in ('model','checkpoint','velocity','theta')],
            'child mismatch')
    write('model-12',model)
    write('state-12',child)
    artifacts={f+'.json':sha((ROOT/(f+'.json')).read_bytes()) for f in
               ('model-12','state-12','intent','independent','optimizer-proof','update-start','claim')}
    spent=dict(claim=key(identity),grant=FIXED['bindings'],updates=1,model=key(model),checkpoint=key(child),
               optimizerNs=elapsed,throughWriteNs=time.perf_counter_ns()-start,
               artifacts=artifacts,consumed=37,retired=13,cursor=279,activeAuthorization=False)
    write('spent',spent)
    return spent


if __name__=='__main__':
    sys.stdout.buffer.write(encode(dispatch()))
