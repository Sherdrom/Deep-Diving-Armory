"""No game code is executed. The only runnable assembly is a BCL selection fixture."""
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import prepare_eval as prep
import review_eval
from prepare_eval import projection as pr, base, spec as s, evalguard

A = 'L:resident-finished-0204-9f08b52693a45b46.json:9a5d888937a1614855569ff629b8c497c2e195506dbf79ac38a3de7da9a7eb71'
B = 'L:resident-finished-0202-9f08b52693a45b46.json:05a79d715e61699f0a4aaa288e0881e3cf4ab3c0c470b5160fb29847fc93847e'
LAYOUT = 'deep_meet_on_the_battleground1'
SUB = '6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412'
OPEN = dict(schema='native-eval-openings/1',set='development-wreck-test',
            openings=[dict(seed=n,sub=SUB,fixture=dict(layout=LAYOUT,home=h,target=t,
                      hops=k,side=-1,hunterKit=0,entrantKit=1,hunters=2))
                      for n,h,t,k in [(210058,377,367,2),(210398,375,372,1)]])

BCL = r'''
using System;
using System.Linq;
using System.Reflection;
using System.Text.Json;
static class Reads {
    internal static object Read(FieldInfo f,object owner,string where)=>throw new Exception("not a game");
}
class Pure {
    static void Main(string[] args) {
        using var doc=Resident.Load();
        int i=int.Parse(args[0]);
        var job=doc.RootElement[i];
        if(args.Length==2) { Probe.Tape(job,i); return; }
        var game=job.GetProperty("episode").GetString();
        void Record(string kind,object data)=>Console.WriteLine(JsonSerializer.Serialize(new {kind,data}));
        var r=new Resident(job,i,Record);
        var next=(Func<string,string,int,int,int,int,int[],double[],int>)AppDomain.CurrentDomain.GetData("probe.evaluate");
        int[] seen={0,0};
        for(int k=0;k<4;k++){
            int side=k%2, seq=++seen[side], frame=k+1;
            var seat="h"+side;
            var legal=Enumerable.Range(1,k).ToArray();
            var scores=legal.Select(id=>(double)id).ToArray();
            int original=legal.LastOrDefault();
            var context=new {game,seat,seq,call=seq,frame,origin=77,legal,
                opening=job.GetProperty("opening"),geometry=job.GetProperty("geometry")};
            var rows=legal.Select(id=>new {id,values=new double[]{0.5,0,0.25,1.0/id,0.0,0.6}}).ToArray();
            var wire=JsonSerializer.Serialize(new {context,packet=new {version="route-descriptor/1",rows}});
            try {
                var pick=next(wire,seat,seq,frame,77,original,legal,scores);
                Record("returned",new {pick,wire});
            } catch(InvalidOperationException e) when(Trust.Role=="F" && e.Message=="unexpected follow ranking") {
                Record("rejected",new {r.Count}); return;
            }
        }
    }
}'''


