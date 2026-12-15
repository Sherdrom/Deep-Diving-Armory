"""All outcomes, commands and native-shaped rows below are hand-written, in memory."""
import io
import sys
import unittest
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import review as a
import streams
import trusted as t
from trusted import sc, spec, key, sha, encode

POOL = sc.catalogue()
SEED = next(iter(POOL))
SET, OPEN, _ = POOL[SEED]
RES = t.resources(t.ARCHIVES / t.SOURCE_ZIP)
IDS = [11,20,30]
GAME = 'fixture-test'
ROWS = [dict(id=x,values=[0,0,0,1,0,.2]) for x in (367,380)]
GRAPH = dict(ids=[367,377,380],links=[[1],[0,2],[1]],weights=RES['DDA.HunterPatrolWeights'])
W = [0,0,0,0,0,0]


def policy(n):
    return dict(schema='ordered-six-residual/1',base=[1,0,0,4,1,.5],parent=key('parent'),step=n,theta=[0.]*64)


def plan(contrast='L/N', n=1):
    return sc.prereg('demo',contrast,[SEED],n,t.BUILD,t.PROFILE,key(policy(2))+':'+key('cs'),
                     key(policy(1))+':'+key('ps') if contrast=='L/L' else None,
                     key('external') if contrast=='L/L' else None)


def request(role='L'):
    legal = [367,380]
    j = dict(episode=GAME,arm=role,source=spec.SOURCE[role],opening='o',geometry='g')
    packet = dict(domain='native-eval/1/'+GAME,weights=encode(policy(2)).decode()) if role=='L' else None
    ctx = dict(game=GAME,opening='o',geometry='g',seat='h0',frame=2,origin=377,seq=1,call=1,legal=legal)
    wire = encode(dict(context=ctx,packet=dict(version='route-descriptor/1',rows=ROWS))).decode()
    ticket = dict(game=GAME,seat='h0',frame=2,call=1,seq=1,binding=sha(wire.encode()))
    scores = []
    for i in (1,3):
        u=(i*2654435761 ^ 11*2246822519)&0xffffffff
        scores.append((((u^(u>>16))*3266489917)&65535)*1e-10)
    n=scores.index(max(scores))
    if packet:
        draw = t.head.unit(packet['domain'],0)
        idx = int(draw>=.5)
        sample = dict(index=idx,counter=0,draw=draw,scores=[4.1,4.1],probabilities=[.5,.5])
    else:
        idx,sample=n,None
    goal = legal[idx]
    rank = dict(episode=GAME,frame=2,id=11,room=377,seat='h0',seq=1,previousSeq=None,
                legal=legal,original=legal[n],scores=scores,pick=dict(actual=goal,status='external' if packet else 'sham'))
    proposal = dict(ticket=ticket,mask=[True]*2,sample=sample)
    choice = dict(ticket=ticket,source=j['source'],n=1,nIndex=n,original=legal[n],index=idx,target=goal)
    ev = [dict(kind='graph',data=GRAPH),dict(kind='proposal',data=proposal),dict(kind='choice',data=choice)]
    proof = dict(requests=[dict(seat='h0',frame=2,seq=1,neural=2,choice=3)],verdict=dict(ticks=30),deaths=[])
    raw = []
    def add(k,t,**data):
        raw.append(dict(episode=GAME,ordinal=len(raw)+1,frame=t,channel=k,data=data))
    add('starts',0,episode=GAME,ids=IDS[:2],initial=[])
    add('enter',2,seat='h0',origin=377,call=1)
    add('before',2,seat='h0',previous=None)
    add('route_inputs',2,wire=wire,binding=ticket['binding'])
    add('ranks',2,**rank)
    add('execution',2,seat='h0',seq=1,origin=377,goal=goal,legal=legal)
    add('return',2,seat='h0',call=1,target=goal)
    add('seek_enter',3,seat='h0',active=1,goal=goal)
    for k in ('callback','callback_return','seek_return'):
        add(k,3,seat='h0',seq=1,goal=goal)
    add('actions',5,seat='h0',seq=1,episode=GAME,start=2,end=5,issued=3,requests=1,
        origin=377,target=goal,legal=legal,previousSeq=None,outcome='completed',reason='arrived')
    add('closure',30,episode=GAME,end=30,sampled=30,counts=dict(h0=1,h1=0),lost=False,fallbacks=0)
    add('senses',30)
    add('positions',30)
    stats, seats = counts(1,int(role=='L'))
    ev.extend(dict(kind='life_motion',tick=t,data=dict(positions=[])) for t in range(31))
    return ev,raw,j,packet,proof,W,dict(arm=role,opening=dict(ids=IDS,spawn=[]),stats=stats,seats=seats)


