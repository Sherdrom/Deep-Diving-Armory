"""Only compile and execute BCL replicas. No game entry points."""
import os
from pathlib import Path
from types import FunctionType
from zipfile import ZipFile
from collections import Counter
import json
import runpy
import tempfile
import sys

HERE=Path(__file__).resolve().parent
pr=runpy.run_path(str(HERE/'project.py'))
a=runpy.run_path(str(pr['SRC']/'check.py'))
once,need=a['once'],a['need']


def world(types):
    d=a['world'](types)
    d['WorldTypes']=once(d['WorldTypes'],'internal class Submarine {','internal class Submarine { public static Submarine? MainSub;')
    d['WorldTypes']=once(d['WorldTypes'],'public bool IsBot => true;\n    public bool Removed => false;',
                         'public bool IsBot => true;\n    public bool Removed;')
    s=once(d['World'],'public ushort ID=>750;', '''public ushort ID=750;
        public bool Reenter,Skip;
        public sealed record Kind(string Identifier);
        public readonly Kind Prefab=new("fixture_ladder");''')
    s=once(s,'            Hand.Record("try",','''            if(Reenter) new Item(sub){ID=752,Skip=true}.TryInteract(user,forceSelectKey:true);
            Hand.Record("try",''')
    d['World']=once(s,'            return Accept;', '''            if (HarmonyLib.Harmony.Observed)
                HarmonyLib.Harmony.Observer!.DeclaringType!.GetMethod("Postfix",BindingFlags.NonPublic|BindingFlags.Static)!
                    .Invoke(null,new object[]{this,user,!Skip,Accept});
            return Accept;''')
    return d


def fixture():
    src=once(a['fixture'](),'var sub=new Submarine();','var sub=Submarine.MainSub=new Submarine();')
    src=once(src,'static partial class Hand\n{','static partial class Hand\n{\n    static int count;')
    src=once(src,'=>File.AppendAllText(Path.Combine(Root,file+".jsonl"),line+"\\n");',
             '{ if(file=="joint") count++; File.AppendAllText(Path.Combine(Root,file+".jsonl"),line+"\\n"); }')
    src=once(src,'        RegisterModules(layout);','''        RegisterModules(layout);
        count=0;
        Action<int>? track=null;
        App.SetData(PatrolBridge.AuthorityKey,Tuple.Create((Action<string>)(line=>Line("authority",line)),
            (Func<int>)(()=>count),(Action<Action<int>>)(t=>track=t)));''')
    src=once(src,'            PatrolBridge.Seek(c,ctrl.TraceGoal,()=>{NativeAttempt(layout,c);','''            if(layout=="ladder_scope") new Item(sub){ID=751}.TryInteract(c,forceSelectKey:true);
            PatrolBridge.Seek(c,ctrl.TraceGoal,()=>{
            if(layout=="ladder_scope") {
                var item=c.AIController!.SteeringManager.GetCurrentLadder()!.Item;
                item.Reenter=true; item.TryInteract(c,forceSelectKey:true);
            }
            NativeAttempt(layout,c);''')
    src=once(src,'            if(layout!="zero")','''            if(tick==1 && layout=="ladder_notask")
            {
                PatrolBridge.Seek(a,20,()=>throw new Exception("unbound dispatch"));
                new Item(sub){ID=754}.TryInteract(a,forceSelectKey:true);
            }
            if(layout!="zero" && layout!="ladder_notask")''')
    src=once(src,'            post();','''            if(layout=="ladder_scope" && tick==1) new Item(sub){ID=753}.TryInteract(a,forceSelectKey:true);
            if(layout=="ladder_dead" && tick==2) { a.IsDead=true; PatrolBridge.Observe(a); }
            if(layout=="ladder_gone" && tick==2) { a.IsDead=true; a.Removed=true; PatrolBridge.Observe(a); }
            if(layout=="ladder_cut" && tick==2) PatrolBridge.Yield(a,"interrupted");
            post();''')
    src=once(src,'        Started();','        Started();\n        track!(0);')
    src=once(src,'            post();','            post();\n            track!(tick);')
    return once(src,'            track!(tick);','            track!(tick);\n            if(tick==(layout=="ladder_stop"?1:2) && layout is "ladder_dead" or "ladder_cut" or "ladder_stop" or "ladder_gone") break;')


EXTRA=['ladder_notask','ladder_gone','ladder_scope','ladder_dead','ladder_cut','ladder_stop']


