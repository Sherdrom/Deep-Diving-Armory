"""Materialize the read-only development kit. No grants, workers, deployment or game invocation."""
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(HERE),str(ROOT/'spatial_move')]
import host_patch as host
import spatial_release as spatial
from spatial_release import resume
once=resume.adapter()['once']
need=resume.frozen.need
sha=resume.sha
LIVE='ea8815d6b6673ba737915736e39da1bff4a81a33ea3d70a031f3af02f8df6beb'
IMAGE='5dadd4a4c59b8499d9d7baa035a9ba5a5014838a355f217883b9d2241cbbe3c9'
MODULE='b5ce203a-9b67-4087-b3b6-f7f9364d2780'
MEASURED='a74ae12cb4cb3d1a49d048a0c40b36d214cdcda5281150eccb44634c6c6ed518'
ROOTS='d5e644475acdbb2a148001d9b9d1e7df63292751b5ae37f033a4e21abe152670'
NAME='igm4acbf74c773d'
HISTORY='673af5f450a82e7c843a32732897ec3ca5c7d7739aea82fbd5b38c42b74ece56'
BASE={
    'window.py':'e9118aeb4bb1e88cb3728b51bfc140c17e7aed6512e6216241de94869d75c4e2',
    'fieldmeta.py':'16fb6dd15cda6c7cb8757e0d2afef60aad8eff868d0580ee07386014eac76457',
    'Fields.cs':'21b193eab58ecd0b8157e3895b260c948555fdbc64bf95b741d5b3d49e20fcda',
    'intent_spec.py':'d7177c2a176dcd4d08f402c1048197addb191a77bacf19882de14ec30edbe075',
    'verify_gate.py':'08de6c939552586320a615f1356d1dd626b3f51aef9e6aae40f6151e40231013'}


def inverse(old):
    # Retain the old model's causal feature and recurrent checks. Only graph may arbitrate.
    def part(a,b):
        return old[old.index(a):old.index(b)]
    s=(HERE/'readback.py').read_text()+'\n\n'+part('def near(', 'def eligibility(')
    s+=part('def check_turn(', '    ok = eligibility(')
    s+='    graph_branch(row,previous,renewed)\n    return step.hidden,err_h,err_y\n\n\n'
    s+=part('def replay(', '    # The new request can close')
    s=s.replace('model, seen, domain, renewed','model, renewed')
    s=once(s,'records, ev, domain):','records, ev):')
    s=once(s,'active, prior, closed, seen = {}, {}, {}, set()','active, prior = {}, {}')
    s=once(s,'    pending = []\n','')
    s=once(s,"            closed[who,d['seq']] = (ln,d)\n",'')
    s=once(s,"            if row['eligible']:\n                pending.append((row, pos, start, record, ids[who]))\n",'')
    s+='    return dict(game=game,mode=mode,calls=pos,ranks=count,reasons=dict(branches),errors=maximum)\n\n\n'
    s+=old[old.index('"""Standalone inverse reader.'):]
    s=once(s,'raw, events, model, pin):','raw, events, model, pin, index):')
    s=once(s,"                entry['fallback']=d['why']", '''                item=index.pop(key)
                same([item['data'][k] for k in ('reason','binding','index')],[d['why'],d['binding'],-1],'fallback')
                entry['fallback']=d['why']''')
    s=once(s,'''            _check(d['applied'] is (mode=='active' and xy is not None),"mode")''',
            '''            selected,xy=actual_point(d,goal,r,index)''')
    s=once(s,"entry.update(point=d['selected'],xy=xy","entry.update(point=selected,legacy=d['selected'],xy=xy")
    s=once(s,"            if d['applied']:", "            if selected is not None:")
    return s


