"""Pin the two transfers before launch. No activation, grants or weight updates."""
import json
from pathlib import Path
import sys
from types import FunctionType

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import project_resume as proj
import frozen
from policy import adapter, need, sha

RUNS={'iplcff7108559f6':dict(guarded='a',seeds=[27255,27262],window=1),
      'ipl67c9cea5d59f':dict(guarded='b',seeds=[27255,27262],window=2)}
LIVE='22a5765d9ff3e67012da7fe0ca10999d4384973eb6462e32c69be126da23f213'
IMAGE='6c31d8d743e3e45207478c4034873ce095ca40f086df7797c445e3cfa902cdb2'
MODULE='0a26e957-341f-4bf8-b2c3-88c1629f7fef'
MEASURED='575f06ff68c47d804e351859cad34df0b7a66a2f5116c2c856bb17e3dd09b6b3'
ROOTS='7d709f5eecff941dbc34243fcfa52b958f686fc84f879aeb04cccf49a829748b'
PLAN=sha((HERE/'PLAN.md').read_bytes())


def generate():
    files=frozen.generate()
    once=adapter()['once']
    def edit(name,old,new):
        files[name]=once(files[name],old,new)
    for name in ('intent_spec.py','fieldmeta.py'):
        for key in ('LIVE','IMAGE','MODULE','MEASURED','ROOTS'):
            old=getattr(frozen,key)
            if old in files[name]:
                edit(name,old,globals()[key])
    for a,b in [
        (repr(json.loads((frozen.HERE/'matrix.json').read_bytes())),repr(RUNS)),
        (sha((frozen.HERE/'PLAN.md').read_bytes()),PLAN),
        ("TAG = 'patrol-stability'","TAG = 'patrol-resume'"),
        ("PREFIX = 'ist'","PREFIX = 'ipl'"), ("other='open'","other='single'")]:
        edit('intent_spec.py',a,b)
    extra=['intent_resume/'+s for s in
           ('PLAN.md','project_resume.py','Pause.cs','check.py','Trials.cs','proof.py','release.py')]
    edit('window.py',"'intent_stability/checks.py'", "'intent_stability/checks.py', "+', '.join(map(repr,extra)))
    for name in ('window.py','verify_gate.py'):
        edit(name,"pins['intent_stability/PLAN.md']","pins['intent_resume/PLAN.md']")
    edit('GateHost.cs',frozen.SLOT,proj.KEY)
    edit('GateHost.cs','? "guarded" : "open"','? "resume" : "single"')
    for a,b in [(frozen.SCHEMA,proj.SCHEMA), ("['other']=='open'","['other']=='single'"),
                ("mode in ('open','guarded')","mode in ('single','resume')"),
                ("mode='guarded' if p.name==e['study']['guarded'] else 'open'",
                 "mode='resume' if p.name==e['study']['guarded'] else 'single'"),
                ("veto = suggest and mode=='guarded' and protected", "veto = suggest and protected"),
                ("keys = 'branch reason", "keys = 'pauseAt restored branch reason"),
                ('def replay(', (HERE/'proof.py').read_text()+'\n\ndef replay('),
                ('    return dict(game=game, mode=mode, calls=pos, ranks=count,',
                 '    pauses=pause_check(game,mode,rows,raw,domain,need)\n'
                 '    return dict(game=game, mode=mode, calls=pos, ranks=count, pauses=pauses,')]:
        edit('verify_gate.py',a,b)
    edit('preflight.py',"""    (tmp/'Fixture.cs').write_text(policy.fixture())
    harness['exercise'].__globals__.update(project=policy.project,HERE=tmp)""",
         """    pause=runpy.run_path(str(G/'intent_resume/check.py'))
    (tmp/'Fixture.cs').write_text(pause['fixture']())
    pause['configure'](harness,tmp)""")
    start,sep,body=files['preflight.py'].partition('    cases = [(')
    need(sep,'preflight cases')
    files['preflight.py']=start+sep+body.replace("'open'","'single'").replace("'guarded'","'resume'")
    edit('preflight.py','    long_cases={}',"    cases += pause['cases']()\n    long_cases={}")
    edit('preflight.py',"        if game=='long_guarded':","""        if layout.startswith('pause_'):
            pause['inspect'](out/game,layout[6:],mode)
        if game=='short_resume':
            idx=next(i for i,r in enumerate(rows) if r['restored'])
            for key,wrong in [('restored',False),('pauseAt',rows[idx]['pauseAt']+1)]:
                bad=deepcopy(rows)
                bad[idx][key]=wrong
                try:
                    replay(bad)
                except ValueError as exc:
                    need(str(exc) in ('wrong switch','wrong pause mode'),'unrelated pause error')
                    totals['denied']+=1
                else:
                    raise ValueError('unblocked '+key)
        if game=='long_resume':""")
    edit('preflight.py',"any(r['protectedRank'] and r['applied'] for r in unguarded)",
         "any(r['veto'] for r in unguarded)")
    edit('preflight.py',"totals['denied']==19","totals['denied']==21")
    return files


if __name__=='__main__':
    writer=FunctionType(frozen.issue.__code__,dict(vars(frozen),generate=generate))
    writer(Path(sys.argv[1]))
