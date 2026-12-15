"""Bind a paired development panel to frozen publications. No launching or approval writes."""
import argparse
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SPLITS = ROOT/'eval_splits'
sys.path[:0] = [str(ROOT/'native_eval'), str(SPLITS)]
import prepare_eval as native
import score

s = native.spec
need, eq, key = s.need, s.exact, s.key
SOURCE = 'ea640918924aa361e199b8a33a5112cc6a1854161fee56511fab99a7fbd0c10b'
BUILD = '0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
PROFILE = '0f3f5d5477f04f9f4ec5876ab014ce172902ad7eb58a96d962b6db834291b1fa'
CONTRASTS = {'n': 'L/N', 'l': 'L/L', 'f': 'L/follow'}


def panels():
    """The split files are human-readable. The engine consumes canonical JSON."""
    manifest = score.read(SPLITS/'manifest.json',score.MANIFEST)
    pool = score.catalogue()
    result = []
    for i in range(1,4):
        name = f'openings-{i:02d}.json'
        pin = manifest['openings'][name]
        obj = score.read(SPLITS/name,pin)
        rows = obj['openings']
        seeds = [r['seed'] for r in rows]
        eq(seeds,list(pool)[2*i-2:2*i], 'panel order')
        eq([pool[n][1] for n in seeds],rows,'registration drift')
        result.append(dict(file=name, input=pin, registry=obj, allow=key(obj), seeds=seeds))
    return result


def layout(tag):
    """Two measures per geometry. Reverse process order and sequence on the second pass."""
    need(re.fullmatch('[a-z][a-z0-9]{1,9}', tag),'panel name')
    jobs = []
    for rep,slot in enumerate('ab',1):
        for region in ((1,2,3) if rep==1 else (3,2,1)):
            for arm in ('nlf' if rep==1 else 'fln'):
                jobs.append(dict(run=f'{tag}{arm}{region}{rep}', group=region, repeat=rep,
                                 childSlot=slot, series=tag+arm, contrast=CONTRASTS[arm]))
    return jobs


def prereg(tag,parent,child,limit):
    # Only endpoint identifiers and the number of planned pairs are used at this point.
    need(parent!=child and type(limit) is int and 0<limit<=50,'comparison interval')
    need(all(re.fullmatch(native.series.FINISHED,x) for x in [parent['file'],child['file']]),
         'published checkpoints only')
    need(s.head.valid_sha(parent['pin']) and s.head.valid_sha(child['plan']), 'source pin')
    need(child['file'].endswith(child['plan'][:16]+'.json'), 'plan name')
    job,engine = native.template()
    need(native.code_pin()==SOURCE and job['build']==BUILD and key(job['profile'])==PROFILE,
         'changed engine inputs')
    groups = panels()
    for group in groups:
        s.registered(group['registry'],group['seeds'],engine,job)
    return dict(schema='frozen-panel-design/1', tag=tag, evaluator=SOURCE, build=BUILD,
                profile=PROFILE, parent=parent, terminal=child, updates=limit,
                panel=score.MANIFEST, groups=groups, jobs=layout(tag), maxGames=72,
                main='L/follow', secondary=['L/N','L/L'], unit='geometry',
                rule='first-terminal-at90', missing='no-estimate', repeats=2, retries=0,
                finalHoldout=False, training=False, deployment=False, promotion=False)


def ancestry(child,pin,prior,updates):
    """Verify every edge, including cursor-only retirement markers, separately from wins."""
    name = child['file']
    chain = []
    prev = None
    plan_id = child['plan']
    # A complete campaign can have one pre-start retirement marker.
    for _ in range(updates+2):
        ref,cp,n = native.series.load_parent(name,pin)
        if prev is not None:
            eq(prev,ref,'parent identity')
        data = s.load(native.series.ARCH/name,pin)
        chain.append(ref)
        if name==prior['file']:
            need(pin==prior['pin'] and chain[0]['step']==cp['step']+updates,'ancestor')
            return list(reversed(chain))
        prev = data['previous']
        gap = 0 if data['schema']=='resident-retired/1' else data['lastBatch']-data['authorization']['firstBatch']+1
        need(gap in (0,1,2) and ref['step']==prev['step']+gap and
             (gap or ref['model']==prev['model']),'transition')
        if gap:
            need(data['authorization']['plan']==plan_id,'unplanned training')
        name,pin = prev['file'],prev['pin']
    raise ValueError('parent not reached')


def arm(ref):
    return dict(role='L',published={k:ref[k] for k in ('file','pin','state','model','step','receipt')})


def command_job(plan,job,links,template,engine):
    panel = plan['groups'][job['group']-1]
    second = {'L/L':arm(links[0]),'L/N':dict(role='N',published=None),
              'L/follow':dict(role='F',published=None)}[job['contrast']]
    first = arm(links[-1])
    a,b = (first,second) if job['childSlot']=='a' else (second,first)
    doc = dict(schema='native-eval/1',run=job['run'],base=s.BASE,code=SOURCE,
               registry=panel['registry'],allow=panel['allow'],seeds=panel['seeds'],template=template,
               training=False,updates=0,engineRandomnessLocked=False,holdout=False,lanes=dict(a=a,b=b))
    s.validate(doc,engine)
    return doc


def expand(plan,pin):
    eq(plan,prereg(plan['tag'],plan['parent'],plan['terminal'],plan['updates']),'unlocked design')
    chain = ancestry(plan['terminal'],pin,plan['parent'],plan['updates'])
    template,engine = native.template()
    jobs = {j['run']:command_job(plan,j,chain,template,engine) for j in plan['jobs']}
    measures = {}
    for arm_id,comparison in CONTRASTS.items():
        label = plan['tag']+arm_id
        def weights(r):
            return r['model']+':'+r['state']
        extra = (weights(chain[0]),key(chain)) if arm_id=='l' else ()
        measures[label] = score.prereg(label,comparison,list(score.catalogue()),plan['repeats'],
                                       BUILD,PROFILE,weights(chain[-1]),*extra)
    files = {'lineage.json':chain,'design.json':plan}
    files.update({name+'.json':value for name,value in jobs.items()})
    files.update({'score-'+name+'.json':value for name,value in measures.items()})
    return files


def emit(path,objects):
    path.mkdir(mode=0o700)
    for name,value in objects.items():
        s.head.write(path/name,value)
    index = {n:key(v) for n,v in objects.items()}
    s.head.write(path/'index.json',index)
    print(key(index))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='command',required=True)
    design = modes.add_parser('design')
    for k in ('tag','parent','pin','last','plan','updates','out'):
        design.add_argument('--'+k,required=True,type=int if k=='updates' else str)
    freeze = modes.add_parser('freeze')
    for k in ('design','pin','child-pin','out'):
        freeze.add_argument('--'+k,required=True)
    a=parser.parse_args()
    if a.command=='design':
        obj=prereg(a.tag,dict(file=a.parent,pin=a.pin),dict(file=a.last,plan=a.plan),a.updates)
        s.head.write(Path(a.out),obj)
        print(key(obj))
    else:
        design=s.load(Path(a.design),a.pin)
        emit(Path(a.out),expand(design,a.child_pin))


if __name__=='__main__':
    main()
