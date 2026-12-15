"""Assemble the G3 code kit. Offline by default. Never issue grants or start a worker."""
import argparse
import json
import os
import re
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
pr=runpy.run_path(str(HERE/'project.py'))
base=runpy.run_path(str(ROOT/'modules_host/issue.py'))
need,once,sha,host=(base[k] for k in ('need','once','sha','host'))
LIVE='632df93f94e076921b6e892b63ded3ee1f2126f395ce3f762b79a323f0b5526b'
IMAGE='fb605473d289e8976d5416a769de697754da9ed616e932424f547bcc94bc6fe6'
MODULE='02466151-5abf-471a-86b1-cd3a44e777f1'
REPORT='a9f4a9b4290240e267c9a2f272de88d99c89f077863f789b203533a6ca2e7b10'
MEASURED='258b2474ed1ec3ffd411ca59f24330c8ef23c6147696ef19dbf0f80b25906f7e'
ROOTS='6f06ac22585161b4244b46532b4c68c3c61c1dd358f5058077f2e82f0d2521bc'
CONTRACT=pr['CONTRACT']
NAME='ig3'+CONTRACT[:12]
READER='validation_g3/g3_reader.py'
FINAL_READER='d1edcc32726bd75371950082d48a9d8ec2de20d2b68adb6a93d74027197a3a30'
BASE={'window.py':'458b6f00023dc7fdd65220e7d7cc964a6bb4bf1646318a31f4312e5f48e26428',
      'fieldmeta.py':'e519d55ca32dafee50345049d96f79d1951dc503167276d156c6b96da44cfac0',
      'Fields.cs':'21b193eab58ecd0b8157e3895b260c948555fdbc64bf95b741d5b3d49e20fcda',
      'intent_spec.py':'6b7e1446c26aa0b059ae9bee3e14f85bbc990ad1b0bf8ccea9883df80fc57574',
      'verify_gate.py':'3b3d775c1a79c35c4a74ff4cb2dbdd3797924c8980f71acd848af91abc24ea20',
      **{Path(k).name:v for k,v in pr['BASE'].items() if k in
         ('modules_host/GateHost.cs','modules_host/host_patch.py')}}


