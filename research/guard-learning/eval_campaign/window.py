"""Stage a fixed run list, or consume its separate external approvals in the foreground."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from plan import ROOT, native, s, need, key, eq, expand

EVAL = ROOT/'native_eval'
PY = [sys.executable,'-I','-B','-S']


def frozen(folder,index):
    entries = s.load(folder/'index.json',index)
    plan = s.load(folder/'design.json',entries['design.json'])
    chain = s.load(folder/'lineage.json',entries['lineage.json'])
    docs = expand(plan,chain[-1]['pin'])
    eq({k:key(v) for k,v in docs.items()},entries,'panel index')
    for k,value in docs.items():
        eq(value,s.load(folder/k,entries[k]),'changed panel file')
    return plan,docs


def portion(plan,start,count):
    need(type(start) is int and start>=1 and type(count) is int and 1<=count<=6
         and start+count<=len(plan['jobs'])+1,'selection')
    return plan['jobs'][start-1:start-1+count]


def inspect(t,doc):
    """Check the original entrypoint and independently compare every reviewed role and seed."""
    req = s.load(t/'pending/request.json')
    pin = key(req)
    need(req['mode']=='pair' and req['schema']=='native-eval-release/1'
         and req['root']==str(t) and req['groups']==[['a','b']] and req['cap']==2
         and not req['training'] and req['updates']==0 and req['delay']==4
         and req['evaluation']==key(doc) and req['model']=='frozen-eval/1','request')
    need(not list(t.glob('unit-*')) and t.name==doc['run'],'started or wrong run')
    eq(doc,s.load(t/'pending/eval.json',key(doc)),'different evaluation')
    actual = json.loads(subprocess.check_output(PY+[EVAL/'prepare_eval.py','inspect',t,pin],timeout=180))
    eq(actual,dict(request=pin,evaluation=key(doc),run=doc['run'],lanes=doc['lanes'],
                   seeds=doc['seeds'],allow=doc['allow'],authorized=False),'unreviewed release')
    models = native.resolve(doc)
    engine = native.template()[1]
    ids = set()
    for lane in s.LANES:
        p = t/'output'/lane
        fz = s.load(p/'freeze.json',req['table'][lane]['freeze'])
        eq(fz['engineStarts'],1,'process budget')
        expected = s.project(doc,engine,t.parent.name.split('.')[-1],lane,models[lane])
        for name,value in expected.items():
            eq(value,s.load(p/(name+'.json')),'job payload')
        jobs = expected['plan']['jobs']
        ids.update(j['episode'] for j in jobs)
        eq([j['episode'] for j in jobs],req['table'][lane]['keys'],'job order')
    need(len(ids)==4,'episode identity')
    return actual


def stage(workspace,folder,index,start,count):
    plan,docs = frozen(folder,index)
    jobs = portion(plan,start,count)
    prepared = []
    for j in jobs:
        name = j['run']+'.json'
        doc = docs[name]
        t = workspace/j['run']
        need(not t.exists(),'existing release')
        subprocess.run(PY+[EVAL/'prepare_eval.py','prepare',workspace,folder/name,key(doc)],
                       check=True,timeout=600)
        prepared.append(inspect(t,doc))
    return dict(index=index,start=start,count=count,jobs=prepared)


def consume(workspace,folder,index,release,approved,destination):
    plan,docs = frozen(folder,index)
    jobs = portion(plan,release['start'],release['count'])
    names = [j['run'] for j in jobs]
    need(len(release['jobs'])==len(jobs) and release['index']==index and
         names==[r['run'] for r in release['jobs']] and set(approved)==set(names)
         and len(set(approved.values()))==len(names) and all(map(s.head.valid_sha,approved.values())),
         'authorization list')
    for name in names:
        need(not os.path.lexists(destination/(name+'.zip')) and
             not os.path.lexists(destination/(name+'.json')),'already archived')
    for j,request in zip(jobs,release['jobs']):
        name=j['run']
        t = workspace/name
        doc = docs[name+'.json']
        pin,grant = request['request'],approved[name]
        eq(inspect(t,doc),request,'unapproved release')
        original = native.evalguard.ARCH/'native-eval-approvals'/(name+'.json')
        native.evalguard.authority(doc,pin,s.load(original,grant),time.time())
        path = destination/(name+'.zip')
        # The native controller owns process deadlines, sibling cancellation and cleanup.
        # Never kill just the supervisor on an outer wall-clock timeout.
        subprocess.run(PY+[t/'pending/source/run.py',pin,grant],check=True)
        subprocess.run(PY+[EVAL/'archive_eval.py',t,pin,grant,path],check=True,timeout=600)
        with zipfile.ZipFile(path) as z:
            raw = z.read('evidence/receipt.json')
        receipt=json.loads(raw,object_pairs_hook=s.head.strict)
        need(s.raw(receipt)==raw and receipt['request']==pin and receipt['approval']==grant and
             receipt['status']=='PASS_NATIVE_EVALUATION' and receipt['evaluation']==key(doc)
             and receipt['run']==name and not receipt['trainingDraws'] and not receipt['updates']
             and not receipt['trainable'] and not list(t.glob('unit-*')),'receipt')
        record = dict(repeat=j['repeat'],series=j['series'],childSlot=j['childSlot'],
                      archive=str(path),sha256=s.sha(path.read_bytes()),receipt=s.sha(raw),
                      request=pin,approval=grant)
        s.head.write(destination/(name+'.json'),record)
        print(name,'PASS',key(record),flush=True)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    for mode in ('stage','consume'):
        q=sub.add_parser(mode)
        q.add_argument('workspace',type=Path)
        q.add_argument('folder',type=Path)
        q.add_argument('index')
        q.add_argument('dest',type=Path)
        if mode=='stage':
            q.add_argument('first',type=int)
            q.add_argument('count',type=int)
        else:
            for k in ('releases','approvals'):
                q.add_argument(k,type=Path)
                q.add_argument(k+'_sha')
    a=p.parse_args()
    w=native.base.boot.root(a.workspace)
    need(a.dest.is_absolute() and a.dest.resolve()==a.dest and
         w not in a.dest.parents and a.dest!=w,'separate destination')
    if a.command=='stage':
        need(not os.path.lexists(a.dest),'existing stage')
        data=stage(w,a.folder,a.index,a.first,a.count)
        s.head.write(a.dest,data)
        print('ready',key(data),flush=True)
    else:
        need(a.dest.is_dir(),'archive destination')
        consume(w,a.folder,a.index,s.load(a.releases,a.releases_sha),
                s.load(a.approvals,a.approvals_sha),a.dest)


if __name__=='__main__':
    main()
