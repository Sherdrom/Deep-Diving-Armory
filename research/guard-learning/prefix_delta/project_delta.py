"""Project the bounded reader into a new private source tree, never into old studies."""
from pathlib import Path
import hashlib
import shutil

HERE = Path(__file__).resolve().parent
FILES = ('delta.py','cold.py')


def sources():
    return {'prefix_delta/'+n: hashlib.sha256((HERE/n).read_bytes()).hexdigest()
            for n in (*FILES,'project_delta.py')}


def edit(root, name, *replacements):
    target = root/name
    body = target.read_text()
    for start, end, new in replacements:
        if body.count(start) != 1:
            raise ValueError(f'projection drift {name}: {start!r}')
        left = body.index(start)
        right = body.index(end,left+len(start)) if end else left+len(start)
        body = body[:left]+new+body[right:]
    compile(body,str(target),'exec')
    target.write_text(body)


def install(root):
    for n in FILES:
        if (root/n).exists():
            raise ValueError('reader already installed')
        shutil.copyfile(HERE/n,root/n)
    live(root)
    replay(root)


def live(root):
    edit(root,'control.py',
        ('        self.admitted=[]',None,
         '        self.admitted=[]\n        from delta import Progress\n        self.delta=Progress(self.w,p)'),
        ("            diagnosis=classify(events,read(self.d/'build.json'),self.test)",None,
         "            diagnosis=self.delta.diagnosis(events,read(self.d/'build.json'),i)"),
        ('        mirror(self.w,p)\n',None,'        self.delta.snapshot(self.admitted)\n'),
        ('        mirror(self.w,self.p)\n',None,'        self.delta.snapshot(self.admitted)\n'),
        ('self.admitted,complete,live,observe)',None,
         'self.admitted,complete,live,observe,self.delta)\n            self.delta.commit(records)'))
    edit(root,'supervise.py',
        ("summary=v.tail(cwd.parent/'capture',game,child.pid,fixture)",None,
         "summary=control.delta.tail(cwd.parent/'capture',game,child.pid,fixture)"))
    edit(root,'broker.py',
        ("end = json.loads(raw.splitlines()[-1])",None,
         "end = json.loads(raw[raw.rfind(b'\\n',0,len(raw)-1)+1:])"))
    edit(root,'run.py',
        ("dict(events=c.pin(f),runtime=c.pin(p/'capture/runtime.jsonl'),",None,
         "dict(**self.delta.prefix(),"),
        ("total=len(c.rows(f)),beforeAck=True",None,"beforeAck=True"))
    edit(root,'protocol.py',
        ('def diagnoses(ev,build,test,base):',None,'def diagnoses(ev,build,test,base,ordinal=0):'),
        ('    for i,r in enumerate(out):',None,"""    groups={}
    for e in ev:groups.setdefault(e['game'],[]).append(e)
    for i,r in enumerate(out,ordinal):"""),
        ("part=[e for e in ev if e['game']==x['game']]",None,"part=groups[x['game']]"))
    edit(root,'spec122.py',
        ('def checkpoint(p,prior,complete,live,observe):',None,
         'def checkpoint(p,prior,complete,live,observe,delta):'),
        ('records,ev=review(p,meta,n,complete,False)',None,
         'records,ev=review(p,meta,n,complete,False,delta=delta,prior=prior)'),
        ("enumerate(x for x in ev if x['kind']=='loaded')",None,
         "enumerate((x for x in ev if x['kind']=='loaded'),len(prior))"))
    edit(root,'boundary.py',
        ('def review(case,manifest,count,complete,test=True):',None,
         'def review(case,manifest,count,complete,test=True,*,delta=None,prior=(),summary=None):'),
        ('    records,ev=core.tapes(', '        b=next(n for n in range(a,len(ev))', '''    if delta is None:
        need(not prior,'cache in offline replay')
        records,ev=core.tapes(p,d,test,manifest,manifest,count,complete,summary)
        need(len(records)==count and sum(x['kind']=='boot' for x in ev)==1,'one boot')
    else:
        need(not test and summary is None,'unexpected incremental source')
        records,ev=delta.segment(p,manifest,count,complete,prior)
        need(len(records)+len(prior)==count,'gate count')
    out=list(prior)
    first=out[0]['guard']['heap'] if out else None
    prev=out[-1]['worlds'] if out else 0
    for i,(r,offer) in enumerate(records,len(out)):
        a=r['offset']['events'] if delta is None else 0
'''),
        ("        core.tail(d,keys[0],manifest['pid'],test)\n",None,''))