def encode(doc):
    return (json.dumps(doc,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()


def inventory():
    """Program fingerprint only. This is neither a review document nor an approval."""
    files={**host.collect(need),**pr['BASE'],READER:host.pin(ROOT/READER)}
    need(files[READER]==FINAL_READER,'independent reader changed')
    for n in ('project.py','Behavior.cs','issue.py','check.py','Vectors.cs','check_host.py','scale.py','streaming.py','pack.py','checks.py'):
        files['g3_host/'+n]=host.pin(HERE/n)
    for n in ('sync4/cohort.py','prefix_delta/delta.py','prefix_delta/project_delta.py','route_branch_native/collect.py','route_branch_native/branch_spec.py',
              'route_context_trial/trial.py','route_context_trial/openings.py','route_context_trial/diagnostic.py',
              'native_eval/dependencies.json','native_eval/projection.py','spatial_move/point_model.py',
              'spatial_move/model.json','intent_control/image.py','intent_port/build.py'):
        files[n]=host.pin(ROOT/n)
    return dict(files=files,upstream=BASE,dda=LIVE,image=IMAGE,report=REPORT,
                metadata=MEASURED,roots=ROOTS,mvid=MODULE)


def channel(inputs,review):
    reader=inputs['files'][READER]
    program=sha(encode(inputs))
    need(reader==FINAL_READER and inputs['files']['intent_batch/contract.json']==CONTRACT,
         'reviewed code identity')
    if review is None:
        return program,None
    path,pin=review
    path=Path(path)
    need(re.fullmatch('[a-f0-9]{64}',pin) and path.resolve()==path and path.is_file() and
         ROOT not in path.parents and path.stat().st_nlink==1,'external program review required')
    doc=path.read_bytes()
    need(sha(doc)==pin,'unregistered program review')
    expected=dict(schema='patrol-g3-kit-review/1',batch='g3-first-100-001',run=NAME,contract=CONTRACT,
                  program=program,reader=reader,graphModel=host.G1,modulesModel=host.G2)
    need(doc==encode(expected),'wrong program or independent reader')
    return program,pin


def generate(review=None):
    files=base['generate']()
    need({k:sha(v.encode()) for k,v in files.items()}==BASE,'frozen host projection')
    inputs=inventory()
    program,review_pin=channel(inputs,review)
    files['g3-program.json']=encode(inputs).decode()
    readers={**host.READERS,READER:inputs['files'][READER]}
    for path,digest in readers.items():
        need(host.pin(ROOT/path)==digest,'review source '+path)
    sources=inputs['files']
    def patch(a,b):
        files[k]=once(files[k],a,b)

    k='GateHost.cs'
    patch('string mode=(a==(index==0))?"shadow":"active";','string mode="active";')
    k='host_patch.py'
    patch(host.REPORT,REPORT)
    start=files[k].index('READERS={')
    patch(files[k][start:files[k].index('PLAN=',start)],'READERS='+repr(readers)+'\n')
    patch("""    for n in ('GateHost.cs','host_patch.py'):
        need(fixed['modules_host/'+n]==pin(HERE/n),'different kit '+n)""",
          """    fixed.update("""+repr(sources)+""")
    for n,v in fixed.items():
        need(pin(ROOT/n)==v,'changed G3 dependency '+n)
    fixed['g3_host/projected-host']=pin(HERE/'GateHost.cs')
    fixed['g3_host/projected-adapter']=pin(HERE/'host_patch.py')""")
    patch("    add(run/'modules.json','module-build.json',REPORT)", """    add(run/'modules.json','module-build.json',REPORT)
    add(ROOT/'intent_batch/contract.json','g3-contract.json',"""+repr(CONTRACT)+""")
    add(HERE/'g3-program.json','g3-program.json',"""+repr(program)+")")
    k='fieldmeta.py'
    for field in ('MEASURED','ROOTS'):
        patch(base[field],globals()[field])
    k='intent_spec.py'
    patch('READERS = '+repr(host.READERS),'READERS = '+repr(readers))
    for field in ('LIVE','IMAGE','MODULE','ROOTS'):
        patch(base[field],globals()[field])
    patch(host.REPORT,REPORT)
    patch("PREFIX = 'igm'", "PREFIX = 'ig3'\nCONTRACT = "+repr(CONTRACT)+
          "\nPROGRAM = "+repr(program)+"\nKIT_REVIEW = "+repr(review_pin))
    patch("TAG = 'patrol-modules'", "TAG = 'patrol-g3'")
    old={'a':['shadow','active'],'b':['active','shadow']}
    new={k:['active']*25 for k in 'abcd'}
    patch(repr({base['NAME']:dict(seeds=[27255,27262],matrix=old)}),
          repr({NAME:dict(seeds=[27255]*25,matrix=new)}))
    patch(repr(old),repr(new))
    patch("    base = frozen.terms('fit', extension)", """    anchor=frozen.PUBLICATION['state']
    frozen.same(extension,dict(initial=anchor,snapshots={},receipt=None),'G3 parent only')
    base=dict(seed=110,start=0,parent=anchor,initial=anchor,arms={k:dict(input='six',branch=None) for k in 'ab'},
              constant=None,receipt=None)""")
    patch("window='modules'", "window='g3', batch='g3-first-100-001', contract=CONTRACT, behavior='intent-behavior/1', tags=[l+str(i) for l in 'abcd' for i in range(25)], reader=READERS['validation_g3/g3_reader.py'], program=PROGRAM, kitReview=KIT_REVIEW")
    patch('def validate(e, collector):',"""def capture_ok():
    return KIT_REVIEW is not None and KIT_REVIEW==frozen.key(dict(
        schema='patrol-g3-kit-review/1',batch='g3-first-100-001',run=next(iter(MATRIX)),
        contract=CONTRACT,program=PROGRAM,reader=READERS['validation_g3/g3_reader.py'],
        graphModel=GRAPH,modulesModel=MODULES))


def validate(e, collector):""")
    patch('seeds==[27255,27262]', 'raw(seeds)==raw([27255]*25)')
    patch('    return [dict(j,build=LIVE) for j in openings.registered(registry,seeds,engine,template)]',
          """    first=sole_template(registry,engine,template)
    return [dict(first,build=LIVE) for _ in seeds]


def sole_template(registry,engine,template):
    j,=registry['openings']
    frozen.same(registry,dict(schema='ctx-w107/1',set='ctxdev-w107',archive=openings.ORIGIN,
                              openings=[j]),'W107 provenance')
    first=dict(j,episode=template['episode'],build=template['build'],lifeRule=template['lifeRule'])
    need(frozen.key(j)==openings.DECLARATIONS[0] and openings.exact_job(first) and
         engine[first['start']['sub_path']]==first['sub'],'first W107 opening')
    frozen.same(first,template,'first W107 template')
    return first""")
    patch("job['seed'] in (27255,27262)", "job['seed']==27255")
    patch("    return frozen.forward(pkt, i, rows, mask)", "    raise ValueError('G3 forbids parent evaluation')")
    k='window.py'
    patch(base['NAME'],NAME)
    patch("pins['modules_host/GateHost.cs']","pins['g3_host/projected-host']")
    patch("window='modules'","window='g3'")
    patch('MODULES_DEVELOPMENT_ONLY','G3_CAPTURE_ONLY')
    patch('one crossed development window','the first G3 capture draft')
    patch("collect.branch.attach(cp,pub['state'],8)","pub['state']")
    patch('    return up.historical()',"""    read=transform(up.historical,[
        ('enumerate(openings.W,1)','enumerate(openings.W[:1],1)'),
        ("zip(spec.registered(reg,list(openings.W),engine,tpl), ('Wreck','BeaconStation'))",
         "[(gate.sole_template(reg,engine,tpl),'Wreck')]")],gate=gate)
    return read()""")
    patch('    def prepare(self, w, e):',"""    def prepare(self, w, e):
        need(gate.capture_ok(),'G3 offline kit: no worker preparation')""")
    patch('        root=base.boot.root(a.workspace)',"""        need(gate.capture_ok(),'G3 offline kit: no approval or allocation')
        root=base.boot.root(a.workspace)""")
    patch('        host_patch.readers(root,pr.alter,need)', '''        host_patch.readers(root,pr.alter,need)
        # The projected production contract is preserved behind a hard closed preflight.
        pr.alter(root/'diagnostic.py',('def authority(e, request, observation, grant, at):',
            'def authority(e, request, observation, grant, at):\\n    import intent_spec\\n    need(intent_spec.capture_ok(),"G3 offline reader only")'))''')
    patch("    verify_gate.binding(root, manifest, e)",
          "    need(intent_spec.capture_ok(),'offline image cannot attest native collection')\n    verify_gate.binding(root, manifest, e)")

    k='verify_gate.py'
    patch("pins['modules_host/GateHost.cs']","pins['g3_host/projected-host']")
    patch('        import reference, stream, math_reader', """        for name,pin in gate.READERS.items():
            source=HERE/Path(name).name
            need(source.resolve()==source and spec.sha(source.read_bytes())==pin,'reader bytes '+name)
        import reference, stream, math_reader""")
    patch('        import modules_reader\n','        import modules_reader, g3_reader\n')
    patch('(reference,stream,math_reader,modules_reader):','(reference,stream,math_reader,modules_reader,g3_reader):')
    patch('        return modules_reader','        return g3_reader')
    patch('    load_readers()\n',"""    program=spec.load(root/'g3-program.json',gate.PROGRAM)
    need(all(pins[n]==digest for n,digest in program['files'].items()) and
         study['program']==gate.PROGRAM and study['kitReview']==gate.KIT_REVIEW and
         program['dda']==gate.LIVE and program['image']==gate.IMAGE and program['report']==gate.BUILD and
         program['roots']==gate.ROOTS and program['mvid']==gate.MODULE,'program inventory')
    need(pins['intent_batch/contract.json']==gate.CONTRACT==study['contract']==meta['contract'] and
         study['batch']=='g3-first-100-001' and study['reader']==gate.READERS['validation_g3/g3_reader.py'] and
         study['graph']==gate.GRAPH and study['modules']==gate.MODULES and
         spec.sha((root/'g3-contract.json').read_bytes())==gate.CONTRACT and
         meta['sampler']=={n:pins['g3_host/'+n] for n in ('project.py','Behavior.cs')},'G3 build and contract')
    load_readers()
""")
    patch('    result=load_readers().review_game(game=game,mode=mode,actors=actors,',"""    tag=next((l+str(i) for l in 'abcd' for i in range(25) if game.endswith(f'-{l}-{i}-L')),None)
    need(tag and mode=='active','invalid G3 lane')
    result=load_readers().review_game(tag=tag,game=game,mode=mode,actors=actors,""")
    patch("    model=load(raw_model(root,'intent.json',gate.POLICY),gate.POLICY)", """    behavior=result['behavior']
    need(behavior['schema']=='intent-behavior-review/1' and behavior['tag']==tag and
         behavior['contract']==gate.CONTRACT and set(behavior['bySeat'])=={'h0','h1'},'behavior identity')
    for who in ('h0','h1',None):
        stats=behavior['bySeat'][who] if who else behavior
        rows=[r['data']['g3'] for r in tapes['graph'] if r['kind']=='proposal' and (not who or r['seat']==who)]
        counts=Counter(r['reason'] for r in rows)
        same(stats['reasons'],{k:counts[k] for k in ('empty','forced','open','cue','greedy')},'behavior counts')
        same([stats['decisions'],stats['draws']],[len(rows),counts['open']+counts['cue']],'draw coverage')
    model=load(raw_model(root,'intent.json',gate.POLICY),gate.POLICY)""")
    patch("    mode=e['study']['matrix'][p.name][i]", """    need(p.name in ('a','b','c','d') and type(i) is int and i in range(25) and
         game.endswith('-'+p.name+'-'+str(i)+'-L'),'crossed G3 game')
    mode=e['study']['matrix'][p.name][i]""")
    scale=runpy.run_path(str(HERE/'scale.py'))
    scale['assemble'](files,once)
    return files


def build(work,review=None):
    # Original two deterministic compiles, PE reader and field-token rebinding.
    path=ROOT/'modules_host/issue.py'
    text=path.read_text()
    body=text[text.index('def build(work):'):text.index('if __name__==')]
    body=once(body,"subprocess.run([sys.executable,'-I','-B','-S',ROOT/'intent_modules/build.py',work],check=True,timeout=360)",
              'project_build(work)')
    env=dict(base,generate=lambda:generate(review),host=SimpleNamespace(REPORT=REPORT,collect=host.collect,pin=host.pin),
             project_build=pr['build'],LIVE=LIVE,IMAGE=IMAGE,MODULE=MODULE,MEASURED=MEASURED,ROOTS=ROOTS)
    exec(compile(body,str(path),'exec'),env)
    env['build'](work)
    runpy.run_path(str(HERE/'scale.py'))['watchdog'](work,host.pin)
    need({p.name:p.read_text() for p in (work/'kit').iterdir()}==generate(review),'drift during compilation')


if __name__=='__main__':
    os.umask(0o077)
    need(Path.cwd()==ROOT,'run from guard-learning')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work',type=Path,nargs='?')
    parser.add_argument('--inventory',action='store_true')
    parser.add_argument('--capture-review',nargs=2,metavar=('REVIEW_JSON','REVIEW_SHA256'))
    args=parser.parse_args()
    if args.inventory:
        need(args.work is None and args.capture_review is None,'inventory only')
        print(encode(inventory()).decode(),end='')
    else:
        need(args.work is not None,'private build root')
        build(args.work,args.capture_review)