def compile_offline(w,d,src,full):
    dotnet = Path(shutil.which('dotnet')).resolve()
    sdk = sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs = sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    b = s.load(d/'build.json')
    s.need(base.pin(sdk)==b['compiler'] and s.key({p.name:base.pin(p) for p in refs})==b['reference'],'compiler')
    env = dict(HOME=str(w),TMPDIR=str(w)+'/',PATH='/usr/bin:/bin',DOTNET_PROCESSOR_COUNT='1',
               DOTNET_CLI_HOME=str(w),DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',
               DOTNET_EnableDiagnostics='0',DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
               DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',DOTNET_gcServer='0')
    def compile_to(dest,files,libs):
        subprocess.run([dotnet,sdk,*s.load(d/'Probe.build')['options'],'-out:'+str(dest),
                        '-pathmap:'+str(src)+'=/__resident',*['-r:'+str(p) for p in libs],*files],
                       cwd=src,check=True,env=env,timeout=60)
    # Static metadata references only. Never run this image.
    install = HERE.parents[4]
    libs = [install/name for name in b['refs']]
    s.need(all(base.pin(p)==b['refs'][p.name] for p in libs),'reference metadata')
    if full:
        compile_to(w/'static-only.dll',sorted(src.glob('*.cs')),refs+libs)
    (w/'Pure.cs').write_text(BCL)
    # Exercise Stage's actual ordering expression, including interleaved entity IDs.
    order, = re.findall(r'\.OrderBy\(d=>Array\.IndexOf\(ids,int\.Parse\(d\["id"\]\)\)\)',(src/'Entry.cs').read_text())
    (w/'Tape.cs').write_text(base.once((HERE/'test_flow.cs').read_text(),'/* Ordering from projected Stage */',order))
    executor = HERE.parent/'duties/training/ActionExecutor.cs'
    witness, = [v for k,v in s.load(d/'source.json')['tree'].items() if k.endswith('/EnemyAI/ActionExecutor.cs')]
    s.need(base.pin(executor)==witness, 'deployed action executor')
    unit = w/'Pure.dll'
    compile_to(unit,[w/'Pure.cs',w/'Tape.cs',executor,
                     *[src/(k+'.cs') for k in ('Resident','HotPolicy','Scorer','Trust','Follow','Life')]],refs)
    base.write(w/'Pure.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',framework=dict(
        name='Microsoft.NETCore.App',version='11.0.0'))))
    def exercise(p,i,flow=False):
        (p/'capture').mkdir(exist_ok=True)
        game = s.load(p/'jobs.json')[0]['episode']
        lines = subprocess.check_output([dotnet,unit,str(i)]+(['flow'] if flow else []),
                                        env=dict(env,GAME=game,N8_RESEARCH_OUTPUT=str(p/'capture')),
                                        cwd=p,timeout=12)
        return [json.loads(x) for x in lines.splitlines()]
    return exercise


class Evaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(dir='/private/tmp',prefix='eval-test-')
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.path = cls.root/'open.json'
        w1 = HERE.parent/'eval_splits/openings-01.json'
        s.need(base.pin(w1)=='9a05ac0f36d012758c842a3604cae43cdf53a3eb6012ec50b15a4d650386e549','W1 input')
        cls.registry = json.loads(w1.read_bytes(),object_pairs_hook=s.head.strict)
        s.exact(cls.registry,dict(OPEN,set='n8dev01'),'W1 fixtures')
        base.write(cls.path,cls.registry)
        cls.e = prep.draft('check',cls.path,s.key(cls.registry),[210058,210398],A,'F')
        cls.models = prep.resolve(cls.e)
        cls.engine = prep.template()[1]

    def test_registry(self):
        a,b = s.validate(self.e,self.engine)
        self.assertEqual([a['rooms'],b['rooms']],[[377,377,367],[375,375,372]])
        self.assertEqual(a['start']['sub_path'],b['start']['sub_path'])
        f = HERE.parents[4]/a['start']['sub_path']
        self.assertEqual(base.pin(f),SUB)
        xml = ET.fromstring(gzip.decompress(f.read_bytes()))
        self.assertEqual((xml.get('name'),xml.get('type')),(LAYOUT,'Wreck'))
        self.assertTrue(set(a['rooms']+b['rooms'])<={int(x.get('ID')) for x in xml if x.tag=='Hull'})
        ids = sorted(int(x.get('ID')) for x in xml if int(x.get('ID',0))>0)
        self.assertEqual(ids,list(range(1,len(ids)+1)))
        for h in set(a['rooms']+b['rooms']):
            x,y,w,height = map(int,next(i for i in xml if i.tag=='Hull' and i.get('ID')==str(h)).get('rect').split(','))
            self.assertTrue(any(i.tag=='WayPoint' and i.get('spawn')=='Path' and i.get('IsDisabled')=='false'
                and x<int(i.get('x'))<x+w and y-height<int(i.get('y'))<y for i in xml))
        for seeds in ([210398,210398],[1],[],[1,2,3]):
            with self.assertRaises(ValueError):
                s.validate(dict(self.e,seeds=seeds),self.engine)
        for mod in [dict(sub='0'*64),dict(fixture=dict(OPEN['openings'][0]['fixture'],layout='../sub'))]:
            reg = dict(OPEN,openings=[dict(OPEN['openings'][0],**mod),OPEN['openings'][1]])
            with self.assertRaises(ValueError):
                s.validate(dict(self.e,registry=reg,allow=s.key(reg)),self.engine)
        for patch in [dict(training=True),dict(holdout=True),dict(updates=1),dict(engineRandomnessLocked=True)]:
            with self.assertRaises(ValueError):
                s.validate(dict(self.e,**patch),self.engine)

    def test_publications(self):
        e = prep.draft('both',self.path,self.e['allow'],[210058],A,B)
        models = prep.resolve(e)
        packets = [s.project(e,self.engine,'abcdefgh',k,models[k])['packet0'] for k in s.LANES]
        self.assertNotEqual(packets[0]['model'],packets[1]['model'])
        self.assertNotEqual(packets[0]['domain'],packets[1]['domain'])
        self.assertNotIn('cursor',s.raw(e).decode())
        with self.assertRaises(ValueError):
            s.project(e,self.engine,'abcdefgh','a',models['b'])
        for left,right in [(A,A),('N','F'),(A[:-1]+'2',B),(A.replace('finished','retired'),B)]:
            with self.assertRaises(ValueError):
                prep.draft('invalid',self.path,self.e['allow'],[210398],left,right)

    def test_frozen_sources(self):
        # Reconstruct the old manifest from sealed bytes, never from a running trainer.
        bundle = prep.series.ARCH/'resident-wave-0204-9f08b52693a45b46.zip'
        self.assertEqual(base.pin(bundle),'bb899d3e71bb2e89b79ee77b614dccefa3173c31f67707ecf014203633e5e434')
        pins = s.load(HERE/'dependencies.json',s.BASE)
        prior = pins.copy()
        with prep.ZipFile(bundle) as z:
            prefix = 'evidence/run/pending/'
            policy = z.read(prefix+'projected/HotPolicy.cs')
            self.assertEqual(s.sha(policy),pins['hotcheck/HotPolicy.cs'])
            for name in ('ItemRoutines.cs','RoutineLease.cs','Retire.cs'):
                prior['resident/'+name] = s.sha(z.read(prefix+'projected/'+name))
            code = z.read(prefix+'source/protocol.py').decode()
            for old,new in [('resident-l-check/1','resident-n/1'),('resident-training','native-residency-development'),
                            ("model='hot/1'",'model=None')]:
                code = base.once(code,old,new)
            prior['resident/protocol.py'] = s.sha(code.encode())
            for lane in s.LANES:
                folder = 'evidence/run/output/'+lane+'/'
                jobs = json.loads(z.read(folder+'jobs.json'))
                # Keep only deployment evidence, without replaying an old decision.
                with z.open(folder+'capture/events.jsonl') as f:
                    for job in jobs:
                        ev = []
                        for line in f:
                            if not any(needle in line for needle in (b'"kind":"command"',b'"kind":"load"',b'"kind":"stage"')):
                                continue
                            x = json.loads(line)
                            if x['game']==job['episode'] and x['kind'] in ('command','load','stage'):
                                ev.append(x)
                                if x['kind']=='stage':break
                        stage = ev[-1]['data']
                        s.roster(ev,stage['ids'],stage['profile'])
                        s.placement(ev,job)
                        s.roles(ev,stage['ids'],{x['data']['cmd']:' '.join(x['data']['answer'])
                                                for x in ev if x['kind']=='command'},'L')
        self.assertEqual(sum(v!=pins[k] for k,v in prior.items()),4)
        self.assertEqual(s.key(prior),'23cb3dc50d0a420c15b9b96b12f0b41e0bfabb3cd06daa82d28b826bb6b772db')

    def test_follow(self):
        ids = [12,20,33]
        commands = {'combat registered':'DDACOMBAT registered'}
        ev = []
        for h in ids[:2]:
            commands.update({str(h):f'id={h} N8 executor=registered barrier=None ',f'duty {h}':'DDADUTY role=hunter',
                f'duty {h} auto follow':'DDADUTY role=hunter',f'breach {h} on':'DDABREACH on'})
            ev.append(dict(kind='command',data=dict(cmd=f'duty {h} auto follow')))
            ev.append(dict(kind='follow_role',tick=0,data=dict(id=h,entries=64,follow=64,route=False,relay=False,station=False)))
        for tick in (0,30):
            for h in ids[:2]:
                if tick and h==12:continue
                ev.append(dict(kind='follow_sample',tick=tick,data=dict(id=h,count=tick//30,action='Follow' if tick else None)))
            ev.append(dict(kind='life_sample',tick=tick,data=dict(refs=[dict(id=12)] if tick else [])))
        s.roles(ev,ids,commands,'F')
        self.assertEqual(s.follow_counts(ev,ids,'F'),[0,1])
        with self.assertRaises(ValueError):s.roles(ev,ids,commands,'N')
        with self.assertRaises(ValueError):s.follow_counts(ev[:-1],ids,'F')
        ev[1]['data']['route']=True
        with self.assertRaises(ValueError):s.roles(ev,ids,commands,'F')

    def test_actual_duty_source(self):
        # Apply only the approved text patches to five temporary source files. No build or launch.
        import zipfile
        from contextlib import contextmanager
        @contextmanager
        def duties():
            old = Path.cwd()
            try:
                directory = prep.SRC/'duties'
                sys.path.insert(0,str(directory))
                os.chdir(directory)
                yield
            finally:
                os.chdir(old)
                sys.path.remove(str(directory))

        with duties():
            from patrol import runtime_build as b
            root = self.root/'static'
            dest = root/b.AI
            dest.mkdir(parents=True)
            for name in ('GuardController','GuardDutyController','GuardSystem','StationDuty','GuardHandoff'):
                shutil.copyfile(b.cap.ROOT/b.AI/(name+'.cs'),dest/(name+'.cs'))
            for name,patches in [('crew-opposition',('controls','mirror','wing')),('station-survey',('survey',))]:
                package = Path('archives/'+name+'-native.zip')
                self.assertEqual(base.pin(package),b.ARCHIVES[name])
                with zipfile.ZipFile(package) as z:
                    for patch in patches:
                        subprocess.run(['/usr/bin/patch','-s','-p1'],cwd=root,input=z.read(patch+'.patch'),check=True)
            b.patches(dest)
            ref = prep.series.ARCH/'n8-adjudication-20261214-V8P4Knmk.zip'
            self.assertEqual(base.pin(ref),'7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825')
            with zipfile.ZipFile(ref) as z:
                files = json.loads(z.read('stage.json'))['source']
            for f in dest.glob('*.cs'):
                self.assertEqual(base.pin(f),files[str(f.relative_to(root))])
            def contains(name,*items):
                text = (dest/(name+'.cs')).read_text()
                for x in items:self.assertIn(x,text)
            contains('GuardSystem','"follow" => Enumerable.Repeat(DutyAction.Follow, 64).ToArray()',
                     '_ => PatrolStyle.Original','g.AssignStation(policy == "station"')
            contains('GuardDutyController','DutyAction[] table','selected = table[key];','decisions++;',
                     'selected == DutyAction.Follow && fresh','GuardAction.Investigate',
                     'Route = hunter && style != PatrolStyle.Original')
            contains('GuardController','movementDuty = Station?.SelectPatrol(observation, next) ?? Duty',
                     'movementDuty.Decide(','Duty?.Route?.Goal != null','else NativeSeek();')

    def test_placement_offsets(self):
        for job in s.validate(self.e,self.engine):
            ev = [dict(kind='load',data=dict(sub=job['start']['sub_path'],seed=job['opening']))]
            home,_,target = job['rooms']
            for cmd in [f'fixture hunter 0 {home} 70',f'fixture hunter 0 {home} 30',f'fixture crewkit 1 {target} -100']:
                ev.append(dict(kind='command',data=dict(cmd=cmd,answer=['DDAFIXTURE queued'])))
            s.placement(ev,job)
            ev[1]['data']['cmd'] += '0'
            with self.assertRaises(ValueError):s.placement(ev,job)

    def test_pair_integrity(self):
        def entry(k,i):
            game = f'fixture-{k}-{i}'
            role = self.e['lanes'][k]['role']
            return dict(episode=game,arm=role,pid=100+ord(k),pair='check-'+str(i),
                        scenario='scene'+str(i),opening=dict(map='m',spawn=[[0,2,3,h,1] for h in (11,11,12)]),
                        trainable=False,updates=0,trainingDraws=0,
                        verdict=dict(complete=True,win=(i==1 and k=='a')))
        def records():
            return {k:[entry(k,i) for i in range(2)] for k in s.LANES}
        self.assertEqual([x['difference'] for x in review_eval.paired(self.e,records())],[0,1])
        for change in [lambda b:b.reverse(),lambda b:b.pop(),
                       lambda b:b[0]['opening']['spawn'][0].__setitem__(1,20),
                       lambda b:b[0].update(pid=197),lambda b:b[0].update(trainingDraws=1),
                       lambda b:b[0]['verdict'].update(complete=False)]:
            data = records()
            change(data['b'])
            with self.assertRaises(ValueError):review_eval.paired(self.e,data)

    def test_offline_locks(self):
        # No genuine request, external approval or scheduler lock, even in a developer run.
        fake = self.root/'mock-ledger'
        fake.mkdir()
        with mock.patch.object(evalguard,'ARCH',fake):
            with evalguard.exclusive(fake/'scheduler'):
                with self.assertRaises(BlockingIOError):
                    with evalguard.exclusive(fake/'scheduler'):self.fail('overlapping dispatch')
                evalguard.idle()
                (fake/'scheduler/in-flight.json').touch()
                with self.assertRaises(ValueError):evalguard.idle()
                (fake/'scheduler/in-flight.json').unlink()
                marker = fake/'synthetic.json'
                evalguard.save(marker,dict(test=True))
                with self.assertRaises(FileExistsError):evalguard.save(marker,dict(test=True))
            with self.assertRaises(ValueError):evalguard.current(fake)
        f = dict(self.e,run='mock',lanes={'a':{'role':'test'},'b':{'role':'test'}})
        expected = dict(schema='native-eval-approval/1',run='mock',request='invalid',evaluation=s.key(f),
                        allow=f['allow'],seeds=f['seeds'],lanes=f['lanes'],engineStarts=2,delay=4,
                        retries=0,games=4,training=False,updates=0,expires=2)
        evalguard.authority(f,'invalid',expected,1)
        for bad in [dict(expires=1),dict(training=True),dict(retries=1),dict(delay=0),dict(lanes={}),
                    dict(allow='other'),dict(request='other'),dict(games=6),dict(seeds=[210058])]:
            with self.assertRaises(ValueError):evalguard.authority(f,'invalid',dict(expected,**bad),1)

    def test_draft_cli(self):
        path = self.root/'plan.json'
        cmd = [sys.executable,'-I','-B','-S',HERE/'prepare_eval.py','draft','--run','check',
               '--registry',self.path,'--sha',self.e['allow'],'--seeds','210058','210398',
               '--a',A,'--b','F','--out',path]
        self.assertIn(s.key(self.e),subprocess.check_output(cmd,text=True))
        self.assertEqual(self.e,s.load(path))

    def test_staging_checks(self):
        # Only synthetic file inventory. Do not prepare a game tree or obtain live credentials.
        import contextlib,io
        import shutil
        w = Path('/private/tmp')/('dda-resident.'+os.urandom(4).hex())
        w.mkdir(mode=0o700)
        self.addCleanup(shutil.rmtree,w)
        d,_,_ = base.boot.prior.seed(w)
        sys.path[:0] = [str(d/'source'),str(base.HERE)]
        import control as c
        import project
        t = w/self.e['run']
        t.mkdir(mode=0o700)
        (t/'pending').mkdir()
        (t/'bin').mkdir()
        (t/'bin/observe.dylib').write_text('non-executable fixture')
        base.write(w/'template.json',dict(test=True))
        base.write(t/'pending/eval.json',self.e)
        shutil.copyfile(HERE/'dependencies.json',t/'pending/dependencies.json')
        trust,table = pr.workers(t,self.e,self.engine,self.models)
        src = pr.native(d,t,trust)
        registered = c.hashes(src)
        self.assertFalse(any(f.startswith('test_') for f in registered))
        base.write(t/'pending/build.json',dict(entry='fixture',host='fixture',observer='fixture',registered=registered))
        with mock.patch.object(c,'check_tree',return_value=s.load(d/'inventory.json')), \
             mock.patch.object(c,'inventory',return_value={}), \
             mock.patch.object(c,'baseline',return_value=s.load(d/'source.json')['base']), \
             contextlib.redirect_stdout(io.StringIO()):
            pr.release(t,d,table,2,time.monotonic())
        src = t/'pending/source'
        request = s.load(t/'pending/request.json')
        self.assertEqual({k[10:]:v for k,v in request['files'].items() if k.startswith('projected/')}, registered)
        self.assertEqual(request['files']['source/evalspec.py'],base.pin(HERE/'evalspec.py'))
        self.assertEqual(request['files']['dependencies.json'],s.BASE)
        cmd = [sys.executable,'-I','-B','-S','-c',
               'import sys;sys.path.insert(0,sys.argv[1]);import run,protocol;'
               'v=run.validate(run.T,sys.argv[2]);'
               'assert len(v["table"])==2;'
               '[protocol.check(run.T/"output"/k,False,prelaunch=True) for k in v["table"]]',
               src,base.pin(t/'pending/request.json')]
        subprocess.run(cmd,check=True)
        lease = t/'pending/projected/RoutineLease.cs'
        original = lease.read_bytes()
        lease.write_bytes(original+b' ')
        self.assertIn(b'release bytes',subprocess.run(cmd,capture_output=True).stderr)
        lease.write_bytes(original)
        with mock.patch.object(evalguard,'ARCH',w):
            (w/'scheduler').mkdir()
            with self.assertRaises(FileNotFoundError):
                evalguard.reserve(t,s.load(t/'pending/request.json'),cmd[-1],'0'*64)
            self.assertFalse((w/'native-eval-claims').exists())
        (t/'spent.json').touch()
        reject = subprocess.run(cmd,capture_output=True)
        self.assertTrue(reject.returncode and b'request or reuse' in reject.stderr)


    def test_offline_projection(self):
        w = self.root/'dda-resident.abcdefgh'
        w.mkdir(mode=0o700)
        d,bridge,_ = base.boot.prior.seed(w)
        self.assertEqual(s.sha(bridge.encode()),s.load(d/'source.json')['adapter'])
        self.assertIn('previousSeq=previous?.Seq',bridge)
        self.assertIn('if (Ended113(actor)) throw',bridge)
        self.assertIn('seats.ContainsKey(c) && !Ended113(c)',bridge)
        self.assertIn('recipient!=null && !Ended113(recipient)',bridge)
        sys.path[:0] = [str(d/'source'),str(base.HERE)]
        import project
        for left,right in [(A,'F'),(A,'N'),('F',A),('N',A),(A,B)]:
            role = right if right in ('F','N') else 'L'
            order = [210058,210398] if left==A else [210398,210058]
            e = prep.draft('test'+left[0].lower()+right[0].lower(),self.path,self.e['allow'],order,left,right)
            t = w/e['run']
            (t/'pending').mkdir(parents=True)
            base.write(t/'pending/eval.json',e)
            shutil.copyfile(HERE/'dependencies.json',t/'pending/dependencies.json')
            trust,table = pr.workers(t,e,self.engine,prep.resolve(e))
            src = pr.native(d,t,trust)
            source = project.project(t,d,table,True)
            pr.readers(source)
            self.assertEqual(base.pin(src/'HotPolicy.cs'),'f62d14ea3b41c259d881e33d613db8b1851ed7c09bb5a18e19f8b940123badc9')
            for f in ('Retire.cs','RoutineLease.cs','ItemRoutines.cs'):
                self.assertEqual((src/f).read_bytes(),(base.HERE/f).read_bytes())
            def checks(f):return f.read_bytes().split(b'def inspect_round(',1)[1]
            self.assertEqual(checks(source/'protocol.py'),checks(base.HERE/'protocol.py'))
            for lane in s.LANES:
                base.write(t/'output'/lane/'engine.json',self.engine)
                dest=t/'output'/lane/'source'
                dest.mkdir()
                shutil.copyfile(d/'source/route-v6.json',dest/'route-v6.json')
            req = dict(root=str(t),cap=2,mode='pair',groups=[['a','b']],evaluation=s.key(e))
            base.write(t/'pending/request.json',req)
            for lane in s.LANES:s.worker(t/'output'/lane)
            # Isolated imports use only the portable readers. No system host inspection.
            subprocess.run([sys.executable,'-I','-B','-S','-c',
                'import sys;sys.path.insert(0,sys.argv[1]);import run,evalspec,control,wavecheck,waves,evalguard;'
                'from pathlib import Path;evalspec.worker(Path(sys.argv[2]))',source,t/'output/a'],check=True)
            import types
            journal = types.ModuleType('projected_journal')
            journal.__file__ = str(source/'journal.py')
            exec(compile(Path(journal.__file__).read_text(),journal.__file__,'exec'),vars(journal))
            run = compile_offline(t,d,src,left==A and right in ('F','N'))
            if right!=B:
                flows = {lane:[run(t/'output'/lane,i,True) for i in range(2)] for lane in s.LANES}
                verified = subprocess.check_output([sys.executable,'-I','-B','-S',HERE/'test_flow.py',t],
                                                   input=s.raw(flows),timeout=15)
                records = json.loads(verified)
                self.assertEqual([p['seed'] for p in review_eval.paired(e,records)],order)
            for lane in s.LANES:
                p = t/'output'/lane
                for i,j in enumerate(s.load(p/'plan.json')['jobs']):
                    if left!=A or (role!='F' and (lane=='a' or i)):continue
                    out = run(p,i)
                    self.assertEqual(out[0]['data']['packet'],j['packet'])
                    if j['arm']=='F':
                        self.assertEqual(out[1],dict(kind='rejected',data=dict(Count=0)))
                        continue
                    self.assertEqual(len(out),13)
                    for k in range(4):
                        proposal,choice,res = [x['data'] for x in out[1+3*k:4+3*k]]
                        sample = proposal['sample']
                        self.assertEqual(choice['index'],res['pick'])
                        wire = res['wire']
                        ctx = json.loads(wire)['context']
                        journal.domain = lambda origin:ctx['legal']
                        rank = dict(legal=ctx['legal'],scores=ctx['legal'],id=journal.IDS[k%2],
                                    room=77,original=k,seq=ctx['seq'],frame=k+1,seat=ctx['seat'],episode=j['episode'],
                                    pick=dict(actual=choice['target'],status='external' if j['arm']=='L' else 'sham'))
                        def verify(rec):
                            return journal.validate_choice(j,s.snapshot(p,j),k,dict(wire=wire,binding=s.sha(wire.encode())),
                                rank,proposal,rec,k+1,ctx['seq'],ctx['call'],ctx['seat'],77)
                        self.assertEqual(verify(choice)['actual'],choice['target'])
                        with self.assertRaises(ValueError):verify(dict(choice,source='different'))
                        if j['arm']=='N':
                            self.assertIsNone(sample)
                            self.assertEqual(choice['index'],k-1)
                            continue
                        rows = [x['values'] for x in json.loads(res['wire'])['packet']['rows']]
                        pkt = s.snapshot(p,j)
                        idx,errors = s.score(pkt,k,rows,proposal['mask'],sample)
                        self.assertEqual(idx,res['pick'])
                        self.assertLessEqual(max(errors),2e-12)
                        for patch in [dict(counter=k+1),dict(draw=s.head.unit('sample',k)),dict(index=99)]:
                            with self.assertRaises(ValueError):
                                s.score(pkt,k,rows,proposal['mask'],dict(sample,**patch))
            a = t/'output'/('a' if left==A else 'b')
            (a/'packet1.json').write_bytes((a/'packet0.json').read_bytes())
            with self.assertRaises(ValueError):s.worker(a)


if __name__=='__main__':
    unittest.main(verbosity=2)