def generate():
    upstream=spatial.generate()
    need(all(sha(upstream[k].encode())==v for k,v in BASE.items()),'spatial generator changed')
    files={k:upstream[k] for k in BASE}
    def patch(name,a,b):
        files[name]=once(files[name],a,b)
    for name in ('intent_spec.py','fieldmeta.py'):
        for field in ('LIVE','IMAGE','MODULE','MEASURED','ROOTS'):
            old=getattr(spatial,field)
            if old in files[name]:
                patch(name,old,globals()[field])
    files['GateHost.cs']=(HERE/'GateHost.cs').read_text()
    files['host_patch.py']=(HERE/'host_patch.py').read_text()
    files['verify_gate.py']=inverse(upstream['verify_gate.py'])
    n='intent_spec.py'
    bindings=dict(GRAPH=host.G1,MODULES=host.G2,BINDING=host.BINDING,BUILD=host.REPORT,
                  GAME_PLAN=host.PLAN,READERS=host.READERS)
    matrix={'a':['shadow','active'],'b':['active','shadow']}
    patch(n,"TAG = 'patrol-point'","TAG = 'patrol-modules'\n"+
          '\n'.join(k+' = '+repr(v) for k,v in bindings.items()))
    patch(n,"PREFIX = 'ipt'","PREFIX = 'igm'")
    patch(n,repr(spatial.RUNS),repr({NAME:dict(seeds=[27255,27262],matrix=matrix)}))
    patch(n,"need(active in ('a','b'), 'active lane')","need(active=='graph', 'graph required')")
    patch(n,"window='intent'","window='modules'")
    patch(n,"age=60, perRank=1, integration=INTEGRATION, roots=ROOTS, stability=STABILITY, guarded=active, other='shadow',",
          """integration=INTEGRATION, roots=ROOTS,
                stability=STABILITY, plan=GAME_PLAN, graph=GRAPH, modules=MODULES, parentDraws=0,
                matrix="""+repr(matrix)+""", heads=['space','cooperation','state','interaction'],
                spaceMode='active', auditSeconds=180, windowSeconds=600, frameCap=5400,""")
    patch(n,"e['study']['guarded']==row['guarded']", "e['study']['matrix']==row['matrix']")
    # Deliberately expose only the two seen layouts.
    start=files[n].index('    # Always reconstruct')
    end=files[n].index('def image(engine):')
    files[n]=files[n][:start]+'''    need(seeds==[27255,27262] and engine[DDA]==LIVE and template['build']==BASELINE,'layouts')
    return [dict(j,build=LIVE) for j in openings.registered(registry,seeds,engine,template)]


def exact_job(job):
    return job['seed'] in (27255,27262) and job['build']==LIVE and openings.exact_job(dict(job,build=BASELINE))


'''+files[n][end:]
    n='window.py'
    def change(a,b): patch(n,a,b)
    change('import fieldmeta','import fieldmeta\nimport host_patch')
    change("    need(pins['spatial_move/GateHost.cs']==pins['intent_control/GateHost.cs'], 'host drift')",
           """    pins.update(host_patch.collect(need))
    need(pins['modules_host/GateHost.cs']==pins['intent_control/GateHost.cs'],'host drift')""")
    change("('pe-measured.json',fieldmeta.MEASURED),","('pe-measured.json',fieldmeta.MEASURED),('modules.json',gate.BUILD),")
    change("return dict(window='intent', sources=self.inputs)","return dict(window='modules', sources=self.inputs)")
    change('        text=super().contract()', '''        text=once(super().contract(),"'L':'frozen-six/1'","'L':'graph'")''')
    change("        shutil.copyfile(HERE/'GateHost.cs', src/'GateHost.cs')",
           """        shutil.copyfile(HERE/'GateHost.cs', src/'GateHost.cs')
        shutil.copyfile(ROOT/'spatial_move/model.json',out/'point.json')""")
    change('ActiveLane="{active}", IntentDigest=', 'IntentDigest=')
    change(files[n][files[n].index("        pr.alter(src/'Cleanup.cs'"):files[n].index('        return src')],
           '        host_patch.managed(src,out,self.run,pr.alter,need)\n')
    change('INTENT_DEVELOPMENT_ONLY','MODULES_DEVELOPMENT_ONLY')
    change('    def release(self, t, d, table, cap, begin):',
           '        host_patch.readers(root,pr.alter,need)\n\n    def release(self, t, d, table, cap, begin):')
    change("('draft','run active out')","('draft','out')")
    change('w.draft(a.run,a.active)',"w.draft("+repr(NAME)+",'graph')")
    change('two balanced development windows','one crossed development window')
    change(files[n][files[n].index('    if gate.MATRIX[name]'):files[n].index('class Window(')],
           "    need(name in gate.MATRIX,'window identity')\n    return up.historical()\n\n\n")
    change('        a = super().verifier()', '        a = host_patch.times(super().verifier(),once)')
    text=(ROOT/'route_branch_native/collect.py').read_text()
    verify=text[text.index('    def verify(self,'):text.index('def main():')]
    verify=once(verify,'timeout=240','timeout=600')
    verify=once(verify,'make = transform(archive_eval.make,[',
                'make = transform(archive_eval.make,[("timeout=240","timeout=600"),')
    change('def main():',verify+'\n\ndef main():')
    return files


def build(work):
    need(work.resolve()==work and work.parent==Path('/private/tmp') and work.stat().st_uid==os.getuid()
         and not work.stat().st_mode&0o077 and not list(work.iterdir()),'empty private work')
    files=generate()
    host.collect(need)
    subprocess.run([sys.executable,'-I','-B','-S',ROOT/'intent_modules/build.py',work],check=True,timeout=360)
    need(host.pin(work/'live-image/module.dll')==LIVE and host.pin(work/'live-image/image.json')==IMAGE and
         host.pin(work/'modules.json')==host.REPORT,'G2 build')
    kit=work/'kit'
    kit.mkdir()
    for name,text in files.items():
        if name.endswith('.py'):
            compile(text,name,'exec')
        (kit/name).write_text(text)
    # Only the prior resume weights and fit provenance are imported. No history or permits.
    lib=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
    source=lib/'patrol-spatial-20261215-70de7da2d539.zip'
    need(host.pin(source)==HISTORY,'parent ZIP')
    (work/'fit').mkdir()
    with ZipFile(source) as z:
        payload=z.read('evidence/patrol-point-ipt4b210dae561a.zip')
    with ZipFile(io.BytesIO(payload)) as z:
        for a,b in [('intent','model'),('fit','fit')]:
            (work/'fit'/(b+'.json')).write_bytes(z.read('evidence/run/pending/'+a+'.json'))
    meta=runpy.run_path(str(kit/'fieldmeta.py'))
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        sys.path.insert(0,str(ROOT/'probe135'))
        from prepare135 import archive
        catalog=Path(tmp)/'catalog.json'
        with archive(0) as z:
            catalog.write_bytes(z.read('evidence/source/coverage.json'))
        data=meta['measure'](catalog,ROOT.parents[3],work/'live-image/module.dll')
        meta['project'](catalog.read_bytes(),data)
        (work/'pe-measured.json').write_bytes(data)
    print(json.dumps(dict(kit={k:host.pin(kit/k) for k in files},dda=LIVE,mvid=MODULE,
                          image=IMAGE,fields=MEASURED,roots=ROOTS,starts=0),sort_keys=True))


if __name__=='__main__':
    os.umask(0o077)
    need(Path.cwd()==ROOT,'run from guard-learning')
    build(Path(sys.argv[1]))
