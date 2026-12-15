"""Pure .NET hand worlds and numerical contract vectors. This CLI cannot launch a game."""
from hashlib import sha256
from pathlib import Path
from types import FunctionType
import json
import math
import os
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
pr=runpy.run_path(str(HERE/'project.py'))
for n,pin in {'check.py':'f4d08381432cff44c52e5932c0838ef1dfc993e81e6d446b55f9e1231bfd3ef3',
              'World.cs':'2f490971e63d67e25c8a5598a0ca2cd3bca07e0fd31e336cd20e356e6b5f0e00',
              'Probes.cs':'2de34773060de59c34fe935e8f9deeb99703c63f7b7dc6f0575dce0fbb5dde4d'}.items():
    pr['g2'].pinned(pr['SRC']/n,pin)
b=runpy.run_path(str(pr['SRC']/'check.py'))
api,once,need,enc,sha=(b[k] for k in ('api','once','need','enc','sha'))
STREAMS='graph modules joint intent point runtime events'.split()
CASES=('multi','stall_clue','radio','empty')
SAMPLES={lane+str(i):CASES[i%4] for lane in 'abcd' for i in range(25)}
EXTRA={'a0':'multi','a1':'stall_clue','b0':'radio','b1':'empty'}
need(list(SAMPLES)==json.loads((ROOT/'intent_batch/contract.json').read_bytes())['tags'],'numeric order')
VECTORS='6d2ddcd8d46f25873ca389dfde460e8f58561a9a2c9ab179da2f04c4266c7e30'


def fixture():
    s=once(b['fixture'](),'string game="bcl_"+layout;', '''string path=layout;
        if(layout.StartsWith("extra-")) layout=layout.Substring(6);
        int start=layout.IndexOf('_');
        string tag=layout.Substring(0,start);
        layout=layout.Substring(start+1);
        string game=$"bcl_{layout}-{tag[0]}-{tag.Substring(1)}-L";''')
    s=once(s,'Path.GetDirectoryName(Root)!,layout','Path.GetDirectoryName(Root)!,path')
    s=once(s,'        if(args[0]=="forward")','        if(args[0]=="vectors") { Vectors(); return; }\n        if(args[0]=="forward")')
    return s+'\n'+(HERE/'Vectors.cs').read_text().replace('using System;','').replace('using System.Text.Json;','').replace('using DDA.EnemyAI;','')


def compare(a,b):
    if isinstance(b,float):
        need(type(a) in (int,float) and math.isfinite(a) and abs(a-b)<=2e-12,'float vector')
        return abs(a-b)
    if isinstance(b,dict):
        need(a.keys()==b.keys(),'vector keys')
        return max((compare(a[k],v) for k,v in b.items()),default=0.)
    if isinstance(b,list):
        need(len(a)==len(b),'vector length')
        return max((compare(x,y) for x,y in zip(a,b)),default=0.)
    need(type(a) is type(b) and a==b,'vector value')
    return 0.


def vectors(out,tmp,dll):
    reference=subprocess.check_output([sys.executable,'-I','-B','-S',ROOT/'intent_batch/vectors.py'])
    need(sha(reference)==VECTORS,'external cases')
    cases=json.loads(reference)['cases']
    inp=b''.join(enc(x['inputs']) for x in cases.values())
    rows=subprocess.check_output([api['DOT'],dll,'vectors'],cwd=tmp,input=inp,env=api['env'](tmp)).splitlines()
    need(len(rows)==len(cases)==16,'vector count')
    got=dict(zip(cases,map(json.loads,rows)))
    errors=[]
    for k,want in cases.items():
        want=dict(want)
        del want['inputs']
        errors.append(compare(got[k],want))
        if 'g3' in want:
            need(got[k]['g3']['u']==want['g3']['u'],'exact u')
    (out/'vectors.json').write_bytes(enc(got))
    return dict(cases=len(rows),maxError=max(errors),external=VECTORS)


def subset(raw,events):
    # Fields read by modules_reader.tickets. A second test uses the full projected journal.
    inputs=[(i,json.loads(r['data']['wire'])['context']) for i,r in enumerate(raw,1) if r['channel']=='route_inputs']
    labels=[(i,r['data']) for i,r in enumerate(events,1) if r['kind']=='choice']
    need(len(inputs)==len(labels),'ticket count')
    return [dict(source=d['source'],sample=None,counter=None,ticket=d['ticket'],input=i,proposal=q-1,
                 choice=q,actual=d['target'],legal=c['legal']) for (i,c),(q,d) in zip(inputs,labels)]


def emit(out,tmp,dll):
    trial=tmp/'hand'
    trial.mkdir()
    _,_,high,low=b['base'].historical()
    for k,data in dict(graph=pr['g2'].graph.model_bytes(),modules=pr['g2'].model_bytes(),
                       point=pr['g2'].parent.model_bytes(),high=high).items():
        (trial/k).write_bytes(data)
    (trial/'switches').write_text('active\n'*4)
    names={}
    matrix=[(tag,case,False) for tag,case in SAMPLES.items()]
    for tag,old in EXTRA.items():
        matrix.extend((tag,c,True) for c in (*CASES,'clue','zero','death','fit','ladder_climbed') if c!=old)
    for tag,case,extra in matrix:
        name=('extra-' if extra else '')+tag+'_'+case
        game=f'bcl_{case}-{tag[0]}-{tag[1:]}-L'
        names[name]=(tag,case,game)
        pkt=dict(game=game,index=0,domain='patrol-point/1/'+game,weights=enc(low).decode(),
                 model=sha(enc(low)),schema='patrol-point-weights/1')
        (trial/(game+'.packet')).write_bytes(enc(pkt))
    subprocess.run([api['DOT'],dll,'active',*names],cwd=trial,check=True,timeout=90,
                   env=dict(api['env'](trial),N8_RESEARCH_OUTPUT=str(trial/'capture')))
    for name,(tag,case,game) in names.items():
        folder=out/'extra'/name[6:] if name.startswith('extra-') else out/'samples'/tag
        folder.mkdir(parents=True)
        rows={}
        for key in STREAMS:
            f=trial/name/(key+'.jsonl')
            data=f.read_bytes() if f.exists() else b''
            (folder/f.name).write_bytes(data)
            rows[key]=list(map(json.loads,data.splitlines()))
        record=subset(rows['runtime'],rows['events'])
        (folder/'records.json').write_bytes(enc(record))
        (folder/'case.json').write_bytes(enc(dict(game=game,tag=tag,actors=[31,52],mode='active')))
    return len(names)


def main(out):
    need(out.resolve()==out and out.parent==Path('/private/tmp') and out.stat().st_uid==os.getuid()
         and not out.stat().st_mode&0o077 and not list(out.iterdir()),'empty private mktemp dir')
    with tempfile.TemporaryDirectory(dir=out) as td:
        tmp=Path(td)
        dll=FunctionType(b['compile_bcl'].__code__,dict(b,g2=pr['api'],fixture=fixture))(tmp,True)
        v=vectors(out,tmp,dll)
        cases=emit(out,tmp,dll)
    report=dict(schema='g3-bcl/1',source='synthetic',contract=pr['CONTRACT'],vectors=v,
                groups=cases,files={str(p.relative_to(out)):sha(p.read_bytes()) for p in sorted(out.rglob('*')) if p.is_file()},
                gameStarts=0,updates=0,approvals=0)
    (out/'bcl.json').write_bytes(enc(report))
    print(sha(enc(report)),cases,v)


if __name__=='__main__':
    os.umask(0o077)
    main(Path(sys.argv[1]))
