"""Static inspection of every monitored field. No engine, reflection load or type initialization."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
OLD = 'c6567b78f951d472a933bfff3577af237e1f6eeea509298fbd5fdc8a2fcb8040'
MEASURED = '942f7a8e7d1f987d316a70f858abdd98fd64d1d26b7725f222da89721b8fe9b6'
BOUND = '6b4b09a71f3ff6d0c1ab8a0e95d556914cece550b14a038b7f4fdbf945f00ba2'
DDA = 'LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def measure(catalog, tree, module):
    need(sha(catalog.read_bytes())==OLD, 'unexpected base coverage')
    api = runpy.run_path(str(HERE.parent/'intent_port/build.py'))
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='intent-static-') as temp:
        p=Path(temp)
        app=p/'Fields.dll'
        api['compile_bcl'](app, [HERE/'Fields.cs'])
        data=subprocess.check_output([api['DOT'],app,catalog,tree/'BarotraumaCore.dll',
                                      tree/'DedicatedServer.dll',module],
                                     cwd=p,env=api['env'](p),timeout=30)
    need(sha(data)==MEASURED, 'deployed fields do not match the release')
    return data


def project(before, data):
    need(sha(before)==OLD and sha(data)==MEASURED, 'untrusted field table')
    base, observed = map(json.loads,(before,data))
    need(len(base)==len(observed)==53, 'incomplete field table')
    count = 0
    for row, actual in zip(base,observed):
        field=row['root']
        need(field['assembly']==actual['image']['name'] and field['owner']==actual['owner']
             and field['field']==actual['field'] and actual['cctor']==(field['basis']=='observed')
             and row['token'] in (None,actual['token']), 'wrong field or static initializer')
        if field['assembly']=='Deep-Diving-ArmoryServer':
            need(row['token'] is None, 'unexpected base DDA token')
            row.update(image=actual['image'],token=actual['token'])
            count += 1
        else:
            need(row['image']==actual['image'], 'unrelated module changed')
    after=(json.dumps(base,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    need(count==14 and sha(after)==BOUND, 'invalid projection')
    return after


if __name__=='__main__':
    os.umask(0o077)
    template,work=map(Path,sys.argv[1:])
    old=template/'pending/source/coverage.json'
    data=measure(old,template/'tree',work/'live-image/module.dll')
    result=project(old.read_bytes(),data)
    with (work/'pe-measured.json').open('xb') as f:
        f.write(data)
    print(sha(data),sha(result))
