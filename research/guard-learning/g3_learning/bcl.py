"""Re-project the pinned *synthetic* BCL streams. Do not read or execute a native job."""
import argparse
from collections import Counter
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import core as c
    import learner
    import replay
else:
    from . import core as c, learner, replay
from stream import index_runtime

MANIFEST = '57a044b2df96fb1a915f7e9f65f94639897ebd37fbf317b5285a92cd7fea8fff'
BATCH = 'df9d2257d44d75ab6f3b6649f9c8f0a38da04a415c7a19eaa1962544c246c24e'
VECTORS = '6d2ddcd8d46f25873ca389dfde460e8f58561a9a2c9ab179da2f04c4266c7e30'
STREAMS = ('graph','modules','joint','intent','point','runtime','events')
exact,require = c.exact,c.require


def load(root):
    root = root.resolve()
    manifest = c.ref.strict(c.checked(root/'bcl.json',MANIFEST))
    for k,v in dict(schema='g3-bcl/1',source='synthetic',contract=c.PIN,groups=132,
                    approvals=0,gameStarts=0,updates=0).items():
        exact(manifest[k],v,'BCL '+k)
    exact(manifest['vectors']['external'],VECTORS,'reference digest')
    files = manifest['files']
    names = ['samples/'+t for t in c.TAGS]
    names += sorted(p.rsplit('/',1)[0] for p in files if p.startswith('extra/') and p.endswith('/case.json'))
    require(len(names)==132,'BCL cases')
    suffixes = ['case.json','records.json']+[k+'.jsonl' for k in STREAMS]
    require(set(files)=={n+'/'+s for n in names for s in suffixes}|{'vectors.json'},'inventory')
    c.checked(root/'vectors.json',files['vectors.json'])
    for name in names:
        case = {}
        for s in suffixes:
            rel = name+'/'+s
            path = root/rel
            require(path.resolve()==path and root in path.parents,'BCL path')
            raw = c.checked(path,files[rel])
            case[s.split('.')[0]] = ([c.ref.strict(t) for t in raw.splitlines()] if s.endswith('.jsonl')
                                     else c.ref.strict(raw))
        yield name,case