def replay(root):
    # Cold replay verifies all original bytes. Share one parsed tape within a single
    # proof only. There is no cross-worker cache or dependency on live decisions.
    edit(root,'journal.py',('def rows(f):', 'def real(', 'from cold import rows\n\n'))
    edit(root,'audit122.py',
        ("def tail(folder,game,pid,fixture):","    kinds=[e['kind'] for e in ev]",'''def tail(folder,game,pid,fixture,tapes=None):
    ev,raw=tapes if tapes is not None else [rows(folder/x) for x in ('events.jsonl','runtime.jsonl')]
'''),
        ('def tapes(p,d,test,w,z,count,complete):',None,
         'def tapes(p,d,test,w,z,count,complete,summary=None):'),
        ('    eb,rb=[', '    kinds=',"    from cold import Prefixes\n    prefixes=Prefixes(d)\n"),
        ("events=sha(b''.join(eb[:a])),runtime=sha(b''.join(rb[:b]))",None,
         '**prefixes.until(i,a,b)'),
        ("    return games,ev",None,"""    if complete:
        attested=tail(d,jobs[0]['episode'],w['pid'],test,(ev,raw))
        if summary is not None:summary.update(attested)
    return games,ev"""))
    edit(root,'wavecheck.py',
        ('def resources(p,w,_):',None,'def resources(p,w,_,out):'),
        ('    q,i=guard_rows(p)\n',None,'    q,i=guard_rows(p)\n    out.extend(q)\n'))
    edit(root,'evidence.py',
        ("    ev=rows(p/'capture/events.jsonl')",None,'    summary,resource_log={},[]'),
        ('    diagnosis=classify(ev,build,test)\n',None,''),
        ('guards=resources(p,w,pressure)',None,'guards=resources(p,w,pressure,resource_log)'),
        ('recs,events=boundary.review(p,m,present,complete,test)',None,
         'recs,ev=boundary.review(p,m,present,complete,test,summary=summary)\n    diagnosis=classify(ev,build,test)'),
        ("gate=wavecheck.gate(p,row['guard'])",None,"""need(1<=row['guard']<=len(resource_log),'gate resource index')
            gate=resource_log[row['guard']-1]
            need(gate['seq']==row['guard'],'gate resource sequence')"""),
        ("    clocks=[]\n", "        clocks.append(", """    stamps={}
    for x in ev:
        stamps.setdefault(x['game'],{}).setdefault(x['kind'],x['wall'])
    clocks=[]
    for i,r in enumerate(recs):
        stamp=stamps[r['job']].__getitem__
"""),
        ("        summary=v.tail(p/'capture',recs[0]['job'],m['pid'],test)\n",None,''))
    file = 'review_long.py'
    edit(root,file,
        ('def check_clear_join(t,i):',None,'def check_clear_join(t,i,joins):'),
        ("        with (p/'capture/events.jsonl').open('rb') as tape:", "        check(e['game']==offer",
         "        e,offer,prefix=next(joins[name])\n"),
        ('stamp=stamp,prefix=digest(prefix)',None,'stamp=stamp,prefix=prefix'),
        ('    check_cold_join(t)\n',None,
         """    check_cold_join(t)
    import cold
    phases={'a':[],'b':[]}
    joins={name:cold.joins(t/'output'/name,phases[name]) for name in phases}
"""),
        ("        check_clear_join(t,i)\n",None,"""        check_clear_join(t,i,joins)
    check(all(next(stream,None) is None for stream in joins.values()),'extra cleanup')
"""),
        ('return result, journal.rows',None,'return result, phases'),
        ('engine, rows = _replay(t)',None,'engine, phases = _replay(t)'),
        ("events = rows(p/'capture/events.jsonl')",None,"events = [e for _,e in phases[name]]"),
        ('measure.verify(t,v,pin,approval,rows,state,folder)',None,
         'measure.verify(t,v,pin,approval,phases,state,folder)'))
    edit(root,'measure.py',
        ('all(x[\'mono\'] <= y[\'mono\'] for x,y in zip(events,events[1:]))',None,
         "all(n<m and x['mono'] <= y['mono'] for (n,x),(m,y) in zip(events,events[1:]))"),
        ('for n,e in enumerate(events,1)',None,'for n,e in events'),
        ('def verify(t,v,pin,approval,rows,state,folder):',None,'def verify(t,v,pin,approval,phases,state,folder):'),
        ("timeline(p,rows(p/'capture/events.jsonl'),",None,'timeline(p,phases[name],'))
