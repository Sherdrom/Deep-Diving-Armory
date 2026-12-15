"""Strict source projections into a private copy of the finite resident harness."""
import inspect
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
sys.path[:0] = [str(HERE),str(SRC/'resident'),str(SRC/'policy110')]
import build as base
import evalspec as spec
from build import once,need


def alter(path,*pairs):
    code = path.read_text()
    for a,b in pairs:
        code = once(code,a,b)
    if path.suffix=='.py':
        compile(code,str(path),'exec')
    path.write_text(code)


def workers(t,e,engine,models):
    from contract import WEIGHTS
    cap = len(e['seeds'])
    table = {}
    trust = ['''static class Trust {
    internal const string Baseline="%s";
    internal const int Cap=%d;
    internal static readonly string Permit,Plan,Jobs,Role,Source;
    internal static readonly string[] Job,Deployed,Packets;
    static Trust(){ switch(System.Environment.GetEnvironmentVariable("GAME")) {'''%(WEIGHTS,cap)]
    for lane in spec.LANES:
        p = t/'output'/lane
        p.mkdir(parents=True)
        files = spec.project(e,engine,t.parent.name.split('.')[-1],lane,models[lane])
        for name,data in files.items():
            base.write(p/(name+'.json'),data)
        jobs = files['plan']['jobs']
        bindings = {k:spec.key(files[k]) for k in ('plan','permit','jobs')}
        table[lane] = dict(**bindings,keys=[j['episode'] for j in jobs])
        trust.append('case '+json.dumps(jobs[0]['episode'])+':')
        for field,value in dict(Plan=bindings['plan'],Permit=bindings['permit'],Jobs=bindings['jobs'],
                                Role=jobs[0]['arm'],Source=jobs[0]['source'],
                                Job=list(map(spec.key,jobs)),Deployed=list(map(spec.key,files['jobs'])),
                                Packets=[j['packet'] for j in jobs]).items():
            expr = json.dumps(value)
            if isinstance(value,list):
                expr = 'new string[]{'+expr[1:-1]+'}'
            trust.append(field+'='+expr+';')
        trust.append('break;')
    trust.append('default:throw new System.InvalidOperationException("unregistered job");}}}')
    return '\n'.join(trust)+'\n',table


def native(d,t,trust):
    src = base.managed(d,t,trust)
    shutil.copyfile(HERE/'Follow.cs',src/'Follow.cs')
    scorer = (SRC/'policy110/Residual.cs').read_text().split('// Use one adapter')[0]
    need('sealed class Residual' in scorer and 'DecisionPort' not in scorer,'policy core')
    (src/'Scorer.cs').write_text(scorer)
    # Retain the production wire extraction and sampling code. No training cursor or slot arithmetic.
    from zipfile import ZipFile
    with ZipFile(base.boot.prior.LIB/'resident-wave-0204-9f08b52693a45b46.zip') as z:
        policy = z.read('evidence/run/pending/projected/HotPolicy.cs')
    need(spec.sha(policy)==spec.load(HERE/'dependencies.json',spec.BASE)['hotcheck/HotPolicy.cs'],'frozen L source')
    (src/'HotPolicy.cs').write_bytes(policy)
    alter(src/'HotPolicy.cs',
          ('readonly long start;\n    readonly int slot;', 'readonly string domain;'),
          ('''        start=p.GetProperty("start").GetInt64();
        slot=p.GetProperty("slot").GetInt32();
        Resident.Check(p.GetProperty("game").GetString()==game && slot>=0 && slot<2 &&
            p.GetProperty("index").GetInt32()==index && start>=0,''',
           '''        domain="native-eval/1/"+game;
        Resident.Check(Trust.Role=="L" && Packet==Trust.Packets[index] &&
            p.GetProperty("schema").GetString()=="eval-weights/1" && p.GetProperty("game").GetString()==game &&
            p.GetProperty("index").GetInt32()==index && domain==p.GetProperty("domain").GetString(),'''),
          ('checked(start+ordinal*2L+slot)','ordinal'),('Residual.Draw("sample",counter)','Residual.Draw(domain,counter)'))
    alter(src/'Resident.cs',
          ('// Observation only. The real ranker must agree with its own ordered native return.',
           '// Only L replaces the verified native proposal. F must never reach this route port.'),
          ('readonly string game;','readonly string game;\n    readonly HotPolicy policy;'),
          ('App.SetData("eval120.learned",false);','''if(Trust.Role=="L") policy=new HotPolicy(game,index);
        App.SetData("eval120.learned",policy!=null);'''),
          ('App.GetData("eval120.learned") is false','App.GetData("eval120.learned") is bool learned && learned==(Trust.Role=="L")'),
          ('source="native-route-v6",authorized=false','source=Trust.Source,packet=Trust.Packets[index],authorized=false'),
          ('        publish("proposal",','''        Check(Trust.Role!="F","unexpected follow ranking");
        int pick=n;
        if(policy!=null) pick=policy.Choose(doc.RootElement,Count,ticket,publish);
        else publish("proposal",'''),
          ('source="native-route-v6",n=++Count,nIndex=n,original,index=n,target=original',
           'source=Trust.Source,n=++Count,nIndex=n,original,index=pick,target=pick<0?0:legal[pick]'),
          ('return n;','return pick;'),('episode,requests,cursor=0','episode,requests,cursor=Trust.Role=="L"?requests:0'))
    alter(src/'Entry.cs',
          # The registration orders the two hunters by ID, then the entrant.
          # An entrant allocated a lower ID must not become the h0 profile.
          ('.OrderBy(d=>int.Parse(d["id"])).ToArray();',
           '.OrderBy(d=>Array.IndexOf(ids,int.Parse(d["id"]))).ToArray();'),
          ('auto adaptive","role=hunter"', 'auto "+(Trust.Role=="F"?"follow":"adaptive"),"role=hunter"'),
          ('Command($"duty {id} hunter station"', 'if(Trust.Role!="F") Command($"duty {id} hunter station"'),
          ('            Need(new[]{$"id={id} N8 ",', '''            if(Trust.Role=="F") {
                Need(new[]{$"id={id} N8 "," role=hunter "," executor=registered "," barrier=None "}.All(status.Contains)
                    && !status.Contains(" station=") && !status.Contains(" route="),"follow status");
                CheckFollow(id,true);
            } else Need(new[]{$"id={id} N8 ",'''),
          ('        return life.Poll(tick,raw,','''        if(Trust.Role=="F") foreach(int i in life.Active) if(i<2) CheckFollow(ids[i],false);
        return life.Poll(tick,raw,'''))
    return src


