"""Synthetic complete on-disk flow. No archived episode or engine calls."""
from pathlib import Path
import hashlib, json, os, shutil, subprocess, sys, traceback
from assemble import TEST,HERE,base,root,need,sha,read,put,hashes,pin,MODEL,STATE,now
import audit

EXE='/fixture-only-112/game/Probe'
IDS=[11201,11202,11203]


def journal(path,values):
    path.write_bytes(b''.join(map(audit.encode,values)))


def script(p,job):
    engine=read(p/'engine.json')
    dda,=[name for name,h in engine.items() if h==job['build']]
    boot=dict(exe=EXE,engine=str(Path(EXE).with_name('DedicatedServer.dll')),version='1.15.38.1',
              sha=engine['DedicatedServer.dll'],entry=engine['Probe.dll'],fixture=True)
    frames=[]
    def emit(kind,data,t=0,setup=180):
        frames.append(dict(kind=kind,data=data,tick=t,worlds=setup+t))
    emit('hook',dict(method='DDA.EnemyAI.GuardSystem.Update'),setup=0)
    emit('content',dict(errors=[],mods=[dict(path='/fixture-only-112/game/'+dda,sha=job['build'])],
        packages=['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory','GunsmithFramework','Press-R-to-Reload',
                  'Vanilla_Components_Expanded']),setup=0)
    emit('ready',dict(elapsed=.1,clients=0,steam=False,peer=None,started=False,errors=[]),setup=0)
    emit('load',dict(seed=job['opening']),setup=0)
    emit('loaded',dict(level=job['opening'],sub=job['fixture']['layout'],round=0,difficulty=0,bodies=3,entities=3,ways=1),setup=0)
    for i in IDS[:2]:
        emit('command',dict(cmd=str(i),answer=[f'id={i} N8 station=Hunter']))
        emit('command',dict(cmd=f'duty {i}',answer=['route=6 executor=registered barrier=None']))
    emit('command',dict(cmd=f'spararena {IDS[2]} awayactive',answer=['ship=Team2 offensive=True']))
    emit('command',dict(cmd='stage actions '+TEST+' N',answer=['DDAACTIONS '+TEST]))
    emit('stage',dict(ids=IDS,profile=[dict(k,id=i) for k,i in zip(job['profile'],IDS)],**{'round':0,'global':0,'physics':0}))
    counts=[0,0]
    for t in range(31):
        if t in range(1,20,2):
            n=t//2
            side=n%2
            legal=[200+k for k in range([0,3,1,2,4,3,2,2,4,3][n])]
            c=dict(game=TEST,opening=job['opening'],geometry=job['geometry'],frame=t,seat='h'+str(side),
                   seq=counts[side]+1,call=n//2+1,origin=71,legal=legal)
            counts[side]+=bool(legal)
            packet=dict(version='route-descriptor/1',rows=[dict(id=k,values=[.1,.2,.3,.5,.6,.8]) for k in legal])
            emit('request',dict(context=c,packet=packet),t)
        pos=[dict(id=i,x=t*3,y=1,hull=h,path=2,dead=False) for i,h in zip(IDS,job['rooms'])]
        emit('motion',dict(positions=pos),t)
        if t not in (0,30):continue
        final=[]
        raw=[]
        for a in pos:
            down=t==30 and a['id']==IDS[2]
            last=IDS[0] if down else 0
            a.update(down=down,last=last,captured=False,removed=False,loss=0)
            fields=dict(id=a['id'],dead=False,down=down,lastattacker=last,captured=False,removed=False,hull=a['hull'])
            raw.append('DDARAID '+' '.join(f'{k}={v}' for k,v in fields.items())+' entrantVitalityLoss=0')
            final.append(fields)
        emit('sample',dict(raw=raw,positions=pos,bodies=3,**{'round':t/60,'global':t/60,'physics':t/60}),t)
    emit('endpoint',dict(terminal=True,win=True,decisions=10,sim=.1,load=.1,states=final),30)
    emit('command',dict(cmd='stage actionend',answer=['DDAACTIONS ended']),30)
    clear=dict.fromkeys('entities items characters subs level bodies coroutines events seats errors started peer clients'.split(),0)
    return dict(boot=boot,frames=frames,clear=dict(clear,seconds=.1))


def simulate(t):
    p=t/'evidence'
    w=t/'synthetic'
    w.mkdir()
    for k in ['policy','original','state']:shutil.copyfile(p/(k+'.json'),w/(k+'.json'))
    job=dict(read(p/'jobs.json')[0],episode=TEST)
    put(w/'jobs.json',[job])
    put(w/'script.json',script(p,job))
    env=dict(PATH='/usr/bin:/bin',HOME=str(w),TMPDIR=str(w),DOTNET_EnableDiagnostics='0',
             DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',POLICY_SHA256=MODEL,N8_RESEARCH_OUTPUT=str(w))
    proc=subprocess.run([base.b.old.DOTNET,t/'bin/Flow.dll','formal'],cwd=w,env=env,
                        capture_output=True,timeout=12)
    need(proc.returncode==0 and not proc.stderr,repr(proc.stderr[:400]))
    print('synthetic C# events',sha(w/'events.jsonl'))


def runtime(p,events):
    # Synthetic callback tape from actual C# receipts. No post-hoc choices.
    frames=read(p/'script.json')['frames']
    wire=[f['data'] for f in frames if f['kind']=='request']
    answers=[e['data'] for e in events if e['kind']=='neural']
    need(len(answers)==len(wire)==10,'fixture coverage')
    tape=[]
    prev=dict(h0=None,h1=None)
    def tap(t,k,**d):
        tape.append(dict(episode=TEST,ordinal=len(tape)+1,frame=t,channel=k,data=d))
    tap(0,'starts',ids=IDS[:2],episode=TEST,initial=read(p/'reference.json')[0]['initial'])
    for x,(req,ans) in enumerate(zip(wire,answers)):
        c=req['context']
        t,a,n,legal,target=c['frame'],c['seat'],c['seq'],c['legal'],ans['target']
        outer=c['call']
        pair=dict(seat=a,seq=n)
        tap(t,'enter',seat=a,call=outer,origin=71)
        tap(t,'before',seat=a,previous=prev[a])
        text=audit.encode(req).decode().rstrip()
        tap(t,'route_inputs',wire=text,binding=hashlib.sha256(text.encode()).hexdigest())
        prior=prev[a]['seq'] if prev[a] else None
        tap(t,'ranks',episode=TEST,**pair,id=IDS[int(a[-1])],room=71,legal=legal,scores=[0]*len(legal),
            previousSeq=prior,frame=t,original=legal[0] if legal else 0,pick=dict(actual=target,status='external'))
        if legal:tap(t,'execution',**pair,origin=71,goal=target,legal=legal)
        tap(t,'return',seat=a,call=outer,target=target or None)
        if not legal:continue
        sent=x!=6
        if sent:
            tap(t,'seek_enter',seat=a,active=n,goal=target,origin=71)
            for channel in ('callback','callback_return','seek_return'):tap(t,channel,**pair,goal=target)
        d=dict(episode=TEST,actor=a,seq=n,previousSeq=prior,start=t,issued=t if sent else None,end=t+1,
               origin=71,target=target,legal=legal,outcome='interrupted',reason='policy_change',
               requests=int(sent),samples=int(sent),roomChanges=0,openPath=int(sent),unreachable=0,lastRoom=71)
        tap(t+1,'actions',**d)
        prev[a]=d
    tap(30,'closure',episode=TEST,end=30,sampled=30,counts={k:v['seq'] for k,v in prev.items()},lost=False,fallbacks=0)
    for channel in ('senses','positions'):tap(30,channel,episode=TEST)
    return tape


def make(t):
    pin(t)
    p=t/'evidence'
    if not (p/'small').exists():shutil.copytree(t/'small',p/'small')
    f=t/('flow-'+str(len(list(t.glob('flow-*')))+1))
    shutil.copytree(p,f)
    for k in ['jobs.json','script.json']:shutil.copyfile(t/'synthetic'/k,f/k)
    d=f/'fixture'
    s='''(version 1)
(deny network*)(deny process-fork)(deny process-exec)(deny file-write*)
(deny file-read* (subpath "/fixture-only-112/ResearchArchives") (subpath "/fixture-only-112/evidence"))
(allow process-exec (literal "/fixture-only-112/game/Probe"))
'''
    (f/'sandbox.sb').write_text(s)
    spec=dict(files=hashes(f),fixture=True,exe=EXE,entry=read(f/'engine.json')['Probe.dll'],seed=27255,
              model=MODEL,state=STATE,cursor=160,sandbox=sha(f/'sandbox.sb'),base=read(f/'source.json')['base'])
    put(f/'freeze.json',spec)
    d.mkdir()
    shutil.copyfile(f/'sandbox.sb',d/'policy.sb')
    shutil.copyfile(t/'synthetic/events.jsonl',d/'events.jsonl')
    ev=audit.rows(d/'events.jsonl')
    pid=ev[0]['pid']
    put(d/'intent.json',dict(key=d.name,fixture=True,job=read(f/'jobs.json')[0],dev=False,exe=EXE,
        entry=spec['entry'],profile=spec['sandbox'],freeze=sha(f/'freeze.json'),policy=MODEL,began=1))
    live=dict(pid=pid,parent=999999,birth=3,at=3,state=2,code=0,ip=0,children=0,fds=3,exe=EXE)
    w=dict(pid=pid,fixture=True,owner=999999,birth=3,waitPid=pid,exit=0,after=dict(code=1),gone=True,deleted=True,
           cold=170,hard=500,limit=550,began=1,started=2,elapsed=3,reapedAt=5,removedAt=6,fault='',maxRSSBytes=1,
           ready=[str(pid),'2.5','170','500'],staged=1.5,samples=[dict(live,kind='live')],
           worlds=210,trust=spec['base']['trust'])
    put(d/'watch.json',w)
    journal(d/'boundary.jsonl',[dict(kind='spawn',data=dict(pid=pid,exe=EXE,started=2)),
        dict(kind='sample',data=live),dict(kind='wait',data=dict(pid=pid,exit=0,elapsed=3)),
        dict(kind='gone',data=dict(pid=pid,gone=True))])
    journal(d/'guard.jsonl',[dict(kind='ready',data=w['ready']),dict(kind='staged',data=w['staged']),
        dict(kind='tail',data=dict(pid=pid,wait=pid,gone=True,fault=''))])
    put(f/'finish.json',dict(pid=pid,deleted=True,absent=dict(code=1),end=7,baseline=spec['base']))
    tape=runtime(f,ev)
    journal(d/'runtime.jsonl',tape)
    for k in 'starts route_inputs ranks actions switches closure senses positions'.split():
        journal(d/(k+'.jsonl'),[x['data'] for x in tape if x['channel']==k])
    return f


if __name__=='__main__':
    t=root(sys.argv[1])
    if sys.argv[2]=='emit':simulate(t)
    else:raise ValueError('phase')
