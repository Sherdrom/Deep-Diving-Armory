"""Only the BCL fixtures execute. --full also compiles the DDA projection, without loading it."""
import json
import math
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PORT = ROOT/'intent_port'
sys.path[:0] = [str(HERE),str(PORT)]
from gate_project import PINS, project, sha, once, SCHEMA
from project_intent import inputs, original, require
from build import DOT, compile_bcl, env


def verified(file,digest):
    require(sha(file.read_bytes())==digest,'source drift '+file.name)
    return str(file)


def compile_dda():
    # The frozen isolator has an explicit allowlist of the two *new* filenames.
    path = PORT/'compile_dda.py'
    verified(path,'4dcdbe72ea22522e3855d9aa880052ace6ccb6347ff1bea40ab74f990dd263c1')
    recipe = once(path.read_text(),"'IntentHooks'","'IntentGate'")
    space = dict(__name__='gate_compile_only',__file__=str(path))
    exec(compile(recipe,str(path),'exec'),space)
    space['project'] = project
    space['isolated']()


def exercise(root,src,cases,models,lower,encode,patch):
    code=root/('gate' if patch else 'base')
    code.mkdir()
    shared=inputs()['fixture_sources']()
    projected=project(src) if patch else src
    for name,text in {**projected,**shared}.items():
        (code/(name+'.cs')).write_text(text)
    resource=verified(ROOT/'duties/route-v6.json','ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1')
    binary=code/'Gate.dll'
    compile_bcl(binary,sorted(code.glob('*.cs'))+[HERE/'Fixture.cs'],
                ['-define:INTENT_BCL'+(';INTENT_GATE' if patch else ''),
                 '-resource:'+resource+',DDA.HunterPatrolWeights'])
    if patch:
        for k,m in models.items():
            (code/k).write_bytes(encode(m))
    plan=[]
    for ix,(game,layout,name,mode) in enumerate(cases):
        plan.append([game,layout,name,mode,sha(encode(models[name]))])
        (code/f'packet{ix}.json').write_bytes(encode(dict(index=ix,game=game,start=0,slot=0,
                model=sha(encode(lower)),weights=encode(lower).decode())))
    (code/'cases').write_bytes(b''.join(map(encode,plan)))
    subprocess.run([DOT,binary,code/'cases'],cwd=code,check=True,timeout=30,
                   env=dict(env(code),N8_RESEARCH_OUTPUT=str(code/'capture')))
    return code


def run():
    oracle=runpy.run_path(verified(PORT/'check.py','1155d2c5f1acbebd2003c232b2df24bdc04f839f0fba42df158e3db35980f445'))
    frozen=runpy.run_path(verified(ROOT/'intent_sandbox/sandbox.py',
                                 '4b029e48d44b813ca4c1212843567d4b1920f2e55fd5bd34e6d0f96317061fa2'))
    lower=frozen['lower']()  # only the frozen step 219 weights from the already published member
    head=runpy.run_path(verified(ROOT/'policy110/head.py',
                               '27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba'))
    encode=oracle['encode']
    trunk=oracle['weights']()
    def model(bias):
        heads=dict(move=trunk['heads']['move'],renew=[[0.]*16+[1. if bias==-1 else -1.]])
        if bias is not None:
            heads['reconsider']=[[0.]*16+[bias]]
        return dict(trunk,heads=heads)
    models=dict(accept=model(0.),keep=model(-1.),absent=model(None))
    # Handwritten, nonconstant head. Carry the moved bit through an actual recurrent unit.
    contrast=model(0.)
    contrast['weights']={k:[[0.]*len(row) for row in matrix] for k,matrix in trunk['weights'].items()}
    contrast['weights']['encoder'][0][1]=2.
    contrast['weights']['proposal'][0][0]=2.
    contrast['weights']['proposal'][0][-1]=-.5
    contrast['heads']['reconsider'][0][0]=1.
    models['contrast']=contrast
    cases=[('hand_'+name,name,'accept','active') for name in
           ('duo','expire','interrupt','reject','late','arrive','forced','isolated','empty','noroom','death','zero')]
    cases.extend([('compare_shadow','duo','accept','shadow'),('compare_keep','duo','keep','active'),
                  ('hand_contrast','contrast','contrast','active')])
    src=original()
    projected=project(src)
    require({k:sha(v.encode()) for k,v in src.items()}==PINS,'mutated inputs')
    for key in PINS:
        try:
            project(dict(src,**{key:src[key]+' '}))
        except ValueError as e:
            require('source drift' in str(e),'wrong failure')
        else:
            raise AssertionError('changed origin accepted')
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='gate-bcl-') as work:
        root=Path(work)
        base,live=[exercise(root,src,cases,models,lower,encode,v) for v in (False,True)]
        report=audit(base,live,cases,models,lower,head,oracle)
    return dict(report,projection=sha(encode({k:sha(v.encode()) for k,v in projected.items()})),
                route=sha(encode(lower)),sourceDriftRejections=len(PINS))


def load(folder,name):
    p=folder/(name+'.jsonl')
    return [json.loads(x) for x in p.read_bytes().splitlines()] if p.exists() else []


