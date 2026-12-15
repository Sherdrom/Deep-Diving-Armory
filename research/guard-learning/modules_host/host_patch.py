"""Compile-time adapters only. Never imported by the private launcher or verifier."""
import base64
import hashlib
from pathlib import Path
import runpy
import shutil
import sys

HERE=Path(__file__).resolve().parent
ROOT=Path.cwd()
G1='2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688'
G2='4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd'
REPORT='9ee7b60197b57f7df055486ad2016d362548a968b9a472190f743a6540df31e7'
BINDING='67186362ea3af54816ba08db51031a8d756724e1f4c9a1189e621f3f71d76e90'
RESIDENT='07fdbe27a86b8dabe63a0f692eb34c5d77f06fcda8251c4ddaea035e2b73e659'
READERS={
 'validation_modules/modules_reader.py':'f74d97b4d5157be3824fa1627e2d81913b5528abedd68a2d9a94f3612a72c279',
 'validation_modules/math_reader.py':'f3341d9dde627982faedaf3fed37e685fa0eee2b881b6eb911129c8de1eb0524',
 'validation_graph/stream.py':'68fac1eafb8e9518176643b4d8fa071ca6d14331d5922f8723c12f62411e1515',
 'validation_graph/reference.py':'2133f5de1071246c7d3082be898d9be5442854c8db8737313f939501a86afbb5'}
PLAN='a677ac9569dfe60c66c68368fe2a5d4e4df93fc1ce6c5352a57d7d4a3841e357'


def pin(f):
    if f.resolve()!=f or not f.is_file():
        raise ValueError('unexpected source '+f.name)
    return hashlib.sha256(f.read_bytes()).hexdigest()


def graph_api():
    saved=sys.path[:]
    try:
        return runpy.run_path(str(ROOT/'intent_modules/project.py'))
    finally:
        sys.path[:]=saved


def collect(need):
    api=graph_api()
    api['model_bytes']()
    fixed=dict(READERS)
    fixed.update({'intent_graph/'+k:v for k,v in api['PINS'].items()})
    fixed.update({'validation_graph/PLAN.md':PLAN,'intent_graph/model.json':G1,'intent_modules/model.json':G2,
                  'intent_modules/architecture.json':api['ABI'],'intent_modules/DESIGN.md':api['DESIGN'],
                  'intent_graph/architecture.json':api['graph'].ABI,
                  'intent_graph/DESIGN.md':'2f644dd4d252f4cc386be78b1aaac775237dd40588804347f3262ab152c76e0c'})
    for f,value in fixed.items():
        need(pin(ROOT/f)==value,'source '+f)
    for n in ('ModuleModel.cs','ModuleTasks.cs','ModuleInteraction.cs','project.py','build.py'):
        fixed['intent_modules/'+n]=pin(ROOT/'intent_modules'/n)
    for n in ('issue.py','GateHost.cs','host_patch.py','readback.py','check.py'):
        fixed['modules_host/'+n]=pin(ROOT/'modules_host'/n)
    for n in ('GateHost.cs','host_patch.py'):
        need(fixed['modules_host/'+n]==pin(HERE/n),'different kit '+n)
    return fixed


def managed(src,out,run,alter,need):
    # GraphBinding is included by the frozen G1 projection exactly once.
    resident=src/'Resident.cs'
    resident.write_text(graph_api()['project_resident'](resident.read_text()))
    need(pin(resident)==RESIDENT,'graph binding')
    alter(resident,('sw.Elapsed.TotalSeconds<25,','sw.Elapsed.TotalSeconds<181,'))
    need(pin(resident)==BINDING,'parent audit wait')
    def add(path,target,expected):
        need(pin(path)==expected and not (out/target).exists(),'model '+target)
        shutil.copyfile(path,out/target)
        need(pin(out/target)==expected,'copied '+target)
        return base64.b64encode((out/target).read_bytes()).decode()
    g1=add(ROOT/'intent_graph/model.json','graph.json',G1)
    g2=add(ROOT/'intent_modules/model.json','modules.json',G2)
    add(run/'modules.json','module-build.json',REPORT)
    alter(src/'Trust.cs',('static class Trust {','static class Trust {\n'
          f'    internal static readonly string GraphMode="active"; internal const string GraphDigest="{G1}", ModuleDigest="{G2}";\n'
          f'    internal const string GraphWeights="{g1}", ModuleWeights="{g2}";'))
    # Include the original actionend / unsubscribe / detach exactly once, inside the tape lifetime.
    alter(src/'Cleanup.cs',('        ObserveRound(index,port,sink=>Play(job,sink));',
        '''        Submarine[] subs=null;
        Type hunter=null;
        IntentGame(index,port,sink=>Play(job,sink),()=>{'''),
        ('        var subs=Submarine.Loaded.ToArray();','        subs=Submarine.Loaded.ToArray();'),
        ('        var hunter=bridge.Assembly.GetType','        hunter=bridge.Assembly.GetType'),
        ('        port.Detach(bridge,Emit);','        port.Detach(bridge,Emit);\n        });'))


