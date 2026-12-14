"""Compare sampled room co-location with native sandbox outcomes. No episode entry point."""
import ast
from collections import Counter
from fractions import Fraction
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sys
from types import SimpleNamespace
from xml.etree import ElementTree
from zipfile import ZipFile

from harness import maps, mission_budget, native, pair_budget as pb
from patrol import handoff, route_native

ARMS = ('wing','patrol','station')
BUILD = '8e078324e9ae0852e374b015d45e6a60848b19aa9b7c3c718b8c3007ff33fac4'
NATIVE = '896c6b612c45cc5cbe76f436da6ce0b35bfe583a0f621219a5b90afa9dc12c1c'
WEIGHTS = 'ba6403b3a2f7ab35f2c562a1c23827a72af2873710ade63f066c4e13929ae0d3'
ARCHIVE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/visibility-20261214-FHZoUWIx.zip'
INDEX = 'bd00a058f4501a197eb8a21423775200c7c42d8473830e3f113b219d648951bb'
DESIGN = '656e6ef0cc900da1320007c763963f190a8d782511aafd5c32e8a93ef244b282'


def check(ok,why):
    if not ok:
        raise ValueError(why)


def digest(blob):
    return sha256(blob).hexdigest()


def encode(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def provenance():
    key = digest(ARCHIVE.read_bytes())
    check(key=='bd32e1e9f7797daa2e5be20e15ecbb247990d62f7e910cce408c94abca5a7f59','82 archive')
    with ZipFile(ARCHIVE) as z:
        receipt = z.read('experiment/receipt.json')
        r = json.loads(receipt)
        check(digest(receipt)=='35247b412ec51d8d506b47af1b389c1a90f3d6faf9634dc708880e221f76c682'
              and digest(z.read('sealed.sha256'))==r['seal']=='540cba28b2a47345d696afd7f48d0eae03e63d2e294c469d39a1e97ea7a2f27e','82 seal')
        for f in ('design.sha256','sealed.sha256'):
            for line in z.read(f).decode().splitlines():
                h,name = line.split()
                check(digest(z.read(name))==h,'82 manifest')
        union = {}
        for name,n in [('retired',1632),('reserved',32),('unused',96)]:
            raw = z.read('experiment/'+name+'.json')
            check(digest(raw)==r['tables'][name] and len(json.loads(raw))==n,'82 table')
            union.update(json.loads(raw))
        check(len(union)==len(set(union.values()))==1760 and digest(encode(union))==r['excluded']==
              'b784cdec3993414bc8549f075bbf9d6d2311874eb8adee033510316ca385b612','82 exclusion')
        return dict(zip82=key,seal=r['seal'],receipt=digest(receipt),tables=r['tables'],excluded=r['excluded'])


def native_checks(z):
    """Load only pure eligibility functions and literal constants from the pinned archive."""
    def definitions(file,funcs,constants,**env):
        tree = ast.parse(z.read(file+'.py'))
        for node in tree.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                name = node.targets[0].id
                if name in constants:
                    # These definitions are pinned by the whole-archive digest, including range and dict literals.
                    env[name] = eval(compile(ast.Expression(node.value),file,'eval'),{'__builtins__':{'range':range,'dict':dict}})
            if isinstance(node,ast.FunctionDef) and node.name in funcs:
                exec(compile(ast.Module([node],type_ignores=[]),file,'exec'),env)
        return SimpleNamespace(**{k:env[k] for k in (*funcs,*constants)})
    trial = definitions('trial',['graph','destination'],['MISSION','CAST'],MOD=native.MOD,ET=ElementTree,
                        rooms=maps.rooms,lru_cache=lru_cache,random=random,gzip=gzip)
    arena = definitions('matches',['check'],['BUILD','ARMS','SEEDS','MEASURE_EFFECTS'],
                        verify_encounter=handoff.verify_encounter,ENTRANT=route_native.ENTRANT)
    arena.trial = trial
    wing = definitions('wing',['opening','tables','verify'],['BUILD','TRAIN','TEST','FORCED','REFERENCES'],
                       ROOMS=native.ROOMS,layouts=handoff.layouts,encounter_fixture=handoff.encounter_fixture,
                       arena=arena,lru_cache=lru_cache,re=re)
    hunt = definitions('hunt',['verify'],['ARMS','SEEDS'],wing=wing,opening=route_native.opening,re=re)
    check(wing.BUILD==digest(z.read('wing.dll'))==BUILD and digest(z.read('weights.json'))==WEIGHTS,'Native version')
    model = json.loads(z.read('weights.json'))
    check(model['tables']==['10','11'],'Frozen roles')
    return {'test':wing.verify,'hunt':hunt.verify},model


@lru_cache(None)
def rooms(name):
    check(name in native.ROOMS,'Layout')
    with gzip.open(native.MOD/'sub'/(name+'.sub')) as f:
        return {int(h.get('ID')) for h in ElementTree.parse(f).getroot().findall('Hull')}


def classify(frames,valid,nleft,ntotal,end,terminal_frame):
    """Rooms in role order. Removed actors have room zero. No invented hits between samples."""
    if not frames or frames[0][0]!=0 or end<0 or end%30 or (terminal_frame and frames[-1][0]!=end):
        return None,None,'unknown'
    hit,previous = None,-1
    for t,v in frames:
        if (not previous<t<=end or t%30 or len(v)!=ntotal or
                any(type(q) is not int for q in v)):
            return None,None,'unknown'
        previous = t
        if hit is None and set(v[:nleft]) & set(v[nleft:]) & valid:
            hit = t
    return int(hit is not None),hit,('none' if hit is None else 'early' if hit<end else 'terminal')


def hunter_end(r,snapshot,cap):
    op,h = r['entrant'],r['hunters']
    states,t = snapshot['final'],snapshot['ticks']
    check(set(states)==set(map(str,h+[op])) and 0<=t<=cap and t%30==0,'Hunt scope')
    v = states[str(op)]
    win = (v['down'] or v['dead']) and v['lastattacker'] in h
    terminal = win or v['dead'] or all(states[str(i)]['dead'] for i in h)
    check(win is snapshot['win'] and (terminal or t==cap),'Hunt endpoint')
    return t,int(win),terminal


def endpoint(task,r,valid):
    if task=='test':
        a,b,c,d,e = r['ids']
        check([c,e]==r['entrants'] and [a,d]==r['requiredIds'],'Station roles')
        order = [a,b,d,c,e]
        frames = [(t,[0 if raw[str(i)]['removed'] else raw[str(i)]['hull'] for i in order]) for t,raw in r['trace']]
        end = frames[-1][0]
        y = int(r['end'] in ('wipe','withdraw'))
        x,hit,timing = classify(frames,valid-{r['exit']},3,5,end,True)
        detail = r['end']
    else:
        roster = r['hunters']+[r['entrant']]
        short,t30,early = hunter_end(r,r,1800)
        full,t90,_ = hunter_end(r,r['at90'],5400)
        check(short<=full and (not early or (short==full and t30==t90)),'Early endpoint')
        end,y = (short,t30) if task=='hunt30' else (full,t90)
        frames = [(t,v) for t,*v in r['movement'] if t<=end]
        snap = r if task=='hunt30' else r['at90']
        check(frames and frames[-1][1]==[snap['final'][str(i)]['hull'] for i in roster],'Compressed endpoint')
        x,hit,timing = classify(frames,valid,len(roster)-1,len(roster),end,False)
        detail = 'credited' if y else 'other'
    return dict(x=x,y=y,first=hit,timing=timing,ticks=end,kind=detail,stored=len(frames))


def indexed(rows,key):
    seed,n,h = pb.COHORTS[key]
    check(len(rows)==n*3,'Incomplete')
    result = list(pb.paired(rows,key))
    check(len(result)==n and all(r['build']==BUILD for r in rows),'Cohort identity')
    return {s:(int(w),int(p)) for s,w,p in result}


def comparisons(rows,x='x',y='y',ref='patrol'):
    grid = [[0]*3 for _ in range(3)]
    contrasts = []
    for group in rows:
        left,right = group['wing'],group[ref]
        if None in (left[x],left[y],right[x],right[y]):
            continue
        dx,dy = left[x]-right[x],left[y]-right[y]
        grid[dx+1][dy+1]+=1
        contrasts.append([left['line'],right['line'],dx,dy])
    n = len(contrasts)
    sx,sy = [sum(u[j] for u in contrasts) for j in (2,3)]
    gains,losses = [sum(u[3]==d for u in contrasts) for d in (1,-1)]
    return dict(denom=n,missing=len(rows)-n,grid=grid,lines=contrasts,xNet=sx,yNet=sy,
                order=('missing' if not n else 'reversed' if sx*sy<0 else 'same' if sx*sy>0 else 'zero'),
                mismatch=n-sum(grid[j][j] for j in range(3)),same=grid[0][0]+grid[2][2],ties=grid[1][1],
                opposite=grid[0][2]+grid[2][0],xOnlyTie=grid[1][0]+grid[1][2],yOnlyTie=grid[0][1]+grid[2][1],
                gains=gains,losses=losses,p=str(pb.paired_p(gains,losses)) if n else None)


def matrix(rows):
    valid = [z for z in rows if z['x'] is not None]
    grid = [[sum(z['x']==i and z['y']==j for z in valid) for j in (0,1)] for i in (0,1)]
    return dict(grid=grid,n=len(valid),unknown=len(rows)-len(valid),error=grid[0][1]+grid[1][0],
                y=sum(z['y'] for z in rows),x=sum(z['x'] for z in valid),
                timing=Counter(z['timing'] for z in rows),opening=sum(z['first']==0 for z in rows),
                details=Counter(z['kind'] for z in rows))


def summarize(groups):
    return dict(arms={a:matrix([r[a] for r in groups]) for a in ARMS},
                paired=comparisons(groups),formal=comparisons(groups,ref='station'))


def groups_for(rows):
    d = {}
    for q in rows:
        arms = d.setdefault(q['seed'],{})
        check(q['arm'] not in arms,'Duplicate')
        arms[q['arm']] = q
    for g in d.values():
        check(set(g)==set(ARMS) and len({q['map'] for q in g.values()})==1,'Pairing')
        check(len({q['first']==0 for q in g.values()})==1,'Unmatched initial rooms')
    return list(d.values())


def analyze(rows,task):
    groups = groups_for(rows)
    parts = dict(all=groups,opening=[g for g in groups if g['wing']['first']==0],
                 later=[g for g in groups if g['wing']['first']!=0])
    for label in ('A','B'):
        parts[label] = [g for g in groups if g['wing']['map']==label]
    result = {k:summarize(g) for k,g in parts.items()}
    if task!='hunt30':
        alpha = mission_budget.ALPHA['station' if task=='test' else 'hunt']
        z = result['all']['paired']
        check(not z['missing'],'Incomplete real pairs')
        result['thresholds'] = dict(alpha=str(alpha),effect=10*z['yNet']>=z['denom'],
                                    exact=Fraction(z['p'])<alpha)
    return result


def load(root):
    check(__debug__ and digest(pb.ARCHIVE.read_bytes())==NATIVE,'Pinned archive and assertions required')
    check(digest((root/'index.json').read_bytes())==INDEX and
          digest((root/'design.sha256').read_bytes())==DESIGN,'Index binding')
    for line in (root/'design.sha256').read_text().splitlines():
        sig,f = line.split()
        check(digest((root/f).read_bytes())==sig,'Changed protocol')
    index = json.loads((root/'index.json').read_bytes())
    with ZipFile(pb.ARCHIVE) as z:
        checks,weights = native_checks(z)
        for task,(start,n,h) in pb.COHORTS.items():
            raw = z.read(task+'.jsonl')
            check(digest(raw)==index[task]['sha']==h and len(raw.splitlines())==n*3,'Native input')
            rows = []
            for j,line in enumerate(raw.splitlines(),1):
                r = json.loads(line)
                check(index[task]['rows'][j-1]==[j,r['seed'],r['arm'],digest(line)],'Line drift')
                rows.append(r)
            wins = indexed(rows,task)
            for r in rows:
                checks[task](r,weights)
            yield task,rows,wins


def changes(before,after):
    result = {}
    for arm in ARMS:
        transitions = Counter((u[arm]['y'],v[arm]['y']) for u,v in zip(before,after))
        result[arm] = [[transitions[i,j] for j in (0,1)] for i in (0,1)]
    return result


def audit(root):
    from harness import room_proxy_audit as other
    source = provenance()
    source.update(native=NATIVE,build=BUILD,weights=WEIGHTS,index=INDEX,design=DESIGN,
                  maps={n:digest((native.MOD/'sub'/(n+'.sub')).read_bytes()) for n in native.ROOMS})
    records,tables,clocks,groups = {},{},{},{}
    for key,raw,wins in load(root):
        for task in (('test',) if key=='test' else ('hunt30','hunt')):
            out,frames = [],0
            for i,r in enumerate(raw,1):
                name = r['fixture']['layout']
                valid = rooms(name)
                z = endpoint(task,r,valid)
                frames += other.validate(task,r,valid,z)
                out.append(dict(z,seed=r['seed'],arm=r['arm'],line=i,map='AB'[list(native.ROOMS).index(name)]))
            table = analyze(out,task)
            by = other.totals(out,table)
            if key==task:
                check(wins=={s:(g['wing']['y'],g['patrol']['y']) for s,g in by.items()},'Archived pair mismatch')
                contrast = table['all']['paired']
                check(table['thresholds']==dict(alpha='1/60' if task=='test' else '1/80',
                    effect=Fraction(contrast['yNet'],len(by))>=Fraction(1,10),
                    exact=Fraction(contrast['p'])<Fraction(1,60 if task=='test' else 80)),'Gate')
            records[task],tables[task],groups[task] = out,table,by
            clocks[task] = dict(stored=sum(z['stored'] for z in out),dense=frames,
                               at_limit=sum(z['ticks']==(5400 if task=='hunt' else 1800) for z in out))
    first,last = groups['hunt30'],groups['hunt']
    combined = [{arm:dict(row,short=first[seed][arm]['y']) for arm,row in g.items()} for seed,g in last.items()]
    gap = comparisons(combined,'short','y')
    other.cross(last,gap,alt=first)
    changes_by_arm = changes(list(first.values()),list(last.values()))
    for arm in ARMS:
        u = tables['hunt30']['all']['arms'][arm]['y']
        v = tables['hunt']['all']['arms'][arm]['y']
        check(changes_by_arm[arm]==[[len(last)-v,v-u],[0,u]],'30/90 pairing')
    check([[tables[task]['all']['arms'][arm]['y'] for arm in ARMS] for task in ('hunt30','hunt')]
          ==[[13,8,8],[13,14,11]],'Checkpoint totals')
    return dict(source=source,records=records,clocks=clocks,summary=tables,horizon=gap,
                transitions=changes_by_arm,old_games=144,new_games=0)


if __name__=='__main__':
    root = Path(sys.argv[1])
    record = encode(audit(root))
    path = root/'evidence.json'
    if sys.argv[2:]==['--write']:
        with path.open('xb') as f:
            f.write(record)
    else:
        check(len(sys.argv)==2 and record==path.read_bytes(),'Changed evidence')
    print(json.dumps(dict(evidence=digest(record),native=144,opened=0,training=0,searches=0)))