def tickets(case):
    """Bind the two call counters separately. The projected rankCall isn't the G1 call."""
    info,graph,rt,events = (case[k] for k in ('case','graph','runtime','events'))
    game,ids = info['game'],info['actors']
    actors = dict(zip(c.SEATS,ids))
    require(info['mode']=='active' and rt[0]['channel']=='starts','BCL active')
    exact(rt[0]['data']['ids'],ids,'runtime roster')
    inputs = []
    for i,r in enumerate(rt,1):
        exact([r['episode'],r['ordinal']],[game,i],'runtime owner')
        if r['channel']=='route_inputs':
            inputs.append(i)
    calls,_ = index_runtime(rt,game,actors)
    require(events[0]['kind']=='binding' and events[0]['data']['episode']==game and
            events[0]['data']['authorized'] is False and events[-1]['kind']=='drained','BCL bounds')
    exact([r['kind'] for r in events[1:-1]], ['proposal','choice']*len(inputs),'evaluate count')
    exact([r for r in case['joint'] if r['schema']=='intent-graph/1'],graph,'joint G1')
    exact([r for r in case['joint'] if r['schema']=='intent-modules/1'],case['modules'],'joint G2')
    require(len(case['joint'])==len(graph)+len(case['modules']),'joint length')
    counters,seen,records,commits = Counter(),set(),[],{}
    for r in graph:
        s,f,d = r['seat'],r['frame'],r['data']
        counters[s]+=1
        exact([r['game'],r['actor'],r['event']],[game,actors[s],counters[s]],'event owner')
        if r['kind'] not in ('enter','rank_bind','return','commit'):
            continue
        turn = calls[s,r['call']]
        exact(turn['frame'],f,'runtime frame')
        if r['kind']=='enter':
            exact([d['origin'],d['rankSeq'],d['rankCall']],
                  [turn['origin'],turn['nextSeq'],turn['rankCall']],'enter binding')
        elif r['kind']=='return':
            require((s,r['call']) not in seen,'repeat return')
            seen.add((s,r['call']))
            exact([d['ranked'],d['goal']],['wire' in turn,turn['target'] or None],'runtime target')
        elif r['kind']=='commit':
            commits[s,r['event']] = r
        else:
            n = len(records)+1
            wire = turn['wire']
            binding = turn['binding']
            ticket = dict(game=game,seat=s,seq=wire['seq'],call=wire['call'],frame=f,binding=binding)
            exact([d[k] for k in ('binding','origin','rankCall','rankSeq','legal','target')],
                  [binding,wire['origin'],wire['call'],wire['seq'],wire['legal'],turn['rank']],'rank ticket')
            exact(events[2*n-1]['data'],dict(ticket=ticket,mask=[True]*len(wire['legal']),
                                             source='graph',sample=None),'proposal ticket')
            actual = events[2*n]['data']
            exact([actual[k] for k in ('ticket','n','source','index','target')],
                  [ticket,n,'graph',d['index'],d['target']],'choice ticket')
            records.append(dict(ticket=ticket,legal=d['legal'],source='graph',actual=d['target'],
                                input=inputs[n-1],proposal=2*n,choice=2*n+1,counter=None,sample=None))
    require(seen==calls.keys() and len(records)==len(inputs),'missing rank or return')
    exact(case['records'],records,'record tickets')
    # Follow the actual adoption into the four heads; no claim of physical execution.
    linked = set()
    for m in case['modules']:
        s = m['seat']
        exact([m['game'],m['actor'],m['mode']],[game,actors[s],'active'],'G2 owner')
        if m['kind']=='commit':
            k = s,m['graphEvent']
            r = commits[k]
            t = r['data']['task']
            exact([m['frame'],m['proposal'],m['taskId'],m['seq'],m['data']['goal'],
                   m['data']['binding'],m['data']['point']],
                  [r['frame'],r['data']['proposal'],t['id'],t['seq'],t['goal'],t['binding'],t['point']],
                  'G2 commit')
            require((k,m['module']) not in linked,'duplicate G2')
            linked.add((k,m['module']))
    require(linked=={(k,m) for k in commits for m in ('space','interaction','state','cooperation')},
            'missing G2 commit')
    return len(records)


def audit(root):
    cfg,w = c.parents()
    games,counts,cues = [],Counter(),Counter()
    ranks = 0
    for name,case in load(root):
        try:
            info = case['case']
            tag = info['tag']
            exact(tag,name.split('/')[1].split('_')[0],'BCL tag')
            i = int(tag[1:])%4
            primary = name.startswith('samples/')
            if primary:
                template = ('multi','stall_clue','radio','empty')[i]
                exact(info['game'],f'bcl_{template}-{tag[0]}-{tag[1:]}-L','BCL identity')
            end = dict(frame=600*(i+1),win=i%2==0)
            require(all(0<=r['frame']<=end['frame'] for k in ('graph','runtime') for r in case[k]),
                    'synthetic horizon')
            ranks+=tickets(case)
            game = dict(tag=tag,game=info['game'],actors=info['actors'],seed=27255,terminal=end,
                        graph=[r for r in case['graph'] if r['kind'] in replay.DATA])
            if primary:
                games.append(c.encode(game)[:-1])
            else:
                replay.game_rows(cfg,w,game,tag,set())
            for r in game['graph']:
                if r['kind']=='proposal':
                    reason=r['data']['g3']['reason']
                    counts[reason]+=1
                    if reason=='cue':
                        cues[r['data']['choice']]+=1
        except (ValueError,KeyError,IndexError,TypeError) as error:
            raise ValueError(f'{name}: {error}') from error
    raw = c.encode(learner.envelope(cfg,None)).replace(b'"games":[]',b'"games":['+b','.join(games)+b']')
    del games
    result = learner.preflight(raw,BATCH)
    return raw,dict(bcl=MANIFEST,groups=132,decisions=sum(counts.values()),ranks=ranks,
                    reasons=dict(counts),cueChoices=dict(cues),main=result)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--export',action='store_true')
    args = p.parse_args()
    raw,report = audit(args.folder)
    sys.stdout.buffer.write(raw if args.export else c.encode(report))