def counts(n,draws):
    stats = dict(deadlines=[],choose=n,new=n,cache=0,executions=n,resumed=0,dispatched=n,
                 freshIssued=n,callbackRows=n,closed=n,feedback=0,freshFeedback=0,valid=n,draws=draws)
    return stats,{'h'+str(i):dict(calls=k,new=k,cache=0,resumed=0,executions=k,issued=k,
                freshIssued=k,callbacks=k,returns=k,seeksReturned=k,closed=k,
                received=0,freshReceived=0,valid=k,empty=0,forced=0,multi=k,successors=0,chains=0)
                for i,k in enumerate((n,0))}


def world(job,role,won,pid):
    g = job['episode']
    ev = []
    def emit(kind, tick=0, **d):
        ev.append(dict(kind=kind,tick=tick,worlds=200+tick,data=d,pid=pid,game=g))
    def command(cmd,answer):
        emit('command',cmd=cmd,answer=[answer] if isinstance(answer,str) else answer)
    emit('load',sub=job['start']['sub_path'],seed=job['opening'])
    emit('loaded',level=job['opening'],sub=job['fixture']['layout'],old=[],round=0,difficulty=0)
    command('stage begin','DDASTAGE begun')
    rooms = job['rooms']
    for x in (f'hunter 0 {rooms[0]} 70',f'hunter 0 {rooms[1]} 30',f'crewkit 1 {rooms[2]} -100'):
        command('fixture '+x,'DDAFIXTURE queued')
    command('roster deep_ghost_hunter_elite 0',['DDACAST id=11','DDACAST id=20'])
    command('roster ddacrew 1','DDACAST id=30')
    command('stage actions '+g+' N','DDAACTIONS '+g)
    command('stage release 3','DDASTAGE released 3')
    command('spararena 30 awayactive','ship=Team2 offensive=True')
    command('combat registered','DDACOMBAT registered')
    for h in IDS[:2]:
        command(f'duty {h} auto '+('follow' if role=='F' else 'adaptive'),'role=hunter')
        if role!='F':
            command(f'duty {h} hunter station','station=Hunter')
        command(f'breach {h} on','DDABREACH on')
        command(str(h),f'id={h} N8 role=hunter executor=registered barrier=None ')
        command(f'duty {h}','Follow' if role=='F' else 'station=Hunter route=6')
        if role=='F':
            emit('follow_role',id=h,entries=64,follow=64,route=False,relay=False,station=False)
    emit('graph',**GRAPH)
    profile = [dict(x,id=str(i)) for i,x in zip(IDS,job['profile'])]
    emit('stage',ids=IDS,profile=profile,inactive=0,**{'round':0,'global':0,'physics':0})
    start = None
    for tick in range(31):
        emit('eligibility',tick,clients=0,sandbox=True,manager=False,declared=True,member=False,mode='no-manager')
        if not tick:
            emit('life_start',ids=IDS,rule=sc.RULE,episode=g,mode='no-manager')
        refs=[]
        if tick==30:
            ref = dict(id=30,slot=2,tick=tick)
            emit('life_end',tick,key=ref,same=True,state=dict(id=30,hull=rooms[2],dead=True,down=True,
                 lastattacker=11 if won else 0,captured=False),cause=None,killer=None)
            refs.append(ref)
        pos = [dict(id=h,hull=r,x=0,y=0) for h,r in zip(IDS,rooms) if h!=30 or not refs]
        emit('life_motion',tick,positions=pos,refs=refs)
        if tick%30:
            continue
        if role=='F':
            for h in IDS[:2]:
                emit('follow_sample',tick,id=h,count=0,action=None)
        states=[dict(id=x['id'],hull=x['hull'],dead=False,down=False,lastattacker=0,captured=False) for x in pos]
        actors=[dict(removed=False,loss=0,position=x,state=s) for x,s in zip(pos,states)]
        raw=['DDARAID removed=False entrantVitalityLoss=0 '+' '.join(f'{k}={v}' for k,v in s.items()) for s in states]
        emit('life_sample',tick,bodies=1,raw=raw,refs=refs,positions=actors,
             **{'round':tick/60,'global':tick/60,'physics':tick/60})
        if not tick:
            start = dict(ids=IDS,spawn=[[0,0,0,r,1] for r in rooms],motion=pos,map=key(GRAPH),sample=actors,profile=profile)
    emit('life_endpoint',30,win=won,terminal=True,states=states,refs=refs,decisions=0)
    emit('command',30,cmd='stage actionend',answer=['DDAACTIONS ended'])
    return ev,start


