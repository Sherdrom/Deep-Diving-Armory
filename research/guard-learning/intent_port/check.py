"""Synthetic numerical checks and byte comparison at the frozen N8 choice entry."""
from pathlib import Path
import json
import math
import os
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from build import DOT, ROOT, compile_bcl, env, driver
from project_intent import original, project, sha, require, pinned, inputs, once

ROUTE = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'


def encode(v):
    return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def weights():
    def matrix(n,k,s):
        return [[((i*41+j*17+i*j*3+s)%97-48)/173 for j in range(k)] for i in range(n)]
    return dict(schema='patrol-intent/1',features='enter-prefix/1',route=ROUTE,width=16,
                weights={name:matrix(16,17 if i==0 else 33,13*i) for i,name in
                         enumerate(('encoder','update','reset','proposal'))},
                heads={k:matrix(1,17,t) for t,k in enumerate(('move','renew','test'))})


def reference(model, events):
    # Rebuild x from each preceding list, independently of the C# state machine.
    history,hidden = {},{}
    for e in events:
        k = e['game'],e['seat']
        prev = history.setdefault(k,[])
        f,o = e['frame'],e['origin']
        x = [0.]*16
        if prev:
            p = prev[-1]
            recent = next((a for a in reversed(prev) if a['ranked']), None)
            since = next((prev[j+1]['frame'] if j+1<len(prev) else f for j in range(len(prev)-1,-1,-1)
                          if prev[j]['origin']!=o),prev[0]['frame'])
            age = lambda t:min(f-t,360)/360
            cached = len(prev)-(recent['call'] if recent else 0)
            row = recent and recent['selected']
            x = [1,int(p['origin']!=o),int(p['goal'] is not None),int(p['goal']==o),
                 age(p['frame']),age(since),age(recent['frame']) if recent else 0,
                 min(cached,32)/32,int(row is not None),recent['options']/64 if recent else 0]+(row or [0]*6)
        def dot(a,b):
            return math.fsum(v*w for v,w in zip(a,b+[1.]))
        def layer(name,a,fn):
            return [fn(dot(w,a)) for w in model['weights'][name]]
        sigmoid = lambda t:1/(1+math.exp(-t))
        old = hidden.get(k,[0.]*16)
        enc = layer('encoder',x,math.tanh)
        z = layer('update',enc+old,sigmoid)
        r = layer('reset',enc+old,sigmoid)
        u = layer('proposal',enc+[a*b for a,b in zip(r,old)],math.tanh)
        h = [a+t*(b-a) for a,t,b in zip(old,z,u)]
        logits = {key:dot(w[0],h) for key,w in model['heads'].items()}
        yield dict(game=k[0],seat=k[1],frame=f,call=e['call'],x=x,h=h,logits=logits)
        hidden[k] = h
        prev.append(e)


def replay(w,binary,model,events):
    file = w/'test.json'
    file.write_bytes(encode(model))
    result = subprocess.check_output([DOT,binary,file,sha(file.read_bytes()),'-','-'],
            input=b''.join(map(encode,events)),cwd=w,env=env(w),timeout=15)
    rows = list(map(json.loads,result.splitlines()))
    require(len(rows)==len(events),'coverage')
    errors = [0.]
    for a,b in zip(rows,reference(model,events)):
        require(a.keys()==b.keys() and all(a[k]==b[k] for k in ('game','seat','frame','call','x'))
                and len(a['h'])==16 and a['logits'].keys()==b['logits'].keys(),'identity or features')
        errors.extend(abs(u-v) for u,v in zip(a['h'],b['h']))
        errors.extend(abs(a['logits'][k]-v) for k,v in b['logits'].items())
    require(max(errors)<2e-12,'forward difference')
    return result,max(errors)


def synthetic(w,binary,model):
    events = []
    for i in range(44):
        for seat in ('h0','h1'):
            k = {0:64,37:0,38:0,40:1}.get(i)
            ranked = k is not None and seat=='h0'
            goal = None
            if seat=='h0':
                if i < 12 or i in (40,41):
                    goal = 8
                elif i == 37:
                    goal = 0
            events.append(dict(game='one',seat=seat,frame=i//2+(400 if i>=36 else 0),call=i+1,
                    origin=4 if i<10 or i>20 else 8,ranked=ranked,goal=goal,
                    options=(k or 0) if ranked else 0,selected=[1.,0.,.5,.25,.75,.2] if ranked and k else None))
    events.append(dict(events[0],game='two'))
    row = model['heads']['move']
    for heads in ({'move':row},{'a'+'0'*30:row,**{'other_'+str(i):row for i in range(31)}}):
        replay(w,binary,dict(model,heads=heads),events[:3])
    output,err = replay(w,binary,model,events)
    source = w/'test.json'
    e = w/'stream.jsonl'
    e.write_bytes(b''.join(map(encode,events)))
    rejected = 0
    def run(fail=False,pin=None):
        nonlocal rejected
        out = w/'output.jsonl'
        r = subprocess.run([DOT,binary,source,pin or sha(source.read_bytes()),e,out],cwd=w,env=env(w),
                           capture_output=True,timeout=15)
        require((r.returncode!=0)==fail and (not out.exists() if fail else out.read_bytes()==output),
                'unexpected CLI result '+str(r.stderr))
        if not fail:
            out.unlink()
        else:
            rejected += 1
    run()
    run(True,'0'*64)
    bad_heads = [{}, {'move':[]}, {'x'+str(i):row for i in range(33)}]
    bad_heads += [{k:row} for k in ('encoder','update','reset','proposal','Move','9x','a-b','b'*32,'x\n')]
    for v in [dict(model,width=15),dict(model,route='0'*64),dict(model,features='other'),
              dict(model,weights=dict(model['weights'],proposal=[[0.]]))]+[dict(model,heads=h) for h in bad_heads]:
        source.write_bytes(encode(v))
        run(True)
    source.write_bytes(encode(model))
    first = events[0]
    for rows in ([dict(first,seat='h2')],[dict(first,options=65)],[dict(first,call=2)],
                 [dict(first,selected=[0.])],[dict(first,ranked=False)],[dict(first,selected=None)],
                 [dict(first,goal=0)],[dict(first,goal=None)],[dict(first,selected=[1.01]*6)],
                 [dict(first,selected=[-.01]*6)],[dict(first,options=0,selected=None)],
                 [dict(first,options=0,goal=None)],[first,dict(events[2],goal=99)],
                 [first,first],[first,events[-1],first],[dict(first,frame=1),events[2] | {'frame':0}]):
        e.write_bytes(b''.join(map(encode,rows)))
        run(True)
    return dict(events=len(events),maxError=err,negative=rejected)


