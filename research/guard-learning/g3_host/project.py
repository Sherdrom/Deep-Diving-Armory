"""In-memory projection of the exact G1/G2 sources. No game entry point."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SRC=ROOT/'intent_modules'
CONTRACT='1b44721aadfff27581a8af87360ff60f06be220e404f2b4b69a34ee8dbc698a1'
BASE={
    'intent_batch/contract.json':CONTRACT,
    'intent_modules/build.py':'802768a1644e5fff0bafa98baf959cf45b9ad9b0163c22f876cf333a8ac55df2',
    'intent_modules/project.py':'bbee9711854b612a11c2958cd151ddc0f73be9543e36489dfcca023d4f31e21f',
    'intent_modules/ModuleInteraction.cs':'6307edf20ef7703eee9f261699cae2807fb760c751c5966399fe038b1792b9fe',
    'intent_modules/ModuleModel.cs':'a5c0df64bf8645cfc8a56412a8acef65215e4c8566862b5711e2830c8e3b6e16',
    'intent_modules/ModuleTasks.cs':'9e41ad3180adc2aee2b5c6e85454e6c890dd2f9138e9898109089074e1ab5d02',
    'modules_host/GateHost.cs':'460bea12e232ce1931bbf5e7456f4e6fd256b2e3b367f6209f8977373edd3457',
    'modules_host/host_patch.py':'005a703f5f05e329e20b58bda281f96accff1da81374be73b1cf05b630246958',
    'modules_host/issue.py':'d32015085b8a5b8c86183bbe7a29d5e9f4db33b2e198653ff5acc1d0a39d75b9',
    'modules_host/readback.py':'338b91e915ea0839783115f00ef20a4156f37d6a89e674c46c9625133c3c1d54',
    'modules_host/check.py':'bdc07642edf50578bab789e9a5597863270a78716fc9e953dcb97b59df084b4e'}
for name,digest in BASE.items():
    if sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
        raise ValueError('changed input '+name)
g2=SimpleNamespace(**runpy.run_path(str(SRC/'project.py')))
once=g2.once


def project(original):
    sources=g2.project(original)
    text=sources['IntentGate']
    behavior=(HERE/'Behavior.cs').read_text()
    if behavior.count(CONTRACT)!=1:
        raise ValueError('sampler contract')
    text=once(text,'            internal int Event, Count;',
              '            internal int Event, Count;\n            internal readonly G3Policy Behavior=new();')
    start=text.index('            int index = -1;',text.index('        internal void Plan('))
    stop=text.index('            Wire.Require(hold || index>=0',start)
    text=once(text,text[start:stop],'''            Wire.Require(graph.Active,"G3 requires active graph");
            double[] scores=domain.Select(i=>result.Scores[i]).ToArray();
            var g3=m.Behavior.Select(episode,Who(c),(int)c.ID,t?.Id,t?.Seq,
                canKeep ? t!.Goal : null,canKeep ? result.Scores[dest] : null,
                signal?.Goal,signal?.Confirmed==true,signal?.Covered==true,legal,mask,scores,
                out bool hold,out int index);
''')
    text=once(text,'scores=domain.Select(i=>result.Scores[i]),mask,keepScore=', 'scores,mask,g3,keepScore=')
    sources['IntentGate']=text+'\n'+behavior
    return sources


api=SimpleNamespace(**dict(vars(g2),project=project))


def build(work):
    old=SRC/'build.py'
    text=once(old.read_text(),"g2=SimpleNamespace(**runpy.run_path(str(HERE/'project.py')))","g2=projection")
    text=once(text,"['GraphModel.Forward']", "['GraphModel.Forward','G3Policy.Select']")
    ns=dict(__file__=str(old),__name__='g3_build',projection=api)
    exec(compile(text,str(old),'exec'),ns)
    ns['build'](work)
    path=work/'modules.json'
    report=json.loads(path.read_bytes())
    report.update(contract=CONTRACT, sampler={n:sha256((HERE/n).read_bytes()).hexdigest()
                                             for n in ('project.py','Behavior.cs')})
    path.write_text(json.dumps(report,sort_keys=True,separators=(',',':'))+'\n')