def trial(plan, repeat):
    """Handmade in-memory fixture. No release, approval or file is created."""
    with ZipFile(t.ARCHIVES/'probe134-offline-20261215-aFx8tonJ.zip') as z:
        template, = t.unpack(z.read('evidence/jobs.json'))
    assert key([template])==spec.TEMPLATE
    label = 'a' if repeat==1 else 'b'
    name = 'demo'+str(repeat)
    engine = {t.DDA:t.BUILD,'Probe.dll':key('probe'),'DedicatedServer.dll':key('headless'),
              spec.PREFIX+OPEN['fixture']['layout']+'.sub':OPEN['sub']}
    registry = dict(schema='native-eval-openings/1',set=SET,openings=[x for tag,x,_ in POOL.values() if tag==SET])
    lanes = {}
    for k in 'ab':
        x = plan['arms']['A' if k==label else 'B']
        pub = None
        if x['mode']=='L':
            pub = dict(file='resident-finished-9999-0123456789abcdef.json',pin=key('pin'),receipt=key('synthetic'),
                       model=x['model'],state=x['state'],step=2 if k==label else 1)
        lanes[k] = dict(role=x['mode'][0].upper(),published=pub)
    e = dict(schema='native-eval/1',run=name,base=spec.BASE,code=t.CODE,registry=registry,allow=key(registry),
             seeds=plan['seeds'],lanes=lanes,template=template,training=False,updates=0,holdout=False,engineRandomnessLocked=False)
    v = dict(root='/synthetic.abcdefgh/'+name,table={},cap=len(e['seeds']))
    item = dict(series=plan['series'],repeat=repeat,childSlot=label,archive='/nonexistent/'+name,
                **{x:key(x+name) for x in ('sha256','request','approval','receipt')})
    r = dict(collection=SET,engine=dict(workers=[42,43]),raw={},records={})
    files = {}
    members = []
    for k,pid in zip('ab',r['engine']['workers']):
        prefix = 'run/output/'+k+'/'
        def put(name,x):
            files[prefix+name+'.json']=encode(x)
        pub = lanes[k]['published']
        deployment = spec.project(e,engine,'abcdefgh',k,policy(pub['step']) if pub else None)
        for field,obj in deployment.items():
            put(field,obj)
        j,job = deployment['plan']['jobs'][0],deployment['jobs'][0]
        g,role = j['episode'],j['arm']
        exe = v['root']+'/unit-'+k+'/game/Probe'
        manifest = dict(pid=pid,entry=engine['Probe.dll'],plan=key(deployment['plan']),exe=exe,image=sha(exe.encode()),
                        birth=1,parent=1,nonce=key(g))
        table = dict(keys=[x["episode"] for x in deployment["jobs"]],**{s:key(deployment[s]) for s in ('plan','jobs','permit')})
        z = dict(table,entry=manifest['entry'],exe=exe,image=manifest['image'],name=k,
                 engineStarts=1,engine=key(engine),base=dict(trust=key('trust')))
        v['table'][k]=dict(table,freeze=key(z))
        put('engine',engine)
        put('manifest',manifest)
        put('freeze',z)
        put('finish',dict(deleted=True,pid=pid,absent=dict(code=1),base=z['base'],trust=z['base']['trust']))
        put('observed',dict(pid=pid,birth=1,owner=1,nonce=key(g),waitPid=pid,exit=0,gone=True,fault=None,after=dict(code=1)))
        put('source/route-v6',[1.4017351,1.1580048,4.2281036,2.0971134,1.1283922,-2.6637294])
        def row(kind,data,tick=30,worlds=230,game=None):
            return dict(kind=kind,data=data,tick=tick,worlds=worlds,pid=pid,game=g if game is None else game)
        pre = [row('boot',dict(exe=exe,entry=z['entry'],sha=engine['DedicatedServer.dll']),0,0,''),
               row('content',dict(errors=[],mods=[dict(path=str(Path(exe).parent/t.DDA),sha=t.BUILD)]),0,0,''),
               row('ready',dict(clients=0,started=False,peer=None,steam=False,errors=[]),0,0,'')]
        capture = {'runtime.jsonl':b''}
        decisions, r['records'][k] = [], []
        for ix,(j,job) in enumerate(zip(deployment['plan']['jobs'],deployment['jobs'])):
            g = j['episode']
            ev,start = world(job,role,k==label,pid)
            ev.insert(0,row('binding',dict(index=ix,episode=g,job=key(j),deployment=key(job),plan=z['plan'],permit=z['permit'],
                           cursor=0,baseline=GRAPH['weights'],source=j['source'],packet=j['packet'],authorized=False),0,0))
            empty = dict(counts=dict.fromkeys(a.TABLES,0),table=dict(n=[0]*3,handles=[False]*4,bindings=[False]*3,counters=[0]*9,labels=[False]*5))
            old = [False]*6*(ix+1)
            cohorts = [dict(alive=0)]*11*(ix+1)
            ev.extend([row('isolated',empty),row('cohorts',dict(rows=cohorts)),row('clear_check',empty),row('clear',dict(old=old)),
                       row('retention_start',{}),row('retention',dict(index=ix,subscribers=0,alive=old,after=old)),
                       row('round_end',dict(index=ix,episode=g,requests=0,cursor=0,updates=0,authorized=False))])
            for line in ev:
                line["worlds"]+=230*ix
            proof = t.life.inspect(ev,g,pid,IDS,sc.RULE)
            stats,seats = counts(0,0)
            record = dict(episode=g,pair=j['pair'],pid=pid,opening=start,scenario=j['scenario'],policy=j['source'],
                          arm=role,checks=31,samples=2,trainable=False,trainingDraws=0,updates=0,
                          follow=[0,0] if role=='F' else None,stats=stats,seats=seats,offset=dict(events=len(pre),runtime=4*ix),
                          verdict=proof['verdict'],deaths=proof['deaths'])
            r['records'][k].append(record)
            raw = [('starts',dict(episode=g,ids=IDS[:2],initial=start['spawn'])),
                   ('closure',dict(episode=g,end=30,sampled=30,counts=dict(h0=0,h1=0),lost=False,fallbacks=0)),
                   ('senses',{}),('positions',{})]
            rb = b''.join(encode(dict(channel=c,data=x,frame=30 if i else 0,episode=g,ordinal=i+1)) for i,(c,x) in enumerate(raw))
            def tape(xs):
                return b''.join(encode(dict(x,wall=i,mono=i)) for i,x in enumerate(xs))
            capture['runtime.jsonl']+=rb
            gate = encode(dict(index=ix,episode=g,pid=pid,nonce=manifest['nonce'],events=sha(tape(pre+ev)),runtime=sha(capture['runtime.jsonl']))).rstrip()
            files[prefix+f'gate{ix}.ready']=gate
            phase = 'final' if ix+1==v['cap'] else 'between'
            pre.extend(ev+[row('ack',dict(index=ix,offer=sha(gate))),row(phase+'_check',empty),row(phase,dict(old=old))])
            capture[g+'.registration']=encode(dict(game=g,opening=j['opening'],geometry=j['geometry']))
            for c,x in raw:
                capture[c+'.jsonl']=capture.get(c+'.jsonl',b'')+encode(x)
            decision = dict(job=g,index=ix,firstEndpoint=30,guard=dict(fault='',liveCount=0),offer=sha(gate),
                            retained=0,cohorts=cohorts,stats=stats,evaluation=record)
            put('decision'+str(ix),decision)
            decisions.append(decision)
            for line in pre[-3:]:
                line['worlds']+=230*ix
        capture['events.jsonl']=tape(pre+[row('done',dict(updates=0,authorized=False,worlds=230*v['cap']),worlds=230*v['cap'])])
        r['raw'][k]={name:sha(x) for name,x in capture.items()}
        files.update({prefix+'capture/'+name:x for name,x in capture.items()})
        result = dict(pid=pid,status='PASS',deleted=True,updates=0,exit=0,authorized=False,decisions=decisions)
        put('result',result)
        members.append(dict(status='PASS',claims=key(result),jobs=v['cap'],pid=pid))
    return files,item,(v,e,engine,r),members


