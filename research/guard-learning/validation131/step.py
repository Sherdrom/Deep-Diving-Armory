"""Single-use worker. No capture or replay entry points."""
from pathlib import Path
import math
import os
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from paircheck import ROOT, parent, read, need, key, encode, checked, sealed, package, readonly, intent


def store(path, obj):
    with path.open('xb') as f:
        f.write(encode(obj))
        f.flush()
        os.fsync(f.fileno())


def write(name,obj):
    store(ROOT/(name+'.json'),obj)


def identity(d):
    spec = read('code/scope')
    it = read('intent')
    b = it['binding']
    need(b['archive']==d['zip'] and b['anchor']==spec['parent']['state']
         and b['games']==spec['games'] and b['records']==spec['records']
         and b['batch']==spec['batch'] and b['grant']==spec['pins']['bindings']
         and all(b[k]==v for k,v in spec['pins'].items()), 'grant binding')
    return dict(batch=spec['batch'],binding=b,design=key(d),intent=key(it),scope=key(spec))


def dispatch():
    need(sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==2,'isolated dispatch')
    d = sealed()
    need(str(ROOT)==d['origin'] and sys.argv[1]==key(d) and not (ROOT/'STOP.json').exists(), 'origin')
    it = read('intent')
    who = identity(d)
    path = Path('/private/tmp')/('dda-pair-update-'+who['binding']['anchor'])
    if path.exists() or (ROOT/'claim.json').exists():
        sys.addaudithook(readonly)
        need(path.read_bytes()==encode(who)==(ROOT/'claim.json').read_bytes(), 'different or incomplete claim')
        spent = read('spent')
        need(spent['claim']==key(who) and spent['activeAuthorization'] is False, 'spent')
        for tag,pin in spent['outputs'].items():
            checked((ROOT/tag).read_bytes(),pin)
        return dict(cached=key(spent), updates=0,consumed=0,forwards=0)
    cp = parent(read('code/scope'))
    independent, proof, exp = read('independent'),read('optimizer-proof'),read('expected')
    package(d)
    full = proof['full']
    need(d['permission']=='one-native-pair-if-verified' and key(proof)==d['proof']
         and key(independent)==d['audit'] and key(full['gradient'])==d['gradient']
         and it==intent(d,independent,proof,exp) and len(proof['perEpisode'])==full['denominator']==2
         and full['feedback'] in ('SIGNAL','SKIP') and len(full['gradient'])==64
         and full['start']==cp['cursor'] and full['next']==independent['retirement']['next']
         and all(math.isfinite(v) for v in full['gradient']), 'sealed input')
    need(not any((ROOT/(name+'.json')).exists() for name in ('spent','claim','receipt','update-start')),
         'occupied')
    store(path, who)
    write('claim',who)
    write('update-start',dict(claim=key(who),gradient=it['gradient'],feedback=full['feedback']))
    start = time.perf_counter_ns()
    opt = cp['optimizer']
    if full['feedback']=='SIGNAL':
        velocity = [opt['momentum']*old+g for old,g in zip(cp['velocity'],full['gradient'])]
        theta = [w+opt['rate']*v for w,v in zip(cp['model']['theta'],velocity)]
        model = dict(cp['model'],parent=cp['policy'],step=cp['step']+1,theta=theta)
        child = dict(cp,previous=key(cp),policy=key(model),model=model,velocity=velocity,
                     step=model['step'],cursor=full['next'])
        updates = 1
    else:
        need(not any(full['gradient']), 'skip nonzero')
        model, child, updates = cp['model'],dict(cp,cursor=full['next']),0
    elapsed = time.perf_counter_ns()-start
    need([key(x) for x in (model,child,child['velocity'],model['theta'])] ==
         [it[k] for k in ('model','checkpoint','velocity','theta')], 'optimizer mismatch')
    outputs = {}
    for name,x in [('model',model),('state',child)]:
        stem = name+'-'+str(child['step'])
        write(stem,x)
        outputs[stem+'.json'] = key(x)
    spent = dict(claim=key(who),updates=updates,model=key(model),checkpoint=key(child),cursor=child['cursor'],
                 consumed=len(proof['terms']),retired=len(independent['retirement']['skipped']),
                 optimizerNs=elapsed,throughWriteNs=time.perf_counter_ns()-start,outputs=outputs,
                 activeAuthorization=False)
    write('spent',spent)
    return spent


if __name__=='__main__':
    sys.stdout.buffer.write(encode(dispatch()))