def readers(root,alter,need):
    for name,digest in READERS.items():
        f=root/Path(name).name
        need(not f.exists(),'reader collision')
        shutil.copyfile(ROOT/name,f)
        need(pin(f)==digest,'reader '+name)
    alter(root/'control.py',("'spatial0','spatial1',",
          "'spatial0','spatial1','graph0','graph1','modules0','modules1','joint0','joint1',"))
    alter(root/'journal.py',
        ("set(proposal)=={'ticket','mask','sample'}",
         "set(proposal)=={'ticket','mask','source','sample'} and proposal['source']=='graph' and proposal['sample'] is None"),
        ("idx,err=evalspec.score(model,i,values,mask,proposal['sample'])",
         """need(j['source']=='graph' and model['step']==219 and not j['trainable'],'wrong selector')
        idx,err=choice['index'],None
        need(type(idx) is int and (0<=idx<len(legal) if legal else idx==-1),'graph index')"""),
        ("counter=i if j['arm']=='L' else None","counter=None"),
        ("draws=len(records) if j['arm']=='L' else 0","draws=0"))
    alter(root/'decode.py',
          ("errors=[max((r['error'][i] for r in records),default=0) for i in (0,1)]",
           "need(all(r['error'] is None for r in records),'unexpected old scorer')"),
          ("model=errors[0],probability=errors[1]","model=None,probability=None"))
    alter(root/'boundary.py',
         ("r['stats']['draws']==(len(r['requests']) if r['arm']=='L' else 0)",
          "r['arm']=='L' and r['stats']['draws']==0 and r['stats']['new']==len(r['requests'])"),
         ("(q['sample'] is not None)==(r['arm']=='L')",
          "q['sample'] is q['counter'] is None and q['source']=='graph'"))
    alter(root/'wavecheck.py',("x['draws']==(x['new'] if read(p/'plan.json')['jobs'][0]['arm']=='L' else 0)",
          "x['draws']==0 and read(p/'plan.json')['jobs'][0]['source']=='graph'"))
    alter(root/'reach_join.py',("'frozen-six/1'","'graph'"),
         ("same(choice['index'],proposal['sample']['index'],'sample index')",
          "same([proposal['source'],proposal['sample']],['graph',None],'graph response')"))
    alter(root/'reconcile.py',
         ("n == len(records) == summary['draws'] == summary['new']",
          "summary['draws']==0 and n == len(records) == summary['new']"),
         ("same(r['counter'], k, 'draw counter')",
          "same([r['counter'],r['sample'],r['source']],[None,None,'graph'],'no parent consumption')"),
         ("pick, _ = spec.score(packet, k, r['values'], r['mask'], r['sample'])",
          "pick = ev[r['choice']-1]['data']['index']"),
         ("'point sidecar count')","""'point sidecar count')
    for key in ('graph','modules','joint'):
        need({x.name for x in Path(folder).glob(key+'*')} ==
             {key+str(i)+'.jsonl' for i in range(count)},key+' sidecar count')"""))
    # No late package-level verdict can excuse an invalid first prefix.
    alter(root/'protocol.py',("    record.update(plugin=op,timers=fin)", """    need(names.index('drained')<names.index('intent_seal')<names.index('native_end'),'controller drain')
    record.update(plugin=op,timers=fin)"""))
    alter(root/'control.py',('self.sent-start<24','self.sent-start<180'),('min(start+24,','min(start+180,'),
          ('        records=self.verify(status,sample,False)','        self.audit_start=start\n        records=self.verify(status,sample,False)'))
    alter(root/'boundary.py',('gate=24,','gate=180,'))
    alter(root/'rules.py',("'gate': 24,","'gate': 180,"),("'total': 900,","'total': 600,"))
    alter(root/'evidence.py',("row['sent']-row['begin']<24","0<=row['sent']-row['begin']<180"))
    alter(root/'audit122.py',("ack['data']['seconds']<25","ack['data']['seconds']<181"))
    # Keep the serialized original verifier. Only the supervisor may sample its child.
    # Queueing for the peer is charged to the same deadline as this review.
    alter(root/'waves.py',('stop=start+900','stop=start+600'),('''        def verify(self,*args):
            with wave.review:
                wave.active()
                return super().verify(*args)''', '''        def verify(self,status,sample,complete):
            verify=super().verify
            end=min(status['hard'],(now() if complete else self.audit_start)+180)
            done,ask,answer,abort=[threading.Event() for _ in range(4)]
            result,final,errors=[],[],[]
            def fresh():
                ask.set()
                need(answer.wait(max(0,end-now())) and not abort.is_set() and final,'audit interrupted')
                return final[0]
            def read():
                try:
                    with wave.review:
                        wave.active()
                        need(not abort.is_set() and now()<end,'review queue')
                        result.append(verify(status,fresh,complete))
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    done.set()
                    ask.set()
            thread=threading.Thread(target=read,daemon=True)
            thread.start()
            try:
                while not ask.wait(.16):
                    wave.active()
                    need(now()<end,'review cutoff')
                    self.check('host.before_sample')
                    sample()
                if not done.is_set():
                    wave.active()
                    need(now()<end,'stale audit')
                    final.append(sample())
                    answer.set()
                need(done.wait(max(0,end-now())) and now()<end,'late audit')
                if errors:raise errors[0]
                wave.active()
                need(len(result)==len(final)==1,'unchecked gate')
                return result[0]
            finally:
                abort.set()
                answer.set()'''))


def times(source,once):
    source=once(source,'summary=s.key(result))',"summary=s.key(result),window=s.load(t/'window.json'))")
    return once(source,"        arms[lane] = dict(rounds=items,raw=inventory(p/'capture'))","""        times=[]
        for i,stage in enumerate(s.load(p/'result.json')['stages']):
            release=s.load(p/f'release{i}.json')
            duration=release['sent']-release['begin']
            need(0<=duration<180 and stage['key']==jobs[i]['episode'],'parent audit duration')
            times.append(dict(stage,parentAudit=duration))
        arms[lane] = dict(rounds=items,raw=inventory(p/'capture'),timings=times)""")
