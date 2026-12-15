"""Build a clean authority kit. Never prepare a worker, sign, or run a native game."""
import json
import os
from pathlib import Path
import re
import runpy
import sys
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
projection=runpy.run_path(str(HERE/'project.py'))
base=runpy.run_path(str(ROOT/'modules_host/issue.py'))
need,once,sha,host=(base[k] for k in ('need','once','sha','host'))
NAME='iatf9af594abd1e'
LIVE='f9af594abd1e76b38ac24387e500bb8f1d631ab9c0d8a8e2272d92ccf931bc12'
IMAGE='c695eb39ed72edabe194ba5111595eaab3f223fac91afd01e1f6cfd804e1effd'
MODULE='e118d4fc-56f7-4f87-ba1e-6bce34899507'
MEASURED='aff21ef7be42edd28d335d4c399ded77d7eab21846a661c769f0f9919255ed64'
ROOTS='a557e3952f101233b6d03c8b31feb248be9162fc73e490b86b18330ddf190935'
REPORT='db7be09abb1f117da1bbff49f1dcc4a44ee7221c3be5c6f5163408a6d181df0c'
READER='validation_authority/authority_reader.py'
PLAN='validation_authority/PLAN.md'
# Explicit external review pins, never inferred from a local file or request.
FINAL_PAIR=('97c53ce0270bd4e3d57e91a4a52997e7d86fc65280f1919bb8d676d7aa6d7989',
            'f7c1a8ff118e4148097e3985bcbd9db9bdac5825d8109ba0837c8d7f602210f4')
BASE={'window.py':'458b6f00023dc7fdd65220e7d7cc964a6bb4bf1646318a31f4312e5f48e26428',
      'fieldmeta.py':'e519d55ca32dafee50345049d96f79d1951dc503167276d156c6b96da44cfac0',
      'Fields.cs':'21b193eab58ecd0b8157e3895b260c948555fdbc64bf95b741d5b3d49e20fcda',
      'intent_spec.py':'6b7e1446c26aa0b059ae9bee3e14f85bbc990ad1b0bf8ccea9883df80fc57574',
      'verify_gate.py':'3b3d775c1a79c35c4a74ff4cb2dbdd3797924c8980f71acd848af91abc24ea20',
      **{Path(k).name:v for k,v in projection['BASE'].items() if k in
         ('modules_host/GateHost.cs','modules_host/host_patch.py')}}


def check_pair(reader):
    need(reader==FINAL_PAIR[0], 'unregistered authority reader')
    for name,digest in zip((READER,PLAN),FINAL_PAIR):
        path=ROOT/name
        need(path.resolve()==path and sha(path.read_bytes())==digest,'frozen authority input '+name)


