"""Compile the private DDA G2 image twice. No code from the image is executed."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import subprocess
from types import FunctionType, SimpleNamespace

HERE=Path(__file__).resolve().parent


def inspect_pe(work,g2):
    # Decode method operands from a file. Do not resolve, load or execute the target.
    inspector=HERE.parent/'duties/training/ReadN8.cs.in'
    text=g2.pinned(inspector,'f07fa58c4b8b488ae5dc30a90faa65c8198eff8b156f63ef9a068fb798fa0438').decode()
    text=g2.once(text,'target=="Action.Invoke"','target=="Item.TryInteract" || target=="Action.Invoke"')
    roslyn=runpy.run_path(str(HERE.parent/'intent_port/build.py'))
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        d=Path(tmp)
        (d/'Read.cs').write_text(text)
        roslyn['compile_bcl'](d/'Read.dll',[d/'Read.cs'])
        meta=json.loads(subprocess.check_output([roslyn['DOT'],d/'Read.dll',work/'live-image/module.dll'],
                        cwd=d,env=roslyn['env'](d),timeout=30))
    checks={
        'HunterPatrol.ChooseCore':['PatrolBridge.NewPoint'],
        'PatrolBridge.NewPoint':['PatrolBridge/IntentRound.AssignPoint'],
        'PatrolBridge/IntentRound.AssignPoint':['PatrolBridge/IntentRound.PickPoint'],
        'HunterPatrol.Broadcast':['PatrolBridge.ReportRoute'],
        'PatrolBridge.ReportRoute':['PatrolBridge/IntentRound.Report'],
        'PatrolBridge/IntentRound.Report':['GuardSystem.ReportPatrol'],
        'GuardSystem.ReportPatrol':['HunterPatrol.Receive'],
        'HunterPatrol.Receive':['PatrolRoute.Receive','PatrolBridge.ReceivedRoute'],
        'GuardSystem/PatrolGait.Postfix':['HunterPatrol.get_RunInTransit'],
        'HunterPatrol.get_RunInTransit':['PatrolBridge.TransitRun'],
        'PatrolBridge.TransitRun':['PatrolBridge/IntentRound.Gait'],
        'PatrolBridge.DispatchRecorded':['PatrolBridge/IntentRound.LadderOpportunity'],
        'PatrolBridge/IntentRound.LadderOpportunity':['Item.TryInteract','PatrolBridge/InteractionObserver.Installed'],
        'PatrolBridge/InteractionObserver.Prefix':['PatrolBridge/IntentRound.SawInteraction'],
        'PatrolBridge/IntentRound.Score':['ModuleModel.Score'],
        'PatrolBridge/IntentRound.Plan':['GraphModel.Forward'],
        'PatrolBridge.Stop':['PatrolBridge/IntentRound.CloseModules']}
    if set(meta['types']) & {'Character','Hand','World','TestLadder','SyntheticPath','Probe','Item'}:
        raise ValueError('fixture in DDA')
    edges=[]
    for caller,targets in checks.items():
        for target in targets:
            match=[e for e in meta['edges'] if e.startswith(caller+' call') and e.endswith(' '+target)]
            if len(match)!=1:
                raise ValueError('IL edge '+caller+' -> '+target)
            edges+=match
    return edges


def build(work):
    if list(work.iterdir()):
        raise ValueError('use a new private mktemp directory')
    g2=SimpleNamespace(**runpy.run_path(str(HERE/'project.py')))
    g1=runpy.run_path(str(g2.G1/'build.py'))
    FunctionType(g1['build'].__code__,dict(g1,project=g2))(work)
    edges=inspect_pe(work,g2)
    hashes={name:hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in
            ('ModuleModel.cs','ModuleTasks.cs','ModuleInteraction.cs','project.py','build.py',
             'model.json','architecture.json','DESIGN.md')}
    info=dict(schema='intent-modules-build/1',source=hashes,edges=edges,parent=g2.PARENT,graphSources=g2.PINS,
              image=hashlib.sha256((work/'live-image/image.json').read_bytes()).hexdigest(),
              gameStarts=0)
    (work/'modules.json').write_text(json.dumps(info,sort_keys=True,separators=(',',':'))+'\n')


if __name__=='__main__':
    os.umask(0o077)
    build(Path(sys.argv[1]))
