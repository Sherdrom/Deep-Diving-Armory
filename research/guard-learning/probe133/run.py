"""A single precheck and a single formal BCL-only run. No build or historical launcher here."""
from pathlib import Path
import os
import sys
import time
import shutil
import subprocess
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pins import *
from build import env
from contract import contract,expect,mutations,IMAGE

C='8e2dd7a119c908079131e84a731906965653d3bac7ec8274ce740c547e15abf3'
OLD_DIR=BASE.parent/'probe132'


def write(f,b):
    with f.open('xb') as out:
        out.write(b)
        out.flush()
        os.fsync(out.fileno())
    f.chmod(0o400)


def read_log(b):
    rows=list(map(json.loads,b.splitlines()))
    d={r['name']:r['value'] for r in rows}
    check(len(d)==len(rows),'duplicate names')
    return d


def setup(t):
    clean=t/'clean'
    b=json.loads((clean/'build.json').read_bytes())
    code=source132(OLD_DIR)
    code['Pilot']=(BASE/'Pilot.cs').read_text()
    check({k+'.cs':sha(v.encode()) for k,v in code.items()}==b['sources'],'source drift')
    spec=contract(b)
    check(encode(spec)==(t/'contract.json').read_bytes() and sha(encode(spec))==C,'case declarations')
    f=clean/'Cases.dll'
    check(sha(f.read_bytes())==IMAGE and identity(f.read_bytes())==b['declarations'] and
          sha((clean/'Cases.runtimeconfig.json').read_bytes())==b['runtime'],'module')
    return b,spec


def run(t,mini,seal=None):
    b,spec=setup(t)
    p=t/'evidence'
    label='pilot' if mini else 'main'
    if mini:
        p.mkdir(mode=0o700)
        write(p/'build.json',encode(b))
        write(p/'contract.json',encode(spec))
    else:
        check(sha((p/'freeze.json').read_bytes())==seal and
              (p/'freeze.json').read_bytes()==freeze(t),'frozen preconditions')
    folder=t/label
    folder.mkdir(mode=0o700)
    for name in ('Cases.dll','Cases.runtimeconfig.json'):
        shutil.copyfile(t/'clean'/name,folder/name)
        (folder/name).chmod(0o400)
    check(sha((folder/'Cases.dll').read_bytes())==IMAGE,'binary copy')
    args=['--precheck']
    if not mini:
        root=BASE.parents[4]  # MacOS/LocalMods/repository/research/guard-learning/probe133
        args=[root/'DedicatedServer.dll',root/'Farseer.NetStandard.dll']
        import project
        meta=project.history(PREVIOUS)[3]
        check(all(sha(f.read_bytes())==meta[f.name]['sha'] for f in args),'PE data inputs')
    mark=dict(label=label,image=IMAGE,contract=C,seal=seal,at=time.monotonic_ns())
    write(p/(label+'.start'),encode(mark))
    try:
        with (p/(label+'.jsonl')).open('xb') as out:
            result=subprocess.run([Path(shutil.which('dotnet')).resolve(),folder/'Cases.dll',*args],
                cwd=folder,env=env(folder),timeout=30,stdout=out,stderr=subprocess.PIPE)
            out.flush()
            os.fsync(out.fileno())
        f=p/(label+'.jsonl')
        f.chmod(0o400)
        raw=f.read_bytes()
        mark.update(end=time.monotonic_ns(),exit=result.returncode,sha=sha(raw))
        write(p/(label+'.lock'),encode(mark))
        if result.stderr:
            write(t/(label+'.err'),result.stderr)
        check(result.returncode==0 and not result.stderr and sha((folder/'Cases.dll').read_bytes())==IMAGE,'test exit')
        d=read_log(raw)
        expect(d,spec,mini)
        if mini:
            rejects=mutations(d,spec)
            check(len(rejects)==10,'negative coverage')
            write(p/'negative.json',encode(rejects))
            print('PRECHECK',len(d),len(rejects),mark['sha'])
        else:
            primary(p,d,spec)
    except BaseException as error:
        write(p/(label+'.first'),encode(dict(type=type(error).__name__,reason=str(error).replace(str(Path.home()),'$HOME')[:240])))
        raise


def legacy_reader():
    raw=(OLD_DIR/'audit.py').read_text()
    check(raw.count("w['round']==1")==1,'legacy predicate')
    return raw.replace("w['round']==1","w['round']==expected_epoch[name]")


def primary(p,d,spec):
    import project, inventory
    scope={'__file__':str(OLD_DIR/'audit.py'),'__name__':'pinned_132','expected_epoch':spec['epochs']}
    exec(compile(legacy_reader(),'offline-132-with-epochs','exec'),scope)
    checked=scope['validate'](d,PREVIOUS)
    ledger,summary=inventory.fields(*project.history(PREVIOUS),[d['engine-meta'],d['physics-meta']])
    write(p/'primary.json',encode(dict(checked=checked,coverage=summary,
        ledger=sha(b''.join(map(encode,ledger))),lock=sha((p/'main.lock').read_bytes()))))
    cost=[]
    paths=[]
    for n,t in d.items():
        if n not in checked:
            continue
        g=t['searches'][0]
        for root,c in zip(g['roots'],g['stats']['byRoot']):
            cost.append(dict(case=n,root=root,account=c,frequency=t['limits']['frequency']))
        for path in t['proofs']:
            paths.append(dict(case=n,**path))
    write(p/'costs.jsonl',b''.join(map(encode,cost)))
    write(p/'paths.jsonl',b''.join(map(encode,paths)))
    files=['freeze.json','primary.json','main.lock','paths.jsonl','costs.jsonl']
    receipt=dict(status='PASS-SYNTHETIC',old='STOP',image=IMAGE,cases=len(d),mini=10,mutations=10,
        confirmed=sum(x['confirmed'] for x in paths),changed=sum(not x['confirmed'] for x in paths),
        lanes=len(cost),blocked=sum(x['block']=='retained' for x in checked.values()),
        digests={k:sha((p/k).read_bytes()) for k in files},native=0,updates=0,realRoot=None)
    write(p/'receipt.json',encode(receipt))
    print('MAIN',encode(receipt).decode())


def freeze(t):
    p=t/'evidence'
    b,spec=setup(t)
    check((p/'contract.json').read_bytes()==encode(spec) and (p/'build.json').read_bytes()==encode(b),'build records')
    pre=['build.json','contract.json','pilot.start','pilot.jsonl','pilot.lock','negative.json']
    neg=json.loads((p/'negative.json').read_bytes())
    check(len(neg)+len(spec['order'])+len(spec['pilot'])==48 and not list(p.glob('*.first')),'precheck incomplete')
    return encode(dict(old=OLD,workspace=WORK,receipt=STOP,predecessor=sha(PREVIOUS.read_bytes()),
        policy=dict(compile=1,processes=2,groups=48,precheck=10,negative=10,main=28,formal=1,review=1,native=0),
        pre={f:sha((p/f).read_bytes()) for f in pre},compiled=IMAGE,reader=sha(legacy_reader().encode()),
        source={x.name:sha(x.read_bytes()) for x in sorted(BASE.iterdir()) if x.is_file()}))


if __name__=='__main__':
    step=sys.argv[1]
    t=Path(sys.argv[2]).resolve()
    if step=='pilot':
        run(t,True)
    elif step=='freeze':
        raw=freeze(t)
        shutil.copytree(BASE,t/'evidence'/'source')
        write(t/'evidence'/'freeze.json',raw)
        print('FROZEN',sha(raw))
    elif step=='main':
        run(t,False,sys.argv[3])
    else:
        raise ValueError('mode')
