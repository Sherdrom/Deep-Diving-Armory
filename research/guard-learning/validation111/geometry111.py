"""110-V successor: frozen native-layout metadata only. Never imports a runner."""
import ast
import gzip
import hashlib
import itertools
import json
import os
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict, deque
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
REV = '0912ba9853856331891727ff795d4d21b946ba08'
RG = 'research/guard-learning/'
AI = '.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/'
ARCHIVE = 'opening-isolation-110V-gENobMT4.zip'
ZSHA = '32e96af38bc447c863962215af98653d6ce018c5aa555aedbae674c8b0cb029e'
OLD = {'plan.json': 'bc3fb30f2f5162d18d746f92825537a75a88b878b0af4228f5cc5ef9ed48643b',
       'receipt.json': 'f7d454ad8257a1451a09116e8209b693b5e487fd7b20af83c11f90b3f98abdd6',
       'census.json': '18361f9df6efaf15587fd5cc5c0237525bccf5b396b8eb04923ba40d7b832daa'}
MAPS = {
    'deep_close_combat_1': 'b85119b0a45b34640874da8e7f45d44836e438e97a33e3f0972cb588225efb9b',
    'deep_close_combat_2': '8bb3525878a458bfd722347a53883e07c8a31b23571483dfb5fe2c9152e5ae1f',
    'deep_close_combat_3': '4f6ea35ab9b0e9b584a994d2b47c455b417af20fc69fc1afffcbe55a4fee4a6d',
    'deep_meet_on_the_battleground1': '6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412',
    'deep_close_combat_4': '132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0',
    'deep_meet_on_the_battleground': '5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8'}
CAND = tuple(MAPS)[:4]
REF = tuple(MAPS)[4:]
CODE = ['geometry111.py', 'verify.py', 'test_static.py']
CEILING = 4096
ROLES = dict(barrier='None', executor='registered', hunter='deep_ghost_hunter_elite',
             hunterKit=0, hunters=2, mode='N', opponent='ddacrew', opponentTeam=1,
             route=6, seats=['h0','h1'], station='Hunter', team=0, tier=8)
FIXED = {'filelist.xml':'f4626c4f0e43e271bdb70085795409951fd4b12bd62fb47f73eeea2a729ed940',
         AI+'HunterPatrol.cs':'19674d0d0694063d975f81baf50e5af47fa52193a969c8d37c69015ef1746661',
         AI+'PatrolRoute.cs':'72bd844f7edbde6bba643566f2bd545df33ae345650b04b0f0cd4f2a265c98b5',
         RG+'duties/training/RouteTraining.cs':'a5776c75b5d900845f84951e2b9509224c54dd2cfe3e60603b9bd395d6373f53'}
INHERIT = ['duties/harness/maps.py','duties/harness/native.py','duties/patrol/route_native.py',
           'duties/patrol/failure_timeline.py','probe108/Probe.cs','probe108/stage.py',
           'probe109/prepare.py','probe109/scheduler.py','probe109/receipt.py']


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',',':'), allow_nan=False)


def checked(raw, expected):
    check(sha(raw) == expected, 'identity mismatch '+expected)
    return raw


def read(repo, rel, expected):
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='')
    return checked(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',REV+':'+rel],
                                          cwd=repo,env=env), expected)