def compile_route(w,originals,helper,patched):
    folder = w/('projected' if patched else 'original')
    folder.mkdir()
    src = project(originals) if patched else originals
    fixture = Path(pinned('Fixture.cs','c7c056e8a3c2ec7e9013e8b6a1256c977c2374ad47f8aafbd834e2e8164cb24a')).read_text()
    if patched:
        marker = '        PatrolBridge.Start(game,crew);'
        fixture = once(fixture,marker,'        FixtureObserver.Install(root,index);\n'+marker)
        fixture = once(fixture,'        PatrolBridge.Stop(false);',
                      '        PatrolBridge.Stop(false);\n        FixtureObserver.Detached();')
        fixture = once(fixture,'            if (tick==3) Die(0);','''            if (tick==3) Die(0);
            if (tick==4 && Environment.GetEnvironmentVariable("INTENT_FIXTURE")!=null)
                FixtureObserver.Reject(()=>Choose(0));''')
    files = dict(src,**helper['fixture_sources'](),DriverFixture=fixture)
    for k,v in files.items():
        (folder/(k+'.cs')).write_text(v)
    resource = ROOT/'duties/route-v6.json'
    require(sha(resource.read_bytes())=='ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1',
            'route weights')
    compile_bcl(folder/'Test.dll',sorted(folder.glob('*.cs'))+([HERE/'Fixture.cs',HERE/'OfflineChoice.cs'] if patched else []),
                ['-resource:'+str(resource)+',DDA.HunterPatrolWeights'])
    return folder


def recover(stream):
    events = []
    turn = None
    for line in stream.splitlines():
        entry = json.loads(line)
        c,d = entry['channel'],entry['data']
        if c=='enter':
            require(turn is None,'nested enter')
            turn = dict(game=entry['episode'],frame=entry['frame'],seat=d['seat'],call=d['call'],
                        origin=d['origin'],options=0,ranked=False,selected=None)
        elif c=='route_inputs':
            packet = json.loads(d['wire'])
            rows = packet['packet']['rows']
            turn.update(options=len(rows),ranked=True)
        elif c=='ranks':
            if rows:
                found, = (row['values'] for row in rows if row['id']==d['pick']['actual'])
                turn['selected'] = found
        elif c=='return':
            require((turn['seat'],turn['call'],turn['frame'])==(d['seat'],d['call'],entry['frame']),'join')
            events.append(dict(turn,goal=d['target']))
            turn = None
    require(turn is None,'missing return')
    return events


def routes(w,binary,model):
    helper = inputs()
    raw = original()
    control = compile_route(w,raw,helper,False)
    projected = compile_route(w,raw,helper,True)
    for name,logit in [('negative',-1.),('zero',0.),('positive',1.),('absent',None)]:
        heads = {'move':model['heads']['move']} if logit is None else {'renew':[[0.]*16+[logit]]}
        (w/('test.json.'+name)).write_bytes(encode(dict(model,heads=heads)))
    def play(folder,mode):
        work = w/mode
        work.mkdir()
        for p in folder.glob('Test.*'):
            (work/p.name).write_bytes(p.read_bytes())
        variables = env(w)
        if mode=='shadow':
            variables.update(INTENT_FIXTURE=str(w/'test.json'),INTENT_SHA=sha(encode(model)))
        output = helper['drive']((work,variables),'pair')
        return {p.name:p.read_bytes() for p in output.iterdir()}
    base = play(control,'control')
    off = play(projected,'off')
    shadow = play(projected,'shadow')
    intent = shadow.pop('shadow.jsonl')
    require(base==off==shadow,'changed route, execution, life or sample bytes')
    events = recover(base['runtime.jsonl'])
    rows,err = replay(w,binary,model,events)
    require(rows==intent,'projected predictions differ from replay')
    trace = list(map(json.loads,base['events.jsonl'].splitlines()))
    counters = [r['data']['sample']['counter'] for r in trace if r['kind']=='proposal']
    require(counters==[0,2,4,1,3,5,7] and len(events)==10 and sum(t['ranked'] for t in events)==7 and
            sum(t['ranked'] and not t['options'] for t in events)==2,'original counts')
    return dict(unchangedFiles=len(base),enters=len(events),draws=counters,empty=2,noRank=3,
                maskCombinations=4*8,maxError=err)


if __name__=='__main__':
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='intent-bcl-') as tmp:
        w = Path(tmp)
        binary = driver(w)
        model = weights()
        print(json.dumps(dict(cli=sha(binary.read_bytes()),synthetic=synthetic(w,binary,model),
                              routes=routes(w,binary,model),engineStarts=0),sort_keys=True))
