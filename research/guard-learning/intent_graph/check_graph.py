"""Isolated deterministic G1 exercise. Only the BCL stub is executed."""
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
G=HERE.parent
sys.path.insert(0,str(HERE))
import project as g1
once=g1.once
CASES='listen safety blocked contact incap invalid removed entry inside_invalid timeout final expire death multi clue stall stall_clue empty zero memory'.split()
ARCHIVE=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-spatial-20261215-70de7da2d539.zip'


def sha(b):
    return sha256(b).hexdigest()


def need(ok,why):
    if not ok:
        raise ValueError(why)


def enc(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def read(folder,name):
    f=folder/(name+'.jsonl')
    return [json.loads(line) for line in f.read_bytes().splitlines()] if f.exists() else []


def historical():
    archive=ARCHIVE.read_bytes()
    need(sha(archive)=='673af5f450a82e7c843a32732897ec3ca5c7d7739aea82fbd5b38c42b74ece56','spatial parent')
    with ZipFile(io.BytesIO(archive)) as z:
        data=z.read('evidence/patrol-point-ipt4b210dae561a.zip')
    with ZipFile(io.BytesIO(data)) as z:
        read=lambda n:z.read('evidence/run/pending/'+n)
        resident=read('projected/Resident.cs')
        hot=read('projected/HotPolicy.cs')
        high=read('intent.json')
    need(sha(resident)==g1.RESIDENT and sha(hot)=='1c91c8ff784d18254454bab5c7442440d57d3a0af4ee98d7de72bff3e59c7466' and
         sha(high)=='9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f','spatial inputs')
    low=runpy.run_path(str(G/'intent_sandbox/sandbox.py'))['lower']()
    return resident.decode(),hot.decode(),high,low


def duty():
    raw=(G.parents[1]/'.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/GuardDutyController.cs').read_text()
    return once(raw,'    private Hull? destination;',
                '    private Hull? destination;\n    internal ushort TraceGoal => destination?.ID ?? 0;')


def world(shared):
    previous=runpy.run_path(str(G/'spatial_move/check.py'))
    source=previous['types'](previous['parent']['shared'](shared))['WorldTypes']
    for before,after in [
        ('Guard, Patrol, Listen','Guard, Patrol, Listen, Return, Hold, Search, Investigate'),
        ('enum CueKind { None }','enum CueKind { None, Report, LastSeen }'),
        ('GuardObservation(CueKind Cue,int Contact)','''GuardObservation(CueKind Cue,int Contact,double Time,double CueAge,
            double CueDuration,bool AnotherGuardResponding=false,bool SameDoorway=false,bool AtCue=false)'''),
        ('record Hull(int ID, Submarine Submarine)\n{','''record Hull(ushort ID, Submarine Submarine)
{
    public static Hull? FindHull(Vector2 p,Hull room)=>WayPoint.WayPointList
        .Select(w=>w.CurrentHull).FirstOrDefault(h=>h.WorldPosition==p);'''),
        ('    public bool IsBot => true;', '''    public object? CharacterHealth=new();
    public float Vitality=45, MaxVitality=60, Oxygen=92;
    public bool IsBot => true;''')]:
        source=once(source,before,after)
    return source


def compile_bcl(root,projected,original,types,resident,hot,compile_fn):
    folder=root/('projected' if projected else 'old')
    folder.mkdir()
    texts=(g1.project if projected else g1.parent.project)(original)
    texts.update(WorldTypes=world(types),Scorer=types['Scorer'],HotPolicy=hot,
                 Resident=g1.project_resident(resident) if projected else resident,
                 GuardDutyController=g1.project_duty(duty()) if projected else duty())
    for k,s in texts.items():
        (folder/(k+'.cs')).write_text(s)
    dll=folder/'Fixture.dll'
    compile_fn(dll,sorted(folder.glob('*.cs'))+[HERE/'Fixture.cs'],
               ['-define:GRAPH_BCL'+(';GRAPH_PROJECTED' if projected else ''),
                '-resource:'+str(G/'duties/route-v6.json')+',DDA.HunterPatrolWeights'])
    return dll


def drive(work,code,label,mode,cases,high,low,model,api):
    folder=work/label
    folder.mkdir()
    (folder/'high').write_bytes(high)
    (folder/'point').write_bytes(g1.parent.model_bytes())
    if mode!='off':
        (folder/'graph').write_bytes(model)
    for layout in cases:
        game='bcl_'+layout
        packet=dict(game=game,index=0,domain='patrol-point/1/'+game,
                    weights=enc(low).decode(),model=sha(enc(low)),schema='patrol-point-weights/1')
        (folder/(game+'.packet')).write_bytes(enc(packet))
    result=subprocess.run([api['DOT'],code,mode,*cases],env=dict(api['env'](folder),N8_RESEARCH_OUTPUT=str(folder/'capture')),
                          cwd=folder,timeout=60,capture_output=True)
    need(result.returncode==0,result.stderr.decode()[:2000])
    return folder


def run(root):
    api=runpy.run_path(str(G/'intent_gate/check.py'))
    resident,hot,high,low=historical()
    original=api['original']()
    types=api['inputs']()['fixture_sources']()
    old,code=[compile_bcl(root,flag,original,types,resident,hot,api['compile_bcl']) for flag in (False,True)]
    weights=g1.model_bytes()
    return {m:drive(root,old if m=='original' else code,m,'off' if m=='original' else m,CASES,
                    high,low,weights,api) for m in ('original','off','shadow','active')}


def near(left,right):
    need(len(left)==len(right),'length')
    err=max((abs(u-v) for u,v in zip(left,right)),default=0.)
    need(math.isfinite(err) and err<2e-12,'numeric mismatch '+str(err))
    return err


def reference(m,d):
    """Independent float64 loop. No Torch, optimizer, or C# model state."""
    xs,links,scene,extra,old=[d[k] for k in ('x','links','scene','extra','before')]
    def layer(k,v,act=math.tanh):
        def dot(row):
            need(len(row)==len(v)+1,k+' shape')
            return math.fsum([row[-1]]+[a*b for a,b in zip(row,v)])
        return [act(dot(row)) for row in m['layers'][k]]
    def mean(rows,ids):
        return [math.fsum(rows[i][k] for i in ids)/len(ids) if ids else 0. for k in range(len(rows[0]))]
    here,=[i for i,r in enumerate(xs) if r[8]]
    goal=[i for i,r in enumerate(xs) if r[9]]
    region=[i for i,r in enumerate(xs) if r[8] or r[6]>0]
    def pool(rows):
        return rows[here]+mean(rows,region)+mean(rows,goal)
    e=layer('encoder2',layer('encoder1',scene+pool(xs)+extra))
    context=layer('graphContext',e)
    nodes=[r+context for r in xs]
    for name in ('neighbor1','neighbor2'):
        nodes=[layer(name,r+mean(nodes,links[i])) for i,r in enumerate(nodes)]
    sig=lambda s:1/(1+math.exp(-s))
    z=layer('update',e+old,sig)
    r=layer('reset',e+old,sig)
    u=layer('proposal',e+[a*b for a,b in zip(old,r)])
    h=[(1-a)*b+a*c for a,b,c in zip(z,old,u)]
    f=layer('fusion',h+pool(nodes))
    linear=lambda n:n
    scores=[layer('score',layer('actor',f+g+x+[x[9],x[10]*(1-x[9])]),linear)[0]
            for g,x in zip(nodes,xs)]
    return dict(scores=scores,hidden=h,value=layer('value',layer('critic',f),linear)[0],fused=f,g=nodes)


def numeric(work,dll,samples,out,api):
    model=json.loads(g1.model_bytes())
    need(sum(map(len,(r for rows in model['layers'].values() for r in rows)))==62482,'parameters')
    code=work/'numeric'
    code.mkdir()
    (code/'input.jsonl').write_bytes(b''.join(enc(s['input']) for s in samples))
    def predict(net):
        (code/'graph').write_bytes(net)
        b=subprocess.check_output([api['DOT'],dll,'forward',sha(net)],env=api['env'](code),cwd=code,timeout=30)
        rows=list(map(json.loads,b.splitlines()))
        need(len(rows)==len(samples),'forward coverage')
        return rows
    predicted=predict(g1.model_bytes())
    error=0.
    for s,p in zip(samples,predicted):
        ref=reference(model,s['input'])
        for k in ('fused','hidden','scores'):
            error=max(error,near(p[k],ref[k]))
        error=max(error,near([p['value']],[ref['value']]))
        need(len(ref['g'])==len(p['g']),'node coverage')
        for a,b in zip(p['g'],ref['g']):
            error=max(error,near(a,b))
        s['output']=p
    # Readout-only intervention in a temporary synthetic forward call.
    model['layers']['value']=[[0.]*33]
    without=predict(enc(model))
    for a,b in zip(predicted,without):
        need(dict(a,value=0)==b,'value leaked into action')
    (out/'samples.jsonl').write_bytes(b''.join(map(enc,samples)))
    return error


def audit_game(folder,mode,samples):
    rows=read(folder,'graph')
    runtime=read(folder,'runtime')
    events=read(folder,'events')
    trace=read(folder,'trace')
    def select(k):
        return [r for r in rows if r['kind']==k]
    def raw(k):
        return [r['data'] for r in runtime if r['channel']==k]
    def observed(k):
        return [r['data'] for r in trace if r['kind']==k]
    game='bcl_'+folder.name
    need(observed('graph')==rows and len(raw('closure'))==1,'fixture coverage')
    need([r['data']['previous'] for r in select('feedback')]==[d['previous'] for d in raw('before')],
         'same-seat receipt')
    need(len(select('enter'))==len(select('observation'))==len(select('proposal'))==
         len(select('return'))==len(raw('enter'))==len(raw('return')),'one commit per turn')
    for line,ret,enter,exit_ in zip(select('enter'),select('return'),raw('enter'),raw('return')):
        need([line['call'],line['seat'],line['data']['origin']]==[enter['call'],enter['seat'],enter['origin']] and
             [ret['call'],ret['seat'],ret['data']['goal']]==[exit_['call'],exit_['seat'],exit_['target']],'turn link')
    active=mode=='active'
    binds=select('rank_bind')
    choices=observed('choice')
    need(len(observed('evaluate'))==len(choices)==len(observed('proposal'))==len(raw('route_inputs')) and
         len(binds)==len(choices)*int(active),'rank count')
    need(len(raw('actions'))==len(raw('execution')),'terminal coverage')
    next_hidden={s:[0.]*64 for s in ('h0','h1')}
    task={}
    steps={}
    order={'h0':0,'h1':0}
    committed=0
    for row in rows:
        who=row['seat']
        order[who]+=1
        need((row['event'],row['game'],row['actor'],row['mode'],row['schema'])==
             (order[who],game,{'h0':31,'h1':52}[who],mode,'intent-graph/1'),'identity')
        d=row['data']
        k=row['kind']
        if k=='observation':
            need(d['before']==next_hidden[who],'hidden reset/previous')
            xs=d['x']
            legal=[i for i,r in enumerate(xs) if r[6]>0 and not r[8] and d['links'][i]]
            need([d['ids'][i] for i in legal]==d['legal'],'legal order')
            fresh=any((r[8] or r[6]) and r[5]==1 and r[4]<1 for r in xs)
            health=[0]*4 if d['vitality'] is None else [.75,1,.92,1]
            need(d['extra']==health+[len(legal)/64,int(fresh)],'extra')
            need(all(i not in d['links'][i] and all(i in d['links'][j] for j in links)
                     for i,links in enumerate(d['links'])),'topology')
            for i,x in enumerate(xs):
                for key,offset,scale in [('own',0,24),('peer',2,24),('claim',4,5)]:
                    a=d[key][i]
                    need(x[offset+1]==int(a is not None) and
                        x[offset]==(1 if a is None else min(a/scale,1)),'message visibility')
            steps[who]=d
        elif k=='proposal':
            obs=steps[who]
            need(d['legal']==obs['legal'] and d['mask']==obs['mask'],'proposal domain')
            candidates=[(None,d['keepScore'])] if obs['canKeep'] else []
            candidates.extend((i,s) for i,s in enumerate(d['scores']) if d['mask'][i])
            idx=max(candidates,key=lambda p:p[1])[0] if candidates else -1
            need(d['index']==idx and d['viaRank']==(active and idx is not None),'ordered reduction')
            if obs['canKeep'] and obs['ids'][obs['dest']] in obs['legal']:
                need(not d['mask'][obs['legal'].index(obs['ids'][obs['dest']])],'same goal renewal')
            next_hidden[who]=d['after']
            samples.append(dict(game=game,seat=who,frame=row['frame'],mode=mode,call=row['call'],
                input={key:obs[key] for key in ('x','links','scene','extra','before')},
                legal=[obs['ids'].index(r) for r in d['legal']],mask=d['mask'],proposal=d))
        elif k=='commit':
            t=d['task']
            need(who not in task and t['binding']==d['binding'] and t['phase']=='requested','task start')
            task[who]=(t['id'],t['seq'],t['goal'])
            committed+=1
        elif k in ('keep','seek','end','enter_room'):
            need(task.get(who)==(row['taskId'],row['seq'],d['goal'] if k=='seek' else d['task']['goal']),
                 'task ownership '+k)
            if k=='end':
                del task[who]
    need(not task,'dangling task')
    if active:
        need(not select('legacy_cache') and not select('unbound_seek'),'graph resumed without task')
        for j,(b,ev,ch,env,wire) in enumerate(zip(binds,observed('proposal'),choices,observed('evaluate'),raw('route_inputs'))):
            d=b['data']
            w=wire['wire']
            c=json.loads(w)['context']
            require_ticket=dict(game=game,seat=b['seat'],frame=b['frame'],seq=d['rankSeq'],
                                call=d['rankCall'],binding=sha(w.encode()))
            need(ev['ticket']==ch['ticket']==require_ticket and d['binding']==wire['binding']==sha(w.encode())
                 and ch['source']==ev['source']=='graph' and ev['sample'] is None and ch['n']==j+1
                 and ch['index']==d['index'] and ch['target']==d['target'] and
                 env['wire']==w and c['legal']==d['legal'],'rank response')
        order_only=[e['kind'] if e['kind']!='graph' else 'bind' for e in trace
                    if e['kind'] in ('evaluate','proposal','choice') or
                    e['kind']=='graph' and e['data']['kind']=='rank_bind']
        need(order_only==['bind','evaluate','proposal','choice']*len(choices),'synchronous bind order')
    else:
        need(all(p['sample'] is not None for p in observed('proposal')),'shadow bypassed parent')
    return dict(calls=len(raw('enter')),ranks=len(choices),tasks=committed,binds=len(binds),
                parentDraws=sum(e['data']['sample'] is not None for e in events if e['kind']=='proposal'),
                callbacks=len(observed('native')),feedback=sum(d['previous'] is not None for d in raw('before')),
                ends=[r['data']['reason'] for r in select('end')])


def boundaries(outputs,stats):
    def rows(case,kind):
        return [r for r in read(outputs['active']/case,'graph') if r['kind']==kind]
    def native(case):
        return [r['data'] for r in read(outputs['active']/case,'trace') if r['kind']=='native']
    listen=rows('listen','listen')
    first=rows('listen','commit')[0]['data']['task']
    need([r['frame'] for r in listen]==[3,4] and all(r['data']['keep'] and
         all(r['data']['task'][k]==first[k] for k in ('id','seq','point','goal','deadline','binding'))
         for r in listen) and first['point']==100 and len(rows('listen','rank_bind'))==1 and
         [v['tick'] for v in native('listen')]==[1,3,4,21] and
         len({v['x'] for v in native('listen')})==1,'continuous listen')
    for case,why in [('safety','safety'),('blocked','policy_change'),('incap','incapacitated'),('death','dead'),
                     ('contact','contact'),('invalid','invalid'),('removed','invalid'),('inside_invalid','invalid'),
                     ('expire','expired'),('entry','reached'),('final','reached'),('timeout','timeout')]:
        need(why in stats[case]['ends'],'priority '+case)
    for case in ('safety','contact','blocked','invalid','removed','incap'):
        need(not any(r['tick']==3 for r in native(case)),'invalid listen '+case)
    need(all(r['tick']<7 for r in native('inside_invalid')),'backtrack on entry')
    need(not any(r['seat']=='h0' and r['frame']>=5 for r in rows('death','enter')) and
         any(r['seat']=='h1' and r['frame']>5 for r in rows('death','enter')),'single life')
    need(any(r['data']['final'] and r['frame']==97 for r in rows('final','seek')),'survey conflict')
    expired=next(r for r in rows('expire','feedback') if r['frame']==361)
    need(expired['data']['previous']['reason']=='native_deadline' and
         rows('expire','observation')[1]['data']['delivered'] is None and
         rows('expire','observation')[2]['data']['delivered']==expired['data']['previous']['seq']==1,
         'deadline feedback timing')
    need(rows('expire','observation')[-1]['data']['own'][1] is None,'expiry is not a visit')
    need(stats['zero']['calls']==0 and rows('empty','rank_bind')[0]['data']['index']==-1,'empty contract')
    need(rows('multi','observation')[0]['data']['extra'][-1]==1 and
         rows('multi','observation')[1]['data']['extra']==[0,0,0,0,4/64,0],'private inputs')
    need(any(r['data']['choice']=='investigate' for r in rows('clue','proposal')),'clue assignment')
    return {case:[(r['frame'],r['data']['choice'],r['data']['goal']) for r in rows(case,'proposal')
                  if r['data']['choice']!='keep'] for case in ('clue','stall','stall_clue')}


def faults(work,api):
    refused={}
    cases={'Missing':'graph Evaluate binding','Actor':'graph event owner','Seat':'graph event owner',
           'Game':'graph event owner','Frame':'graph turn owner','Call':'graph turn owner',
           'Prior':'unmatched graph binding','Rank':'unmatched graph binding','Seq':'unmatched graph binding',
           'Proposal':'unmatched graph binding','Index':'unmatched graph binding','Digest':'graph Evaluate binding',
           'Domain':'unmatched graph binding','Source':'unmatched graph binding','Twice':'graph event owner',
           'Answer':'patrol intent: graph rank response','Model':'patrol intent: unapproved graph version'}
    template=json.loads((work/'active/bcl_listen.packet').read_bytes())
    for case,reason in cases.items():
        with tempfile.TemporaryDirectory(dir=work) as folder:
            root=Path(folder)
            for item in ('graph','high','point'):
                shutil.copyfile(work/'active'/item,root/item)
            if case=='Model':
                p=root/'graph'
                p.write_bytes(p.read_bytes()+b'\n')
            game='bcl_bad'+case
            (root/(game+'.packet')).write_bytes(enc(dict(template,game=game,domain='patrol-point/1/'+game)))
            result=subprocess.run([api['DOT'],work/'projected/Fixture.dll','reject','bad'+case],
                    env=dict(api['env'](root),N8_RESEARCH_OUTPUT=str(root/'capture')),cwd=root,
                    timeout=10,capture_output=True)
            msg=result.stdout.decode().strip()
            need(result.returncode==0 and msg==reason,case+' '+msg+result.stderr.decode()[:250])
            need(not any(e['kind']=='native' for e in read(root/'capture','trace')),'unsafe dispatch')
            refused[case]=msg
    return refused


def main(dest):
    from zipfile import ZIP_DEFLATED
    need(dest.is_absolute() and dest.parent==Path('/private/tmp') and dest.resolve()==dest and
         dest.stat().st_uid==os.getuid() and not dest.stat().st_mode&0o077 and
         not list(dest.iterdir()),'use empty private mktemp directory')
    api=runpy.run_path(str(G/'intent_gate/check.py'))
    evidence=dest/'evidence'
    evidence.mkdir()
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='g1-work-') as tmp:
        work=Path(tmp)
        outputs=run(work)
        samples=[]
        results={}
        for mode in ('active','shadow','off','original'):
            results[mode]={}
            for case in CASES:
                f=outputs[mode]/case
                if mode in ('active','shadow'):
                    results[mode][case]=audit_game(f,mode,samples)
                if mode in ('off','shadow'):
                    def core(folder):
                        return {p.name:p.read_bytes() for p in folder.iterdir() if p.name not in ('trace.jsonl','graph.jsonl')}
                    need(core(f)==core(outputs['original']/case),'parent stream drift '+case+' '+mode)
                    need([r for r in read(f,'trace') if r['kind']!='graph']==read(outputs['original']/case,'trace'),
                         'parent call drift '+case)
                shutil.copytree(f,evidence/mode/case)
        paths=boundaries(outputs,results['active'])
        bad=faults(work,api)
        error=numeric(work,work/'projected/Fixture.dll',samples,evidence,api)
        for s in samples:
            p=s['proposal']
            o=s['output']
            near(p['after'],o['hidden'])
            near(p['fused'],o['fused'])
            near([p['value']],[o['value']])
            near(p['scores'],[o['scores'][i] for i in s['legal']])
        totals={k:sum(r[k] for r in results['active'].values()) for k in
                ('calls','ranks','tasks','binds','parentDraws','callbacks','feedback')}
        files=['GraphModel.cs','GraphNavigation.cs','GraphTasks.cs','GraphBinding.cs','project.py',
               'build.py','Fixture.cs','check_graph.py','architecture.json','model.json','DESIGN.md']
        summary=dict(status='BCL_ONLY',totals=totals,model=g1.SHA,parent=g1.RESIDENT,
                     cases=len(CASES),modes=list(results),samples=len(samples),paths=paths,
                     maxError=error,negative=bad,detail=results,engineStarts=0,
                     source={f:sha((HERE/f).read_bytes()) for f in files})
        (evidence/'report.json').write_bytes(enc(summary))
    out=dest/'g1-bcl.zip'
    with ZipFile(out,'x',compression=ZIP_DEFLATED) as z:
        for f in sorted(evidence.rglob('*')):
            if f.is_file():
                z.write(f,f.relative_to(dest))
    print(json.dumps(dict(zip=str(out),sha=sha(out.read_bytes()),report=sha(enc(summary)),
          samples=len(samples),maxError=error,negative=len(bad),paths=paths,totals=totals),sort_keys=True))


if __name__=='__main__':
    os.umask(0o077)
    main(Path(sys.argv[1]))