def inputs(repo, prior):
    import io
    raw = checked(Path(prior).read_bytes(), ZSHA)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        check(all(z.namelist().count(k)==1 for k in OLD),'duplicate old member')
        plan,receipt,census = [json.loads(checked(z.read(k),v)) for k,v in OLD.items()]
    check(receipt['decision']=='PARTIAL / BLOCKED FOR USE' and receipt['useAllowed'] is False
          and receipt['historyComplete'] is False and plan['identity']==ROLES,'110 boundary')
    check(plan['layouts']=={n:MAPS[n] for n in REF},'reference identity')
    rows = census['data']['history']
    proposals = census['data']['proposals']
    check([p['seed'] for p in proposals]==[111463,111783] and len(rows)==260,'prior count')
    for p in proposals:
        rows.append(dict(p['fixture'],seed=p['seed'],key=p['key'],source='110-reserved'))
    check({r['layout'] for r in rows}==set(REF) and {27255,27262,111463,111783}<={r['seed'] for r in rows},
          'prior scope')
    pins = {**FIXED, **{RG+k:plan['sources'][k] for k in INHERIT}}
    data = {k:read(repo,k,h) for k,h in pins.items()}
    # Parse literal assignments only, no code import.
    def literal(k, symbol):
        return next(ast.literal_eval(a.value) for a in ast.parse(data[RG+k]).body if
                    isinstance(a,ast.Assign) and getattr(a.targets[0],'id',None)==symbol)
    check(tuple(literal('duties/harness/native.py','ROOMS'))==REF,'layout order')
    splits = literal('duties/harness/maps.py','SPLITS')
    prior_roles = {n:[role for role, subset in splits.items() if n in subset] for n in MAPS}
    check(list(prior_roles.values())==[['train'],['train'],['validation'],[],['test'],['confirmation']],
          'split mismatch')
    files = ET.fromstring(data['filelist.xml'])
    types = {n:[e.tag for e in files.iter() if e.get('file')=='%ModDir%/sub/'+n+'.sub'] for n in MAPS}
    check(all(v==['Wreck' if n.startswith('deep_meet') else 'BeaconStation'] for n,v in types.items()),
          'package identity')
    blobs = {n:read(repo,'sub/'+n+'.sub',h) for n,h in MAPS.items()}
    scheme = dict(version='111-V/1',snapshot=REV,files=pins,layouts=MAPS,candidates=CAND,references=REF,
        code={k:sha((HERE/k).read_bytes()) for k in CODE},oldPack=ZSHA,oldMembers=OLD,
        package=types,priorSplit=prior_roles,rosterIntentOnly=ROLES,seedAssignment=None,
        excludedSeeds=[27255,27262,111463,111783],oldN8DuoResidues=[3,7,10,14],
        limit=CEILING,
        rule='110 raw path graph, fit >=300x168, home degree >=3. Layers 0,1,2 with last eligible fallback. Distinct directed pairs by actual distance then home ID then target ID; stop at cap. References graphs only.',
        folds='unordered endpoints + exact simultaneous x reflection in hull extent; reject same hull; also check centered connectivity. Veto old matching two rectangles under translation, reflection or reversal.',
        structure='All pairs of six. Equal name/bytes or anonymous active room graph 1-WL signature or >=75% of smaller hull set aligned under translation and x reflection => quarantine both. Flag only, not proof of identity.',
        gate='Report <=4 first distinct connected groups per layout before split audit. Require two nonconflicting groups on each of two distinct layouts. Separately veto any prior split, structure quarantine or cap. All future choices eval-only, no reservation or usage. Unknown history blocks actual use.',
        budget=dict(main=1,recalc=1,syntheticTestsMax=20,seedDraws=0,game=0))
    return scheme,blobs,rows


def extract(b, centered):
    root = ET.fromstring(gzip.decompress(b))
    rect = {int(h.get('ID')):tuple(map(int,h.get('rect').split(','))) for h in root.findall('Hull')}
    check(len(rect)==len(root.findall('Hull'))>0 and min(rect)>0 and len(set(rect.values()))==len(rect),'ambiguous hulls')
    edges = {i:set() for i in rect}
    points = {}
    ambiguous = 0
    for w in root.findall('WayPoint'):
        if w.get('spawn','Path' if centered else '').lower()!='path' or w.get('IsDisabled','').lower()=='true':
            continue
        x,y = float(w.get('x'))+8*centered, float(w.get('y'))-8*centered
        owners = [i for i,(l,t,a,h) in rect.items() if l<=x<=l+a and t-h<=y<=t]
        ambiguous += len(owners)>1
        key=w.get('ID')
        check(key and key not in points,'ambiguous waypoint')
        points[key]=(next(iter(owners),None),[v for k,v in w.items() if k.lower().startswith('linkedto')])
    for i,links in points.values():
        for k in links:
            j=points.get(k,(None,))[0]
            if i is not None and j is not None and i!=j:
                edges[i].add(j)
                edges[j].add(i)
    detail=dict(enabled=len(points),outside=sum(i is None for i,_ in points.values()),
                roomsWithPath=len({i for i,_ in points.values() if i is not None}),ambiguousFirstXML=ambiguous)
    return root.get('name',''),root.get('type'),rect,edges,detail


def dist(g,i):
    q=deque([i])
    d={i:0}
    while q:
        v=q.popleft()
        for w in g[v]:
            if w not in d:
                d[w]=d[v]+1
                q.append(w)
    return d


