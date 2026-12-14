"""Hermetic process test for the receipt CLI. Generated inputs never leave TemporaryDirectory."""
from pathlib import Path
import tempfile, subprocess, sys, json, shutil, unittest, hashlib
from zipfile import ZipFile
from prepare import HERE, OLD, ARCH108, stage, put, sha
from decisions import select,validate_policy

def records(p,rows):
    p.write_text(''.join(json.dumps(r)+'\n' for r in rows))

def fixture(p):
    (p/'base108').mkdir()
    shutil.copyfile(OLD/'verify.py',p/'base108/verify.py')
    with ZipFile(ARCH108) as z:
        for f in z.namelist():
            if f.startswith('pinned/') and f.endswith('.py'):z.extract(f,p)
    shutil.copyfile(HERE/'policy.json',p/'policy.json')
    h=sha(p/'policy.json')
    game='synthetic-unit-only'
    ids=[1,2,3]
    job=dict(episode=game,opening='dda-duty-27255',geometry='unit',seed=27255,mode='N',tier=8,build='test',
              fixture=dict(home=1,target=2,layout='unit'),profile=[{}]*3,rooms=[1,1,2],sub='map',start=dict(sub_path='unit'))
    initial=[[0,0,0,x,1] for x in job['rooms']]
    put(p/'jobs.json',[job,dict(job,seed=27262)])
    put(p/'reference.json',[dict(job=job,initial=initial),{}])
    engine='75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62'
    put(p/'source.json',dict(base=dict(trust='t'),dda='test'))
    put(p/'engine.json',{'DedicatedServer.dll':engine,'unit':'map','fake.dll':'test'})
    exe='/synthetic/Probe'
    def sample(path):
        return dict(t=.01,kind='live',exe=path,state='S',pid=123,ip=0,children=[],probe=[1,0,0],rssKiB=1)
    watch=dict(samples=[sample(exe)],pid=123,waitPid=123,deleted=True,gone=True,exit=0,trust='t',worlds=210,
        staged=1,started=2,reapedAt=4,removedAt=5,began=1,elapsed=2,limit=180,fault='',maxRSSBytes=1)
    fault=dict(watch,exit=-9,fault='fixture')
    edge=dict(watch,sample=dict(sample('/bin/sleep'),exe='<defunct>',state='Z',rssKiB=0))
    put(p/'fixtures.json',dict(normal=dict(watch,samples=[sample('/bin/sleep')]),fault=fault,timeout=fault,edge=edge))
    release=dict(schema='probe-one/1',files={},entry='unit',qualification='engineering-only')
    put(p/'release.json',release)
    parent=sha(p/'release.json')
    put(p/'freeze.json',dict(entry='unit',files={'policy.json':h,'release.json':parent},development=0,parent=parent))
    put(p/'plan.json',dict(seeds=[27255],start=0,freeze=sha(p/'freeze.json')))
    put(p/'finish.json',dict(end=6,baseline=dict(trust='t'),gone=[123]))
    d=p/'27255';d.mkdir()
    put(d/'watch.json',watch)
    records(d/'boundary.jsonl',[
        dict(kind='spawn',data=dict(pid=123,exe=exe,started=2)),
        dict(kind='sample',data={k:v for k,v in sample(exe).items() if k!='kind'}),
        dict(kind='wait',data=dict(pid=123,exit=0,elapsed=2)),dict(kind='gone',data=dict(pid=123,gone=True))])
    (d/'policy.sb').write_text(f'(deny network*)(deny process-fork)(deny process-exec)(deny file-write*)(deny file-read* (subpath "/ResearchArchives")(subpath "/evidence"))(allow process-exec (literal "{exe}"))')
    put(d/'intent.json',dict(dev=False,job=job,exe=exe,key=d.name,profile=sha(d/'policy.sb'),freeze=sha(p/'freeze.json'),entry='unit',policy=h))
    rows=[];events=[]
    def ev(kind,t,**data):events.append(dict(game=game,kind=kind,tick=t,worlds=t+180,pid=123,wall=t,data=data))
    def add(channel,t,**data):
        rows.append(dict(episode=game,ordinal=len(rows)+1,frame=t,channel=channel,data=data))
    ev('boot',0,version='1.15.38.1',exe=exe,engine='/synthetic/DedicatedServer.dll',entry='unit',sha=engine)
    ev('content',0,errors=[],packages=['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory','GunsmithFramework',
        'Press-R-to-Reload','Vanilla_Components_Expanded'],mods=[dict(path='/synthetic/fake.dll',sha='test')])
    ev('hook',0,method='DDA.EnemyAI.GuardSystem.Update')
    ev('ready',0,clients=0,steam=False,peer=None,started=False,errors=[],elapsed=.2)
    ev('loaded',0,level=job['opening'],sub='unit',round=0,difficulty=0,bodies=1,entities=3,ways=2)
    for cmd,out in [('1','id=1 N8  station=Hunter  route=6  executor=registered  barrier=None '),
        ('2','id=2 N8  station=Hunter  route=6  executor=registered  barrier=None '),('duty 1','ok'),('duty 2','ok'),
        ('spararena 3 awayactive','ship=Team2 offensive=True'),('stage actions '+game+' N','DDAACTIONS '+game),
        ('stage actionend','DDAACTIONS ended')]:ev('command',0,cmd=cmd,answer=[out])
    ev('stage',0,ids=ids,profile=[dict(id=x) for x in ids],**{'round':0,'global':0,'physics':0})
    add('starts',0,episode=game,ids=ids[:2],initial=initial)
    for t in range(31):
        states=[dict(id=i,removed=False,dead=False,down=i==3 and t==30,captured=False,
                     lastattacker=int(i==3 and t==30),hull=2 if i==3 or t>=4 else 1) for i in ids]
        motion=[dict(id=i,x=t,y=0,hull=s['hull'],path=1,dead=False) for i,s in zip(ids,states)]
        ev('motion',t,positions=motion)
        if t in (0,30):
            direct=[dict(m,last=s['lastattacker'],captured=False,removed=False,down=s['down'],loss='0.000') for s,m in zip(states,motion)]
            ev('sample',t,bodies=1,raw=['DDARAID '+' '.join(f'{k}={v}' for k,v in s.items())+' entrantVitalityLoss=0.000' for s in states],
               positions=direct,**{'round':t/60,'global':t/60,'physics':t/60})
        if t==1:
            for n,seat in enumerate(['h0','h1'],1):
                legal=[2,3]
                c=dict(game=game,opening=job['opening'],geometry='unit',seat=seat,frame=1,seq=1,call=1,origin=1,legal=legal)
                packet=dict(version='route-descriptor/1',rows=[dict(id=i,values=[1,1,1,1/(i-1),0,1]) for i in legal])
                wire=json.dumps(dict(context=c,packet=packet))
                binding=hashlib.sha256(wire.encode()).hexdigest()
                add('enter',1,seat=seat,call=1,origin=1)
                add('before',1,seat=seat,previous=None)
                add('route_inputs',1,wire=wire,binding=binding)
                ticket=dict(game=game,seat=seat,frame=1,call=1,seq=1,binding=binding)
                ev('choice',1,n=n,ticket=ticket,index=0,count=2,target=2,nIndex=1,original=3,policy=h)
                add('ranks',1,seat=seat,seq=1,id=n,room=1,episode=game,frame=1,legal=legal,scores=[1,2],
                    original=3,pick=dict(actual=2,status='external'),previousSeq=None)
                add('execution',1,seat=seat,seq=1,origin=1,goal=2,legal=legal)
                add('return',1,seat=seat,call=1,target=2)
                add('seek_enter',1,seat=seat,active=1,goal=2,origin=1)
                for k in ('callback','callback_return','seek_return'):add(k,1,seat=seat,seq=1,goal=2)
        if t==4:
            for a in ['h0','h1']:
                add('actions',4,episode=game,actor=a,seq=1,origin=1,target=2,previousSeq=None,start=1,end=4,issued=1,
                    legal=[2,3],requests=1,samples=3,roomChanges=1,openPath=2,unreachable=0,lastRoom=2,outcome='completed',reason='entered')
    add('closure',30,episode=game,end=30,sampled=30,counts=dict(h0=1,h1=1),lost=False,fallbacks=0)
    for k in ['senses','positions']:add(k,30,episode=game)
    ev('endpoint',30,terminal=True,win=True,decisions=2,states=states,load=.5,sim=.4)
    ev('clear',30,seconds=.1,**dict.fromkeys('entities items characters subs level bodies coroutines events seats errors started peer clients'.split(),0))
    ev('done',30,dev=False,worlds=210,policy=h)
    records(d/'events.jsonl',events)
    records(d/'runtime.jsonl',rows)
    for k in 'starts route_inputs ranks actions closure senses positions'.split():
        records(d/(k+'.jsonl'),[r['data'] for r in rows if r['channel']==k])
    return d,rows,events