def generate(reader):
    check_pair(reader)
    files=base['generate']()
    need({k:sha(v.encode()) for k,v in files.items()}==BASE,'frozen host projection')
    sources={**projection['BASE'],**{'authority_host/'+n:host.pin(HERE/n) for n in
             ('Authority.cs','project.py','issue.py','authority_check.py','ABI.md','check.py','offline.py','harmony.py','HarmonyCheck.cs')}}
    readers={**host.READERS,'authority_host/authority_check.py':sources['authority_host/authority_check.py']}
    sources[PLAN]=FINAL_PAIR[1]
    readers[READER]=FINAL_PAIR[0]

    def patch(a,b):
        files[k]=once(files[k],a,b)
    k='GateHost.cs'
    patch('    sealed class Tape', '''    const string AuthorityKey="dda.patrol.intent_authority/1";
    static Action<int> motionTap;

    sealed class Tape''')
    patch('GraphKey,ModuleKey};','GraphKey,ModuleKey,AuthorityKey};')
    patch('Need(Empty() && Field(bridge,"intent")==null && lifeIds==null',
          'Need(motionTap==null && Empty() && Field(bridge,"intent")==null && lifeIds==null')
    patch('        using var joint=new Tape("joint",index);','''        using var joint=new Tape("joint",index);
        using var authority=new Tape("authority",index);''')
    patch('            ObserveRound(index,port,play);','''            app.SetData(AuthorityKey,Tuple.Create((Action<string>)authority.Push,(Func<int>)(()=>joint.Rows),
                (Action<Action<int>>)(tap=>{Need(motionTap==null && tap!=null,"authority binding"); motionTap=tap;})));
            ObserveRound(index,port,play);
            Need(motionTap!=null,"no motion observer");''')
    patch('finally { foreach(var s in slots)', 'finally { motionTap=null; foreach(var s in slots)')
    patch('        Emit("intent_seal",new {index,episode=game,job=Trust.Job[index],detached=true,',
          '''        string jointHash=null;
        object Joint() {
            jointHash=joint.Seal();
            return new {name=joint.Name,mode="ordered",rows=joint.Rows,sha=jointHash,policy=(string)null};
        }
        Emit("intent_seal",new {index,episode=game,job=Trust.Job[index],detached=true,''')
    patch('             joint=Seal(joint,"ordered",null)});','''             joint=Joint()});
        using var seal=new Tape("authseal",index);
        seal.Push(JsonSerializer.Serialize(new {schema="intent-authority-seal/1",game,index,
            job=Trust.Job[index],actors=Actors().Take(2).ToArray(),mode,name=authority.Name,rows=authority.Rows,
            sha=authority.Seal(),joint=jointHash}));
        seal.Seal();''')
    k='host_patch.py'
    patch(host.REPORT,REPORT)

    first=files[k].index('READERS={')
    patch(files[k][first:files[k].index('PLAN=',first)],'READERS='+repr(readers)+'\n')
    patch("""    for n in ('GateHost.cs','host_patch.py'):
        need(fixed['modules_host/'+n]==pin(HERE/n),'different kit '+n)""",
          """    fixed.update("""+repr(sources)+""")
    for n,digest in fixed.items():
        need(pin(ROOT/n)==digest,'authority dependency '+n)
    fixed['authority_host/projected-host']=pin(HERE/'GateHost.cs')
    fixed['authority_host/projected-adapter']=pin(HERE/'host_patch.py')""")
    patch("    resident=src/'Resident.cs'","""    alter(src/'Entry.cs',('        life.Track(tick,PositionLife);',
        '        life.Track(tick,PositionLife);\\n        motionTap(tick);'))
    resident=src/'Resident.cs'""")
    patch("'joint0','joint1',","'joint0','joint1','authority0','authority1','authseal0','authseal1',")
    patch("('graph','modules','joint')","('graph','modules','joint','authority','authseal')")
    k='intent_spec.py'
    patch('READERS = '+repr(host.READERS),'READERS = '+repr(readers))
    for field in ('LIVE','IMAGE','MODULE','ROOTS'):
        patch(base[field],globals()[field])
    patch(host.REPORT,REPORT)
    patch(base['NAME'],NAME)
    patch("PREFIX = 'igm'","PREFIX = 'iat'")
    patch("TAG = 'patrol-modules'","TAG = 'patrol-authority'")
    patch('def validate(e, collector):',f'''FINAL_PAIR = {FINAL_PAIR!r}


def release_ok(e):
    study=e['study']
    return (READERS.get({READER!r})==FINAL_PAIR[0]
            and (study.get('observer'),study.get('authorityPlan'))==FINAL_PAIR
            and study.get('authority')=='intent-authority/1'
            and e.get('schema')==TAG+'-draft/1' and e.get('run') in MATRIX)


def validate(e, collector):''')
    patch("window='modules'","window='authority', authority='intent-authority/1', observer="+repr(reader)+
          ', authorityPlan='+repr(sources['validation_authority/PLAN.md']))
    k='fieldmeta.py'
    for field in ('MEASURED','ROOTS'):
        patch(base[field],globals()[field])
    k='window.py'
    patch(base['NAME'],NAME)
    patch("pins['modules_host/GateHost.cs']","pins['authority_host/projected-host']")
    patch("window='modules'","window='authority'")
    patch('MODULES_DEVELOPMENT_ONLY','AUTHORITY_DEVELOPMENT_ONLY')
    patch('    high = verify_gate.reconstruct(p, j, ev, raw, records, summary)',
          '''    high = verify_gate.reconstruct(p, j, ev, raw, records, summary)
    import authority_check
    high['authority']=authority_check.check(p,j,ev,raw,records,high['seal'])''')
    patch('    def prepare(self, w, e):',"""    def prepare(self, w, e):
        need(gate.release_ok(e),'offline kit only')""")
    patch('        host_patch.readers(root,pr.alter,need)', '''        host_patch.readers(root,pr.alter,need)
        pr.alter(root/'diagnostic.py',('def authority(e, request, observation, grant, at):',
            'def authority(e, request, observation, grant, at):\\n    import intent_spec\\n    need(intent_spec.release_ok(e),"unapproved reader/plan")'))''')
    k='verify_gate.py'
    patch("pins['modules_host/GateHost.cs']","pins['authority_host/projected-host']")
    patch('    load_readers()\n','''    load_readers()
    if 'validation_authority/authority_reader.py' in gate.READERS:
        import authority_check
        authority_check.resolve()
''')
    return files


