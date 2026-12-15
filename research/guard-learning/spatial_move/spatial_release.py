"""Create a private, non-launching assessment kit. Both lanes inherit the same published controllers."""
from pathlib import Path
from types import FunctionType
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/'intent_resume')]
import release as resume
from point_project import POINT_SHA, model_bytes

RUNS={'ipt4b210dae561a':dict(guarded='a',seeds=[27255,27262],window=1),
      'ipt8f121a4c2537':dict(guarded='b',seeds=[27255,27262],window=2)}
LIVE='d55b8761df91d071bdeeda7eb7f18b1fc53e993a7c8d9f24a4ccb312801ab80b'
IMAGE='26e36b23c000a8d9aeb103ba4feaf32469d8cb2e3a9cdba0a48e178896f16634'
MODULE='3cdc70da-9d91-482b-9593-b0cb5bebc1fc'
MEASURED='48bb31a70aef05f52ecbaabbe93dd9a9c6e12825eb49511cec96df7739d9b934'
ROOTS='2c00bb18b68603b81ba3217cb36ba2e0b1e3490776008e437ce2bf53a991bc5b'
PLAN=resume.sha((HERE/'PLAN.md').read_bytes())
SOURCES=['PLAN.md','model.json','point_model.py','PointHead.cs','PointNavigation.cs','point_project.py',
         'Trials.cs','check.py','GateHost.cs','point_audit.py','spatial_release.py']


def generate():
    model_bytes()
    files=resume.generate()
    once=resume.adapter()['once']
    def edit(name,old,new):
        files[name]=once(files[name],old,new)

    for name in ('intent_spec.py','fieldmeta.py'):
        for key in ('LIVE','IMAGE','MODULE','MEASURED','ROOTS','PLAN'):
            old=getattr(resume,key)
            if old in files[name]:
                edit(name,old,globals()[key])
    for old,new in [(repr(resume.RUNS),repr(RUNS)), ("TAG = 'patrol-resume'","TAG = 'patrol-point'"),
                    ("PREFIX = 'ipl'","PREFIX = 'ipt'"),
                    ("other='single'",f"other='shadow', high='resume', point='{POINT_SHA}', radius=70, finish=120")]:
        edit('intent_spec.py',old,new)
    for name in ('window.py','verify_gate.py'):
        edit(name,"pins['intent_resume/PLAN.md']","pins['spatial_move/PLAN.md']")
    edit('window.py',"'intent_resume/release.py')", "'intent_resume/release.py', "+
         ', '.join(repr('spatial_move/'+s) for s in SOURCES)+')')
    edit('window.py',"    need(pins['spatial_move/PLAN.md']", """    need(pins['spatial_move/GateHost.cs']==pins['intent_control/GateHost.cs'], 'host drift')
    need(pins['spatial_move/PLAN.md']""")
    edit('window.py',"        shutil.copyfile(HERE/'GateHost.cs', src/'GateHost.cs')",
         """        points=(ROOT/'spatial_move/model.json').read_bytes()
        need(base.pin(ROOT/'spatial_move/model.json')==e['study']['point'],'point model')
        point=base64.b64encode(points).decode('ascii')
        shutil.copyfile(HERE/'GateHost.cs', src/'GateHost.cs')""")
    edit('window.py',"f'    internal const string IntentWeights=",
         """f'    internal const string PointWeights="{point}", PointDigest="{e["study"]["point"]}";\\n'
                 f'    internal const string IntentWeights=""")
    edit('window.py',"'intent0','intent1',", "'intent0','intent1','spatial0','spatial1',")
    edit('window.py',"""'gate sidecar count')""","""'gate sidecar count')
    need({x.name for x in Path(folder).glob('spatial*')} ==
         {'spatial%d.jsonl'%i for i in range(count)},'point sidecar count')""")
    files['GateHost.cs']=(HERE/'GateHost.cs').read_text()
    edit('verify_gate.py',"e['study']['other']=='single'", """e['study']['other']=='shadow'
         and e['study']['high']=='resume' and e['study']['point']==pins['spatial_move/model.json']""")
    edit('verify_gate.py',"    mode='resume' if p.name==e['study']['guarded'] else 'single'",
         """    mode='resume'
    point_mode='active' if p.name==e['study']['guarded'] else 'shadow'""")
    edit('verify_gate.py',"    same(seals[2]['data'],expected,'high-level seal')",
         """    point_name='spatial%d.jsonl'%i
    point_rows, point_sha=columns(p/'capture'/point_name)
    point_pin=e['study']['point']
    expected['spatial']=dict(name=point_name,mode=point_mode,rows=len(point_rows),sha=point_sha,policy=point_pin)
    same(seals[2]['data'],expected,'high-level seal')
    trust=(root/'projected/Trust.cs').read_text()
    token='PointWeights="'
    need(trust.count(token)==1 and trust.count('PointDigest="'+point_pin+'"')==1,'bound point head')
    point_weights=base64.b64decode(trust.split(token)[1].split('"')[0], validate=True)
    spatial=audit_points(j['episode'],point_mode,point_rows,rows,raw,ev,point_weights,point_pin)""")
    edit('verify_gate.py',"return dict(result, seal=expected)","return dict(result, seal=expected, spatial=spatial)")
    files['verify_gate.py']+='\n\n'+(HERE/'point_audit.py').read_text()
    # Existing 64 high-level cases exercise the new projection with the optional head absent.
    edit('preflight.py',"    pause['configure'](harness,tmp)",'''    exercise=pause['configure'](harness,tmp)
    old_inputs=exercise.__globals__['inputs']
    def inputs():
        data=old_inputs()
        def world():
            src=data['fixture_sources']()
            u=src['WorldTypes']
            u=u.replace('(int X,int Width) Rect => (ID*200-100,200);','(int X,int Width,int Height) Rect => (ID*200-100,200,220);')
            u=u.replace('public bool IsDisabled => false;','public int ID=>hull.ID; public bool Removed=>false; public bool IsDisabled=>false;')
            return dict(src,WorldTypes=u)
        return dict(data,fixture_sources=world)
    from types import SimpleNamespace
    point=SimpleNamespace(**runpy.run_path(str(G/'spatial_move/point_project.py')))
    exercise.__globals__.update(project=point.project,inputs=inputs)
    need(point.POINT_SHA==sha(point.model_bytes()),'point model')''')
    return files


if __name__=='__main__':
    writer=FunctionType(resume.frozen.issue.__code__,dict(vars(resume.frozen),generate=generate))
    writer(Path(sys.argv[1]))