def readers(s):
    for name in ('evalspec.py','evalguard.py'):
        shutil.copyfile(HERE/name,s/name)
    # Portable readback has forward math and the original lock primitives only.
    for name,path,end in [('head','policy110','def log_gradient('),('controller','scheduler','def control(')]:
        need(not (s/(name+'.py')).exists(),'reader collision')
        before,sep,_ = (SRC/path/(name+'.py')).read_text().partition(end)
        need(sep,'source separation')
        (s/(name+'.py')).write_text(before.rstrip()+'\n')
    run = s/'run.py'
    old = run.read_text()
    alter(run,("'local-engineering/1'","'native-eval-release/1'"),
          ("v['model'] is None", "v['model']=='frozen-eval/1' and v['evaluation']==v['files']['eval.json'] and v['groups']==[['a','b']]"),
          ('-{n}-{i}-N"', '''-{n}-{i}-{json.loads((d/'eval.json').read_bytes())['lanes'][n]['role']}"'''),
          ("        def verify(self,status,sample,complete):", '        def verify(self,status,sample,complete):\n            import evalguard\n            evalguard.current(self.t)'),
          ("            c.need(not (self.t/'revoked').exists(),'revoked')", """            import evalguard
            evalguard.current(self.t)
            c.need(not (self.t/'revoked').exists(),'revoked')"""),
          (old[old.index('def main(digest):'):],'''def main(digest,approval):
    os.umask(0o077)
    v=validate(T,digest)
    sys.path.insert(0,str(HERE))
    import evalguard
    evalguard.launch(T,v,digest,approval,guarded)


if __name__=='__main__':
    if len(sys.argv)!=3:raise ValueError('request and external approval digests')
    main(*sys.argv[1:])
'''))
    alter(s/'waves.py',('                if idx:wave.peer(self)', '''                if idx:wave.peer(self)
                import evalguard
                evalguard.current(self.t)'''))
    alter(s/'control.py',("            self.check('private.ready')",'''            for i,j in enumerate(read(p/'plan.json')['jobs']):
                if j['arm']=='L':
                    f='packet%d.json'%i
                    shutil.copyfile(p/f,w/f)
                    need(pin(w/f)==j['packet'],'evaluation weight transfer')
            self.check('private.ready')'''))
    alter(s/'wavecheck.py',("v['model'] is None", "v['model']=='frozen-eval/1' and v['schema']=='native-eval-release/1'"),
          ("x['draws']==0", "x['draws']==(x['new'] if read(p/'plan.json')['jobs'][0]['arm']=='L' else 0)"))
    proto = s/'protocol.py'
    a = proto.read_text()
    alter(proto,(a[a.index("    need(o['schema']"):a.index("    for k in ('plan'")],'''    import evalspec
    expected=evalspec.worker(p)
    need([j['episode'] for j in jobs]==keys==z['keys'] and expected['permit']==r,'worker assignment')
'''),("'N only'","'route-v6 resource'"))
    bounds = s/'boundary.py'
    a = bounds.read_text()
    alter(bounds,('import json','import json,evalspec'),
          (a[a.index("    need(o['scenario']"):a.index('    return keys')],'''    need(o['schema']=='eval-worker/1' and o['scope']==evalspec.SCOPE and not o['authorized']
         and o['training']==[] and o['updates']==0 and not o['engineRandomnessLocked'],'evaluation')
    for i,j in enumerate(entries):
        need(j['ordinal']==i and j['source']==evalspec.SOURCE[j['arm']] and not j['trainable']
             and not j['authorized'] and j['model']==o['model'],'role')
'''),
          ("r['stats']['draws']==0","r['stats']['draws']==(len(r['requests']) if r['arm']=='L' else 0)"),
          ("q['sample'] is None","(q['sample'] is not None)==(r['arm']=='L')"),
          ('out.append(dict(job=keys[i]', 'out.append(dict(evaluation=evalspec.detail(r),job=keys[i]'))
    alter(s/'audit122.py',("source='native-route-v6',authorized=False","source=j['source'],packet=j['packet'],authorized=False"),
          ("requests=n,cursor=0","requests=n,cursor=rec['stats']['draws']"))
    path = s/'decode.py'
    a = path.read_text()
    alter(path,('import struct,math,journal,life,judge107','import struct,math,journal,life,judge107,evalspec'),
          ('def engine(p,ev,job,exe,initial):','def engine(p,ev,job,exe,initial,arm):'),
          ("dict(job,episode=ref['job']['episode'],build=ref['job']['build'])==dict(ref['job'],lifeRule=RULE)",
           """job['lifeRule']==RULE and all(job[k]==ref['job'][k] for k in ('tier','profile','mode')) and
         (job['seed']!=ref['job']['seed'] or
          dict(job,episode=ref['job']['episode'],build=ref['job']['build'])==dict(ref['job'],lifeRule=RULE))"""),
          (a[a.index('    for h in ids[:2]:'):a.index("    name=job['episode']")],"""    evalspec.roster(ev,ids,s['profile'])
    evalspec.roles(ev,ids,commands,arm)
    evalspec.placement(ev,job)
"""),
          ("delta=max(abs(a[i]-b[i]) for a,b in zip(initial,ref['initial']) for i in [1,2])",
           "delta=max(abs(a[i]-b[i]) for a,b in zip(initial,ref['initial']) for i in [1,2]) if job['seed']==ref['job']['seed'] else None"),
          ("    need(delta<=2 and","    need((delta is None or delta<=2) and"),
          ("need(j['arm']=='N'", "need(j['arm'] in evalspec.SOURCE"),
          ('engine(p,pre+ev,job,exe,first)',"engine(p,pre+ev,job,exe,first,j['arm'])"),
          ('    model=None', '    model=evalspec.snapshot(p,j)'),
          ("schema='resident-diagnostic/122'", "schema='native-eval-record/1',follow=evalspec.follow_counts(ev,ids,j['arm'])"))
    alter(s/'journal.py',
          ("prev==(closed.get(prior) if seat not in active else None)",
           "encode(prev)==encode(closed.get(prior) if seat not in active else None)"),
          ("        raise ValueError('N only')","""        import evalspec
        need(j['arm']=='L' and rank['pick']['status']=='external','native routing')
        idx,err=evalspec.score(model,i,values,mask,proposal['sample'])"""))
    for f in s.glob('*.py'):
        compile(f.read_bytes(),str(f),'exec')


def release(t,d,table,cap,begin):
    import project
    code = once(inspect.getsource(project.release),"schema='local-engineering/1'","schema='native-eval-release/1'")
    code = once(code,'model=None,files=files',"model='frozen-eval/1',evaluation=files['eval.json'],files=files")
    code = once(code,'    from protocol import profile','    patch(s)\n    from protocol import profile')
    ns = dict(vars(project),patch=readers)
    exec(compile(code,'eval-release','exec'),ns)
    ns['release'](t,d,'duo' if cap==1 else 'pair',[['a','b']],cap,table,begin)