def build(work,reader):
    check_pair(reader)
    # Same upstream prepare-without-launch recipe and measured 53-field checks.
    path=ROOT/'modules_host/issue.py'
    text=path.read_text()
    body=text[text.index('def build(work):'):text.index("if __name__==")]
    body=once(body,"subprocess.run([sys.executable,'-I','-B','-S',ROOT/'intent_modules/build.py',work],check=True,timeout=360)",
              'project_build(work)')
    env=dict(base,generate=lambda:generate(reader),host=SimpleNamespace(
        REPORT=REPORT,collect=host.collect,pin=host.pin),project_build=projection['build'],
        LIVE=LIVE,IMAGE=IMAGE,MODULE=MODULE,MEASURED=MEASURED,ROOTS=ROOTS)
    exec(compile(body,str(path),'exec'),env)
    env['build'](work)
    s=(ROOT/'modules_host/check.py').read_text()
    s=once(s,'ROOT=Path(__file__).resolve().parent.parent','ROOT=Path.cwd()')
    s=once(s,base['NAME'],NAME).replace('patrol-modules-','patrol-authority-').replace('igm-claim','iat-claim')
    s=once(s,"if __name__=='__main__':",(HERE/'offline.py').read_text()+"\nif __name__=='__main__':")
    s=once(s,"        result=subprocess.check_output([sys.executable,", "                stage_samples(out,mode,case)\n        result=subprocess.check_output([sys.executable,")
    s=once(s,"    rejected(lambda:diagnostic.authority(e,", """    need(v.gate.release_ok(e)==(v.gate.FINAL_PAIR is not None and
         (e['study']['observer'],e['study']['authorityPlan'])==v.gate.FINAL_PAIR),'release boundary')
    for key in ('observer','authorityPlan'):
        bad=dict(e,study=dict(e['study'],**{key:'0'*64}))
        need(not v.gate.release_ok(bad),'changed '+key)
    need(not v.gate.release_ok(dict(e,schema='patrol-modules-draft/1')),'old schema')
    rejected(lambda:diagnostic.authority(e,""")
    s=once(s,"    ev[-2],ev[-3]=ev[-3],ev[-2]\n    rejected(check)",
           "    envelope_test(worker,job,recs,raw,seal,mode)\n    ev[-2],ev[-3]=ev[-3],ev[-2]\n    rejected(check)")
    s=once(s,"schema='modules-host-offline/1'", "schema='authority-host-offline/1',observer="+repr(reader)+
           ",authorityEnvelopes=2,sealRejections=16,positionRejections="+str(int(bool(reader))))
    s=once(s,"        driver.readers(project.project(t,d,table,True),d,table)", """        driver.readers(project.project(t,d,table,True),d,table)
        entry=(src/'Entry.cs').read_text()
        stage=entry[entry.index('static int[] Stage('):entry.index('return ids;',entry.index('static int[] Stage('))]
        at=stage.index('Command("stage actions ')
        need('Step(' not in stage[at:] and stage.index('Command("stage release')>at,'actor arm clock')
        opening=entry[entry.index('int[] ids=Stage('):entry.index('Track(ids);')]
        need('Step(' not in opening and 'BeginLife(job,ids);' in opening and
             entry.count('life.Track(tick,PositionLife);\\n        motionTap(tick);')==1,'track boundary')
        host=(src/'GateHost.cs').read_text()
        keys=['app.SetData(AuthorityKey','ObserveRound(index,port,play);','stop();','finally { motionTap=null;',
              'Emit("intent_seal"','sha=authority.Seal()']
        need([host.index(k) for k in keys]==sorted(host.index(k) for k in keys),'lifecycle order')""")
    (work/'check_host.py').write_text(s)


if __name__=='__main__':
    os.umask(0o077)
    need(Path.cwd()==ROOT and len(sys.argv)==3,'issue.py PRIVATE_WORK AUTHORITY_READER_SHA256')
    build(Path(sys.argv[1]),sys.argv[2])