class Receipt(unittest.TestCase):
    def test_cli(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);d,rows,events=fixture(p)
            cmd=[sys.executable,'-I','-B',HERE/'receipt.py','27255']
            result=json.loads(subprocess.check_output(cmd,cwd=p))
            self.assertEqual(result['choices']['counts']['issued'],2)
            self.assertTrue(result['states']['win'])
            put(d/'receipt.json',result)
            top=json.loads(subprocess.check_output(cmd[:-1],cwd=p))
            self.assertEqual(top['complete'],1)
            self.assertEqual(top['status'],'PARTIAL')  # No subsequent personal receipt.
            self.assertFalse(top['external'])
            for tag in ['callback','callback_return','seek_return','before','execution','return']:
                damaged=[r for r in rows if r['channel']!=tag]
                records(d/'runtime.jsonl',damaged)
                self.assertNotEqual(subprocess.run(cmd,cwd=p,capture_output=True).returncode,0,tag)
            records(d/'runtime.jsonl',rows)
            for tag in ('sample','choice','motion','endpoint'):
                records(d/'events.jsonl',[r for r in events if r['kind']!=tag])
                self.assertNotEqual(subprocess.run(cmd,cwd=p,capture_output=True).returncode,0,tag)
    def test_scores(self):
        with ZipFile(ARCH108) as z:
            ranks=list(map(json.loads,z.read('formal/ranks.jsonl').splitlines()))
            self.assertEqual(len(ranks),10)
            for r in ranks:self.assertEqual(r['original'],r['legal'][r['scores'].index(max(r['scores']))])
        self.assertEqual(select([1]*6,[]),-1)
        with self.assertRaises(ValueError):validate_policy(dict(schema='ordered-six/1',weights=[1]*6,score=1))

if __name__=='__main__':unittest.main()