def graph_summary(g,extra):
    # Only non-isolated components contribute to the anonymous refinement.
    ds={i:dist(g,i) for i in g}
    comp=sorted([len(d) for i,d in ds.items() if i==min(d)],reverse=True)
    k={i:sum(1<=t<=6 for t in d.values()) for i,d in ds.items()}
    colour={i:str(len(v)) for i,v in g.items() if v}
    for _ in range(len(colour)):
        colour={i:sha(dump([c,sorted(colour[j] for j in g[i])]).encode()) for i,c in colour.items()}
    return dict(**extra,components=comp,degree=sorted(map(len,g.values())),edges=sum(map(len,g.values()))//2,
                pathPairs=sorted([i,j] for i in g for j in g[i] if i<j),kMax=max(k.values()),
                kHistogram=dict(Counter(k.values())),wl=sha(dump(sorted(colour.values())).encode()))


def transform(r,flip,dx=0,dy=0):
    x,y,w,h=r
    return (dx-x-w if flip else dx+x,y+dy,w,h)


def similarity(a,b):
    # Votes for a rigid alignment; common edges break a tie between equal rectangle counts.
    r,s=a['rect'],b['rect']
    rev={v:i for i,v in s.items()}
    best=(0,0)
    for flip in (False,True):
        mirrored={i:transform(z,flip) for i,z in r.items()}
        shifts=Counter((u-x,v-y) for x,y,w,h in mirrored.values()
                       for u,v,p,q in s.values() if (p,q)==(w,h))
        for (dx,dy),n in shifts.items():
            if n<best[0]:
                continue
            m={i:rev.get(transform(z,False,dx,dy)) for i,z in mirrored.items()}
            e=sum(m[j] in b['cg'].get(m[i],()) for i in m for j in a['cg'][i] if j>i)
            best=max(best,(n,e))
    return best


def shape(r,s):
    return min((a[2:],b[2:],abs(2*a[0]+a[2]-2*b[0]-b[2]),a[1]-b[1]) for a,b in ((r,s),(s,r)))


def fold(rect):
    axis=min(x for x,_,_,_ in rect.values())+max(x+w for x,_,w,_ in rect.values())
    inv={r:i for i,r in rect.items()}
    mirror={i:inv.get(transform(r,True,axis)) for i,r in rect.items()}
    def key(i,j):
        direct=tuple(sorted((i,j)))
        if None in (mirror[i],mirror[j]):
            return direct
        return min(direct,tuple(sorted((mirror[i],mirror[j]))))
    return key


def opening_rows(rect,g):
    fit={i for i,(_,_,w,h) in rect.items() if w>=300 and h>=168}
    roots=sorted(i for i in fit if len(g[i])>=3)
    # Only pairs reachable under the original two steps are raw candidates.
    fallback=[0,0,0]
    taken=[]
    for d in (0,1,2):
        for i in roots:
            layer=({i} if d==0 else g[i]&fit if d==1 else
                   (({v for j in g[i] for v in g[j]}-g[i]-{i})&fit if g[i]&fit else set()))
            if not layer:
                fallback[d]+=1
            for j in sorted(layer):
                if len(taken)==CEILING:
                    return len(fit),roots,None,taken,True
                taken.append((d,i,j))
    return len(fit),roots,fallback,taken,False


def capacity(rect,g,cg,old):
    fit,roots,fallback,taken,cap=opening_rows(rect,g)
    key=fold(rect)
    metrics=[]
    pool={}
    trace=[]
    joint=set()
    for d in range(3):
        pairs=[(i,j) for h,i,j in taken if h==d]
        groups=set()
        eligible=set()
        conflict=set()
        for i,j in pairs:
            group=key(i,j)
            reach=dist(cg,i).get(j)
            veto=shape(rect[i],rect[j]) in old
            groups.add(group)
            if veto:
                conflict.add(group)
            if d and reach is not None and not veto and sum(len(v)>=2 for v in g.values())>=2:
                eligible.add(group)
                pool.setdefault(group,dict(home=i,target=j,hops=d,centeredDistance=reach,key=group))
            joint.add(group)
            trace.append((d,i,j,group,reach,veto))
        metrics.append(dict(distance=d,ordered=len(pairs),unordered=len({tuple(sorted(x)) for x in pairs}),
                            reflected=len(groups),oldPairShape=len(conflict),bothGraphsFreeDistinct=len(eligible)))
    return dict(fit=fit,homes=roots,fallbackHomes=fallback,cap=cap,ordered=len(taken),allGroups=len(joint),
                layers=metrics,enumerationSha=sha(dump(trace).encode()),differentFree=len(pool),
                examples=list(pool.values())[:4])