def read_trial(tr):
    f,item,batch,ms = tr
    return [a.lane(f,item,batch,k,m,RES)[0] for k,m in zip('ab',ms)]



def memory_archive(p):
    """Assemble an intentionally non-deployable toy inventory. It never leaves BytesIO."""
    files,item,(v,e,engine,r),ms = trial(p,1)
    root = t.ROOT
    s = root/'native_eval'
    pending = {'eval.json':encode(e),'engine.json':encode(engine),
               'source/evalspec.py':(s/'evalspec.py').read_bytes(),
               'source/evalguard.py':(s/'evalguard.py').read_bytes(),
               'dependencies.json':(s/'dependencies.json').read_bytes()}
    for path,split in [('policy110/head.py','def log_gradient('),('probe113/life.py','def settle(')]:
        code = (root/path).read_text().partition(split)[0].rstrip()
        pending['source/'+Path(path).name] = (code.replace('neural','proposal')+'\n').encode()
    v.update(schema='native-eval-release/1',model='frozen-eval/1',mode='duo' if v['cap']==1 else 'pair',groups=[['a','b']],training=False,
             updates=0,delay=4,evaluation=key(e),files={n:sha(b) for n,b in pending.items()},
             expected={n[len('run/output/'):]:sha(b) for n,b in files.items() if n.endswith('freeze.json')})
    req = item['request'] = key(v)
    # Both the run and the assessment are synthetic, with a permanently expired clock.
    ap = item['approval'] = key(dict(schema='native-eval-approval/1',run=e['run'],request=req,evaluation=key(e),
          allow=e['allow'],seeds=e['seeds'],lanes=e['lanes'],engineStarts=2,delay=4,retries=0,games=2*v['cap'],
          training=False,updates=0,expires=2))
    c = dict(run=e['run'],at=1,expires=2,approval=ap,request=req,evaluation=key(e))
    wave = dict(members=ms,launchGap=4)
    r['engine'].update(status='PASS',request=req,jobs=2*v['cap'],training=False,authorized=False,updates=0,hashes=[key(wave)])
    r.update(schema='native-eval-receipt/1',status='PASS_NATIVE_EVALUATION',request=req,approval=ap,
             evaluation=key(e),run=e['run'],registry=e['allow'],lanes=e['lanes'],pairs=t.reader.paired(e,r['records']),
             direction='a-b',engineRandomnessLocked=False,holdout=False,authorized=False,trainable=False,
             updates=0,trainingDraws=0)
    item['receipt']=key(r)
    files.update({'run/pending/'+k:b for k,b in pending.items()})
    files.update({'receipt.json':encode(r),'review_eval.py':(s/'review_eval.py').read_bytes(),
                  'verify.sh':f'set -eu\npython3 -I -B -S review_eval.py run {req} {ap}\n'.encode(),
                  'run/wave-a-b/signed.json':encode(wave),'run/summary.json':encode(r['engine']),
                  'run/pending/request.json':encode(v),'run/eval-claim.json':encode(c)})
    files['SHA256SUMS']=''.join(sha(b)+'  '+k+'\n' for k,b in sorted(files.items())).encode()
    z = io.BytesIO()
    with ZipFile(z,'w') as writer:
        for k,b in files.items():
            writer.writestr('evidence/'+k,b)
    item['sha256']=sha(z.getvalue())
    return item,z.getvalue()