def audit(base,live,cases,models,lower,head,oracle):
    reasons={
        'duo':'no_goal too_soon eligible too_soon no_goal eligible too_soon too_soon eligible',
        'original':'no_goal too_soon eligible used no_goal used too_soon used eligible',
        'expire':'no_goal expired',
        'interrupt':'no_goal interrupted unranked_resume',
        'reject':'no_goal dispatch_rejected eligible',
        'late':'no_goal not_issued eligible',
        'arrive':'no_goal arrived too_soon',
        'forced':'no_goal eligible too_soon',
        'isolated':'no_goal unreachable unreachable',
        'empty':'no_goal no_goal no_goal',
        'noroom':'no_room no_goal',
        'death':'no_goal no_goal eligible',
        'contrast':'no_goal no_goal eligible eligible used too_soon',
        'zero':'',
    }
    plain={'no_room','no_goal','expired','arrived'}
    errors=[0.]
    def near(xs,ys):
        require(len(xs)==len(ys) and all(math.isfinite(x) and abs(x-y)<=2e-12 for x,y in zip(xs,ys)),
                'independent numeric replay')
        errors.extend(abs(x-y) for x,y in zip(xs,ys))

    totals=dict(cases=len(cases),enters=0,eligible=0,applied=0,reroutes=0,rankDraws=0,sent=0,
                closures=0,unchanged=0)
    for game,layout,kind,mode in cases:
        folder=live/game
        stream=(folder/'runtime.jsonl').read_bytes()
        calls=oracle['recover'](stream)
        expected=list(oracle['reference'](models[kind],calls))
        table=load(folder,'intent')
        result=load(folder,'events')
        runtime=load(folder,'runtime')
        require(len(calls)==len(table) and [e['reason'] for e in table]==
                reasons['original' if game.startswith('compare_') else layout].split(),'coverage '+game)
        if not any(r['applied'] for r in table):
            files=lambda path:{p.name:p.read_bytes() for p in path.iterdir() if p.name!='intent.jsonl'}
            require(files(base/game)==files(folder),'legacy byte parity '+game)
            totals['unchanged']+=1
        prior,active,latest,issued,opened,closed,seen={},{},{},{},{},set(),set()
        sinks=[]
        cursor=n=0
        ranks={'h0':0,'h1':0}
        counts={'h0':0,'h1':0}
        sent={}
        current=None
        for i,event in enumerate(runtime):
            f,channel,d=event['frame'],event['channel'],event['data']
            require(event['ordinal']==i+1 and event['episode']==game,'raw stream order')
            if channel=='enter':
                require(current is None,'nested entry')
                row,truth,pred=table[cursor],calls[cursor],expected[cursor]
                cursor+=1
                who=d['seat']
                require(all(row[key]==value for key,value in truth.items()) and
                        (row['seat'],row['frame'],row['origin'],row['call'])==(who,f,d['origin'],d['call']),
                        'return link')
                require(row['x']==pred['x'] and row['logits'].keys()==pred['logits'].keys(),'prefix')
                near(row['h'],pred['h'])
                near(list(row['logits'].values()),[pred['logits'][k] for k in row['logits']])
                prev=prior.get(who,{})
                seq,target=active.get(who,(0,None))
                why=row['reason']
                branch=why if why in plain else 'cache'
                eligible=why=='eligible'
                suggested=eligible and pred['logits']['reconsider']>=0
                applied=suggested and mode=='active'
                want=dict(schema=SCHEMA,mode=mode,actor={'h0':31,'h1':52}[who],branch=branch,reason=why,
                          oldGoal=None if branch in ('no_goal','no_room') else prev['goal'],
                          activeSeq=seq,activeGoal=target,issued=issued.get((who,seq)),
                          rankFrame=prev.get('frame'),rankCall=prev.get('call'),rankSeq=prev.get('seq'),
                          rankGoal=prev.get('goal'),rankBinding=prev.get('binding'),
                          eligible=eligible,suggested=suggested,applied=applied)
                require(set(row)==set(want)|set(truth)|set(pred) and all(row[k]==v for k,v in want.items()),
                        'pre-decision join '+game)
                if eligible:
                    key=who,prev['binding']
                    require(key not in seen and seq==prev['seq'] and f-prev['frame']>=60
                            and target==prev['goal']!=d['origin'] and row['issued'] is not None
                            and pred['x'][2:4]==[1,0] and pred['x'][8]==1,'ineligible ticket')
                    seen.add(key)
                require(row['ranked']==(applied or branch in ('no_goal','arrived','expired')),
                        'unauthorized rank')
                current=row
                totals['enters']+=1
                totals['eligible']+=eligible
                totals['applied']+=applied
                totals['reroutes']+=applied and row['goal']!=target
            elif channel=='before':
                who=d['seat']
                require(current and d['previous']==(None if who in active else latest.get(who)),
                        'prior receipt or future leak')
            elif channel=='route_inputs':
                raw=json.loads(d['wire'])
                ctx=raw['context']
                who=ctx['seat']
                ranks[who]+=1
                binding=sha(d['wire'].encode())
                ticket=dict(game=game,seat=who,call=ranks[who],frame=f,seq=counts[who]+1,binding=binding)
                require(current and current['ranked'] and current['seat']==who and current['frame']==f
                        and all(ctx[k]==ticket[k] for k in ('game','frame','seat','seq','call'))
                        and ctx['origin']==current['origin'] and binding==d['binding'],'rank ticket')
                rows=raw['packet']['rows']
                legal=[r['id'] for r in rows]
                require(legal==ctx['legal'] and len(rows)==current['options'],'order or width')
                proposal,choice=result[n*2:n*2+2]
                for rec,key in ((proposal,'proposal'),(choice,'choice')):
                    require((rec['game'],rec['tick'],rec['kind'],rec['data']['ticket'])==(game,f,key,ticket),
                            'event ticket')
                mask=[True]*len(rows)
                require(proposal['data']['mask']==mask,'mask')
                sample=proposal['data']['sample']
                draw=head['unit']('sample',2*n)
                scores,probs,best,_=head['forward'](lower,[r['values'] for r in rows],mask)
                index,_=head['pick'](probs,best,draw)
                near(sample['scores'],scores)
                near(sample['probabilities'],probs)
                require((sample['counter'],sample['draw'],sample['index'])==(2*n,draw,index),'draw or choice')
                goal=legal[index] if legal else None
                rank=runtime[i+1]['data']
                native=max(range(len(legal)),key=rank['scores'].__getitem__,default=-1)
                require(runtime[i+1]['channel']=='ranks' and rank['legal']==legal and
                        choice['data']==dict(ticket=ticket,source='hot/1',n=n+1,nIndex=native,
                            original=legal[native] if legal else 0,index=index,target=goal or 0)
                        and rank['pick']['actual']==(goal or 0) and current['goal']==goal,'return choice')
                prior[who]=dict(ticket,goal=goal)
                n+=1
            elif channel=='execution':
                who=d['seat']
                counts[who]+=1
                key=who,d['seq']
                require(key not in opened and d['seq']==counts[who] and (d['legal'] is None)==(current is None),
                        'execution binding')
                if d['legal'] is not None:
                    require(d['goal']==prior[who]['goal'] and d['seq']==prior[who]['seq'],'fresh ticket')
                opened[key]=d
                active[who]=d['seq'],d['goal']
            elif channel=='actions':
                who=d['actor']
                key=who,d['seq']
                require(key not in closed and d['issued']==issued.get(key) and d['requests']==sent.get(key,0)
                        and d['end']==f and d['target']==opened[key]['goal'] and d['legal']==opened[key]['legal'],
                        'closure identity')
                closed.add(key)
                latest[who]=d
                if active[who][0]==d['seq']:
                    active.pop(who)
            elif channel=='return':
                require(current and d['target']==current['goal'],'return target')
                current=None
            elif channel=='callback':
                who=d['seat']
                require(active[who]==(d['seq'],d['goal']) and
                        [(r['channel'],r['frame'],r['data']) for r in runtime[i+1:i+3]]==
                        [('callback_return',f,d),('seek_return',f,d)],'dispatch return')
                key=who,d['seq']
                issued.setdefault(key,f)
                sent[key]=sent.get(key,0)+1
                sinks.append(dict(frame=f,seat=who,goal=d['goal']))
        require(cursor==len(table) and not current and not active and closed==set(opened) and
                result[-1]['kind']=='drained' and len(result)==2*n+1 and n==sum(t['ranked'] for t in table)
                and load(folder,'sink')==sinks and load(folder,'closure')[0]['counts']==counts,'round coverage')
        totals['closures']+=len(closed)
        totals['sent']+=len(sinks)
        totals['rankDraws']+=n
        if game=='hand_duo':
            require((table[2]['oldGoal'],table[2]['goal'],table[2]['applied'])==(20,50,True) and
                    result[2]['data']['sample']['counter']==2 and
                    load(folder,'actions')[0]['reason']=='reassigned' and sinks[2]==dict(frame=61,seat='h0',goal=50),
                    'real chooser did not change target')
            totals['example']=dict(frame=61,old=20,new=50,oldBinding=table[2]['rankBinding'],
                                   counter=2,draw=result[2]['data']['sample']['draw'])
        if layout=='expire':
            require(load(folder,'actions')[0]['reason']=='native_deadline' and
                    [r['channel'] for r in runtime if r['frame']==361][:4]==
                    ['enter','actions','before','route_inputs'],'same frame expiration')
        if layout=='contrast':
            pair=table[2:4]
            totals['sameFrameLogits']=[r['logits']['reconsider'] for r in pair]
            require(totals['sameFrameLogits'][0]<0<totals['sameFrameLogits'][1] and
                    [(r['frame'],r['seat'],r['applied']) for r in pair]==[(61,'h0',False),(61,'h1',True)],
                    'two independent recurrent decisions')
    return dict(totals,maxError=max(errors),status='PASS_BCL')


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:] not in ([],['--full']):
        raise SystemExit('usage: check.py [--full]')
    print(json.dumps(run(),sort_keys=True))
    if sys.argv[1:]:
        compile_dda()