def exercise(out,old):
    need(out.resolve()==out and out.parent==Path('/private/tmp') and not out.stat().st_mode&0o077
         and not list(out.iterdir()),'empty private test root')
    need(a['sha'](old.read_bytes())=='05b89d884e41bb497e8ffb2ab6f91ff0817d9f482383392576d5b9a65034c968','BCL input')
    compile_bcl=FunctionType(a['compile_bcl'].__code__,dict(a,g2=pr['api'],world=world,fixture=fixture))
    _,_,high,low=a['base'].historical()
    with tempfile.TemporaryDirectory(dir=out) as tmp, ZipFile(old) as z:
        tmp=Path(tmp)
        dll=compile_bcl(tmp,True)
        for mode in ('active','shadow'):
            d=a['drive'](tmp,dll,mode,[mode]*4,a['CASES']+EXTRA,high,low)
            for case in a['CASES']+EXTRA:
                source=d/case
                target=(out/'extra' if case in ('ladder_notask','ladder_gone') else out)/mode/case
                target.mkdir(parents=True)
                if case not in EXTRA:
                    prefix='evidence/'+mode+'/'+case+'/'
                    expected={k[len(prefix):] for k in z.namelist() if k.startswith(prefix) and k.endswith('.jsonl')}
                    need({f.name for f in source.glob('*.jsonl') if f.stem!='authority'}==expected,'missing stream')
                for f in source.glob('*.jsonl'):
                    data=f.read_bytes()
                    if f.stem!='authority' and case not in EXTRA:
                        key='evidence/'+mode+'/'+case+'/'+f.name
                        need(data==z.read(key),'observed side effect '+key)
                    (target/f.name).write_bytes(data)
                need((target/'authority.jsonl').exists() or case in ('zero','empty'),'missing '+case)


def check(out):
    stats=Counter()
    pins={}
    for mode in ('active','shadow'):
        for case in a['CASES']+EXTRA:
            path=out/mode/case
            if not path.is_dir():
                path=out/'extra'/mode/case
            for file in sorted(path.glob('*.jsonl')):
                pins[str(file.relative_to(out))]=a['sha'](file.read_bytes())

            def rows(name):
                f=path/(name+'.jsonl')
                return [json.loads(line) for line in f.read_bytes().splitlines()] if f.exists() else []
            raw,graph,tape,joint=map(rows,('runtime','graph','authority','joint'))
            old=[r for r in raw if r['channel']=='callback']
            for i,r in enumerate(tape,1):
                need(r['ordinal']==i and r['game']=='bcl_'+case,'index')
                if r['kind']=='gate':
                    g=joint[r['data']['joint']-1]
                    need(g['ordinal']==r['moduleOrdinal']==r['data']['module']
                         and g['kind'] in ('skip','ladder') and g['data'].get('reason')==r['data']['reason'],'first reason')
            counts=Counter(r['kind'] for r in tape)
            need(all(counts[k]==len(old) for k in ('pre','post','gate','next')) and
                 counts['return']==counts['attempt'],'incomplete callbacks')
            if case=='ladder_notask':
                need(graph[0]['kind']=='unbound_seek' and not graph[0]['data']['sent'] and not old and
                     len(tape)==2 and all(r['seek'] is r['taskId'] is r['proposal'] is None for r in tape),'non-dispatch')
            if case=='ladder_scope':
                calls=[(r['data']['source'],r['data']['item'],r['data']['parent']) for r in tape[:12] if r['kind']=='attempt']
                need(calls==[('outside',751,None),('native',750,None),('nested',752,2),('outside',753,None)]
                     and tape[5]['data']['seen'] and not tape[5]['data']['ran'] and tape[5]['data']['result'] is None,
                     'nested non-execution')
            if case in ('ladder_dead','ladder_gone','ladder_stop','ladder_cut'):
                d=tape[-1]['data']
                need(d['reason']==dict(ladder_dead='dead',ladder_gone='removed',ladder_stop='round_end',
                     ladder_cut='task_end')[case] and d['body'] is None and joint[d['joint']]['kind']=='end','truncation')
            stats.update(dict(cases=1,callbacks=len(old),attempts=counts['attempt'],rows=len(tape)))
    report=dict(schema='authority-fixtures/1',files=len(pins),identity=a['sha'](a['enc'](pins)),
                oldBitwiseCases=80,nativeStarts=0,**stats)
    print(json.dumps(report,sort_keys=True))


if __name__=='__main__':
    os.umask(0o077)
    exercise(*map(Path,sys.argv[1:]))
    check(Path(sys.argv[1]))
