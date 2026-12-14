"""Extracted delivery only. Recreate the proposal, then independently count evidence in the raw lines."""
import sys
import os
from pathlib import Path


def guard(event,args):
    if event.startswith(('ctypes.','subprocess.','socket.','os.exec','os.spawn','os.posix_spawn')) or event in (
        'os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
    ) or event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
        raise PermissionError('offline read only')


sys.addaudithook(guard)
sys.path.insert(0,str(Path(__file__).resolve().parent))
from check134 import HERE,load,pin,enc,need,bundle,MODES
import json


def review(d):
    receipt=bundle(d,True)
    expected=load(d/'receipt.json')
    need(receipt==expected and receipt['native']==0 and not receipt['authorized'],'receipt')
    root=load(d/'coverage.json')
    need(len({(x['image']['name'],x['root']['owner'],x['root']['field']) for x in root})==53 and
         sum(x['site'] is not None for x in root)==34 and sum(x['root']['basis']=='no-cctor' for x in root)==19
         and all(x['witness']==x['context']==x['instance']==None and x['round']==0 for x in root),'no real reads')
    pe=load(d/'build.json')['fixture']
    summary=load(d/'observations.json')['cases']
    for name in MODES:
        lines=[json.loads(line) for line in (d/(name+'.jsonl')).read_bytes().splitlines()]
        clear,begin,trace,end,finish=[e['data'] for e in lines]
        alive=name!='empty'
        need(begin['alive']==trace['alive']==clear['old']==[False,alive]+[False]*4 and
             trace['after']==[False,name in ('strong','shadow','stale')]+[False]*4 and
             finish=={'released':not alive} and end['episode']=='fixture-'+name and end['cursor']==0 and
             not summary[name]['canReuse'],'start and end')
        fs=trace['ledger']['fields']
        for j,(owner,field) in enumerate([('Store','Anchor'),('Store','Sleeping'),('Plain','Slot')]):
            row=fs[j]
            need(row['token']==pe['fields'][owner][field]['token'] and row['module']==pe['mvid']
                 and row['context']==row['root']['instance']==1 and row['root']['owner']==owner
                 and row['root']['field']==field and (row['witness'] is not None)==
                 (j==0 and name in ('strong','cut','empty')),'module and use')
        if not alive:
            need(trace['trace'] is None,'unneeded diagnostic')
            continue
        search,=trace['trace']['searches']
        costs=search['stats']['byRoot']
        hit=name in ('strong','cut')
        need([x['reads'] for x in costs]==[3 if hit else 0,0,1] and
             [x['nodes'] for x in costs]==[3 if hit else 0,0,0] and
             all(x['pending']==0 for x in costs),'independent costs')
        raw=trace['trace']['proofs']
        need(len(raw)==int(hit) and summary[name]['pathConfirmed']==(name=='strong'),'hit count')
        if hit:
            p,=raw
            need(p['root']==fs[0]['root'] and p['target']==1 and
                 [e['field'] for e in p['edges']]==['Anchor','link',None] and
                 p['replay']==(['same-reference']*3 if name=='strong' else []) and
                 p['confirmed']==(name=='strong'),'three edges')
    return receipt


if __name__=='__main__':
    sys.stdout.buffer.write(enc(review(HERE.parent)))
