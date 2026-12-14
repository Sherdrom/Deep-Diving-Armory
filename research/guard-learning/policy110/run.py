"""One sealed CPU experiment and one byte-for-byte continuation check."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from head import (ROOT, BASE, SEED, OLD, OPT, TOL, need, digest, sha, read, write,
                  start, restore, update)
from task import CASES, TASKS, BATCH, UPDATES, SPLIT, plan, probes, collect, bound, verify_episode
from client import build, invoke
from tests import preflight

SOURCES = ['head.py','task.py','tests.py','client.py','run.py','verify.py','Residual.cs','Fixture.cs','CONTRACT.md']
PRIOR = ['Policy.cs','policy.json','decisions.py','boundary.py']


def hashes(folder):
    return {str(p.relative_to(folder)):sha(p.read_bytes()) for p in sorted(folder.rglob('*')) if p.is_file()}


def freeze(root):
    p=root/'package'
    p.mkdir()
    for src,files in [(ROOT,SOURCES),(BASE,PRIOR)]:
        d=p/src.name
        d.mkdir()
        for name in files:
            shutil.copyfile(src/name,d/name)
    bins=build(root/'compiled')
    (p/'preflight').mkdir()
    tests=preflight(root/'compiled',p/'preflight')
    spec=dict(schema='policy110-contract/1',seed=SEED,old=OLD,updates=UPDATES,batch=BATCH,split=SPLIT,
              tolerance=TOL,optimizer=OPT,cases=CASES,tasks=TASKS,anchor=['anchor',0,1],
              compilation=bins,fixtures=len(tests['negative']),sources=hashes(p))
    write(p/'freeze.json',spec)
    print(digest(spec))


def locked(p,expected):
    spec=read(p/'freeze.json')
    need(digest(spec)==sha((p/'freeze.json').read_bytes())==expected,'freeze hash')
    need(ROOT==p/'policy110' and hashes(p.parent/'compiled')==spec['compilation'],'compiled identity')
    for rel,h in spec['sources'].items():
        need(sha((p/rel).read_bytes())==h,'drift '+rel)
    return spec


def persist(folder,cp):
    n=cp['step']
    write(folder/f'model-{n}.json',cp['model'])
    write(folder/f'state-{n}.json',cp)


def evaluate(work,folder,cp):
    cases=probes()
    answers=invoke(work,folder/f"model-{cp['step']}.json",[r for name,r in cases],cp['policy'])
    write(folder/f"evaluation-{cp['step']}.json",answers)
    errors={}
    for (name,req),out in zip(cases,answers):
        bound(name,req,out,cp['model'],errors)
    need(answers[0]['index']==(0 if cp['step']==0 else 1),'predeclared anchor')
    return errors


def train(p,folder,end,resume=None):
    work=p.parent/'compiled'
    if resume is None:
        folder.mkdir()
        cp=start()
        persist(folder,cp)
        evaluate(work,folder,cp)
    else:
        cp=restore(read(folder/f'state-{SPLIT}.json'),resume)
        need(cp['step']==SPLIT and cp['cursor']==80,'restore boundary')
    while cp['step']<end:
        n=cp['step']
        spec=plan(n,cp['cursor'])
        model=folder/f'model-{n}.json'
        need(sha(model.read_bytes())==cp['policy'],'on policy')
        answers=invoke(work,model,[r for name,r in spec],cp['policy'])
        write(folder/f'actions-{n}.json',answers)
        errors={}
        games=collect(cp,answers,errors)
        write(folder/f'games-{n}.json',games)
        child,g=update(cp,games,verify_episode)
        persist(folder,child)
        write(folder/f'update-{n}.json',dict(before=digest(cp),after=digest(child),errors=errors,
              gradient=g,episodes=len(games),successes=sum(x['success'] for x in games)))
        cp=child
    if end==UPDATES:
        evaluate(work,folder,cp)
    return digest(cp)


def official(p,expected):
    need(not any((p/k).exists() for k in ('attempt.json','STOP','primary','replica')), 'already started')
    locked(p,expected)
    write(p/'attempt.json',dict(freeze=expected,primary=1,recheck=1))
    clock=time.monotonic()
    try:
        final=train(p,p/'primary',UPDATES)
        elapsed=time.monotonic()-clock
        checkpoint=train(p,p/'replica',SPLIT)
        need(checkpoint==sha((p/'primary'/f'state-{SPLIT}.json').read_bytes()),'split mismatch')
        cmd=[sys.executable,'-I','-B',__file__,'resume',str(p.parent),expected,checkpoint]
        sub=subprocess.run(cmd,capture_output=True,text=True,timeout=60)
        need(sub.returncode==0 and sub.stdout.strip()==final,'resume '+sub.stderr[-400:])
        need(hashes(p/'primary')==hashes(p/'replica'),'continuation mismatch')
        write(p/'finish.json',dict(freeze=expected,checkpoint=checkpoint,final=final,
            primarySeconds=elapsed,totalSeconds=time.monotonic()-clock,replica=digest(hashes(p/'replica'))))
        report=subprocess.check_output([sys.executable,'-I','-B',ROOT/'verify.py'],cwd=p,timeout=30)
        with (p/'receipt.json').open('xb') as f:
            f.write(report)
        print(report.decode())
    except BaseException as exc:
        write(p/'STOP',dict(error=type(exc).__name__,reason=str(exc)[:600]))
        raise


if __name__=='__main__':
    action=sys.argv[1]
    root=Path(sys.argv[2]).resolve()
    need(root.is_dir() and root.stat().st_uid==os.getuid() and not root.stat().st_mode&0o077
         and root.parent==Path('/private/tmp') and root.name.startswith('dda-h110.'),'private output')
    p=root/'package'
    if action=='freeze':
        freeze(root)
    elif action=='official':
        official(p,sys.argv[3])
    elif action=='resume':
        locked(p,sys.argv[3])
        need(not (p/'STOP').exists() and not (p/'finish.json').exists()
             and not (p/'replica'/f'actions-{SPLIT}.json').exists(),'resume locked')
        print(train(p,p/'replica',UPDATES,sys.argv[4]))
    else:
        raise SystemExit('freeze | official')