def census(scheme, blobs, history):
    raw={}
    layouts={}
    for name,b in blobs.items():
        internal,kind,rect,g,x=extract(b,False)
        _,_,_,c,y=extract(b,True)
        raw[name]=dict(rect=rect,g=g,cg=c)
        layouts[name]=dict(internal=internal,xmlType=kind,identityMatch=internal==name,
            hulls=len(rect),hullOnlyBound=len(rect)-1,conditional64=len(rect)<=65,
            rect=rect,legacy=graph_summary(g,x),centered=graph_summary(c,y),
            priorSplit=scheme['priorSplit'][name],role='reference-only' if name in REF else 'screen-only',
            runnerBinding=False,historyClear=False,training=False)
    reserved=set()
    legacy={n:fold(raw[n]['rect']) for n in REF}
    keys=set()
    for r in history:
        n,i,j=r['layout'],r['home'],r['target']
        check(r['key']=='/'.join(map(str,[MAPS[n],*legacy[n](i,j)])),'110 fold mismatch')
        keys.add(r['key'])
        reserved.add(shape(raw[n]['rect'][i],raw[n]['rect'][j]))
    for n in CAND:
        layouts[n]['capacity']=capacity(**raw[n],old=reserved)
    pairs=[]
    quarantine=defaultdict(list)
    for a,b in itertools.combinations(MAPS,2):
        h,e=similarity(raw[a],raw[b])
        m=min(layouts[a]['hulls'],layouts[b]['hulls'])
        same=layouts[a]['centered']['wl']==layouts[b]['centered']['wl']
        flags=[k for k,v in [('identity',MAPS[a]==MAPS[b] or layouts[a]['internal']==layouts[b]['internal']),
                              ('roomGraph',same),('rectangleOverlap',4*h>=3*m)] if v]
        pairs.append(dict(a=a,b=b,alignedHulls=h,smaller=m,commonCenteredEdges=e,flags=flags))
        if flags:
            quarantine[a].append(b)
            quarantine[b].append(a)
    local=[]
    novel=[]
    clean=[]
    for n in CAND:
        l=layouts[n]
        l['similarTo']=quarantine[n]
        ok=l['identityMatch'] and not l['capacity']['cap'] and l['capacity']['differentFree']>=2
        if ok:
            local.append(n)
        if ok and not l['similarTo']:
            novel.append(n)
            if not l['priorSplit']:
                clean.append(n)
                l['role']='prospective-evaluation-only'
    return dict(version=scheme['version'],layouts=layouts,pairs=pairs,prior=dict(rows=len(history),
        oldKeys=len(keys),shapeVetoes=len(reserved)),localCapacity=local,distinctCapacity=novel,
        unallocatedCapacity=clean,staticTarget=len(clean)>=2,shortfall=max(0,2-len(clean)),actualUse='BLOCKED',
        booked=[],seedDraws=0,authorisedTraining=False)


def source_args():
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['seal','scan','verify'])
    p.add_argument('folder',type=Path)
    p.add_argument('--repo',default=Path.cwd(),type=Path)
    p.add_argument('--archive',default=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'/ARCHIVE,
                   type=Path)
    return p.parse_args()


def emit(path,obj):
    with path.open('x', encoding='utf8') as f:
        f.write(dump(obj)+'\n')


if __name__=='__main__':
    a=source_args()
    check(a.command!='verify','use verify.py for independent recomputation')
    design,source,history=inputs(a.repo,a.archive)
    plan=a.folder/'plan.json'
    if a.command=='seal':
        emit(plan,design)
        print('SEALED',sha(plan.read_bytes()))
    else:
        check(plan.read_text()==dump(design)+'\n','plan mismatch')
        # Exclusive marker survives errors. No resume.
        emit(a.folder/'scan.lock',dict(design=sha(plan.read_bytes())))
        result=census(design,source,history)
        emit(a.folder/'census.json',result)
        print('SCAN',sha((a.folder/'census.json').read_bytes()))