class TestReview(unittest.TestCase):
    def test_end_to_end_in_memory(self):
        p = dict(plan('L/follow'),seeds=list(POOL)[:2])
        item,body = memory_archive(p)
        standard = Path.open
        def files(path,*args,**kwargs):
            return io.BytesIO(body) if str(path)==item['archive'] else standard(path,*args,**kwargs)
        with patch.object(Path,'open',files):
            projection,report = a.review(p,[item],t.ARCHIVES/t.SOURCE_ZIP)
            self.assertEqual(report['projection'],key(projection))
            self.assertEqual(report['score']['completePairs'],2)
            for label in ('approval','request','sha256','receipt'):
                with self.subTest(label=label),self.assertRaises(ValueError):
                    a.review(p,[dict(item,**{label:key('wrong')})],t.ARCHIVES/t.SOURCE_ZIP)
            with self.assertRaises(ValueError):
                a.review(dict(p,arms=dict(p['arms'],A=dict(p['arms']['A'],state=key('other')))),
                         [item],t.ARCHIVES/t.SOURCE_ZIP)
    def test_all_contrasts_swapped(self):
        for mode in ('L/N','L/L','L/follow'):
            p = plan(mode,2)
            cases = [trial(p,n) for n in (1,2)]
            a.plan_groups(p,[x[1] for x in cases])
            gs = [g for case in cases for g in read_trial(case)]
            self.assertEqual([x['arm'] for x in gs],list('ABBA'))
            # Only synthetic game IDs and source enter the real score reducer in tests.
            for x in gs:
                x['game']='fixture-'+x['game']
                x['receipt']['game']=x['game']
                for e in x['life']:
                    e['game']=x['game']
                    if e['kind']=='life_start':
                        e['data']['episode']=x['game']
            report = a.independent(p,dict(schema='n8-paired-evidence/1',plan=key(p),source='fixture',games=gs))
            self.assertEqual(report['primary']['delta'],1)
            self.assertEqual(report['pairsBtoA']['0->1'],2)
            self.assertEqual(report['arms']['B']['valid'],None if mode=='L/follow' else 0)

    def test_reject_incomplete_or_changed(self):
        tr = trial(plan(),1)
        cap='run/output/a/capture/'
        for k in ['events.jsonl','runtime.jsonl','starts.jsonl','closure.jsonl']:
            with self.subTest(k=k),self.assertRaises(ValueError):
                copy=deepcopy(tr)
                copy[0][cap+k]=copy[0][cap+k][:-1]
                copy[2][3]['raw']['a'][k]=sha(copy[0][cap+k])
                read_trial(copy)
        for what in ('registration','pid','gate','exit','job','role'):
            with self.subTest(what=what),self.assertRaises(ValueError):
                copy=deepcopy(tr)
                files,_,(v,e,_,r),_=copy
                if what=='registration':
                    files[cap+r['records']['a'][0]['episode']+'.registration']=b'{}'
                if what=='pid': r['engine']['workers'][0]=43
                if what=='gate': files['run/output/a/gate0.ready']+=b'\n'
                if what=='exit': files['run/output/a/finish.json']=encode(dict(deleted=False))
                if what=='job': v['table']['a']['jobs']=key(9)
                if what=='role': e['lanes']['a']['published']['state']=key('different')
                read_trial(copy)

    def test_actions(self):
        for role in ('L','N'):
            rows=streams.tickets(*request(role))
            self.assertEqual((len(rows),rows[0]['issued'],rows[0]['end']),(1,3,5))
        for what in ('mask','domain','counter','goal','callback','receipt','seat'):
            with self.subTest(what=what),self.assertRaises(ValueError):
                args=request()
                ev,raw=args[:2]
                if what=='domain': args[3]['domain']='sample'
                if what=='counter': ev[1]['data']['sample']['counter']=1
                if what=='mask': ev[1]['data']['mask'][1]=False
                if what=='goal': ev[2]['data']['target']=0
                if what=='callback': raw[9]['data']['seq']=2
                if what=='receipt': raw[2]['data']['previous']={}
                if what=='seat': raw[4]['data']['seat']='h1'
                streams.tickets(*args)

    def test_grid(self):
        p = plan(n=2)
        items=[trial(p,n)[1] for n in (1,2)]
        for bad in (items[:1],items[:1]*2,[items[0],dict(items[1],childSlot='a')],
                    [items[0],dict(items[1],series='other')]):
            with self.assertRaises(ValueError):
                a.plan_groups(p,bad)

    def test_life_death_and_first_endpoint(self):
        job = dict(episode=GAME,profile=[{}, {}, {}],opening='x',rooms=[377,377,367],
                   start=dict(sub_path='s'),fixture={'layout':'example'})
        ev,_ = world(job,'N',True,7)
        self.assertTrue(t.life.inspect(ev,GAME,7,IDS,sc.RULE)['verdict']['win'])
        for kind in ('life_end','life_sample','life_motion','life_endpoint'):
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                missing=next(x for x in ev if x['kind']==kind)
                t.life.inspect([x for x in ev if x is not missing],GAME,7,IDS,sc.RULE)
        end=next(x for x in ev if x['kind']=='life_end')
        end['data']['state']['dead']=False
        with self.assertRaises(ValueError):
            t.life.inspect(ev,GAME,7,IDS,sc.RULE)

    def test_inventory_never_imports(self):
        def package(name):
            b = io.BytesIO()
            body = b'raise AssertionError("archive executed")'
            with ZipFile(b,'w') as z:
                z.writestr('evidence/'+name,body)
                z.writestr('evidence/SHA256SUMS',(sha(body)+'  '+name+'\n').encode())
            b.seek(0)
            return b
        z=package('review_eval.py')
        self.assertIn('review_eval.py',t.bundle(z,sha(z.getvalue())))
        z=package('run/../script')
        with self.assertRaises(ValueError):
            t.bundle(z,sha(z.getvalue()))

if __name__=='__main__':
    unittest.main(verbosity=2)
