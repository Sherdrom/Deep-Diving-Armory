"""Read-only native contract. Can be staged as spec122.py for the next private build.
There is no approval, signer, launcher, or path from the fixture schedule to a native release.
"""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
if __name__=='__main__':
    sys.path[:0]=[str(HERE),str(Path(sys.argv[1]).resolve()/'source')]
from contract import *
from boundary import LIMITS, jobs, review

DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
BASE='065928e86c2fbf41a050f2e513299a1249bcaf20f079789099c8b326ef2abf1a'
TEMPLATE='5d7527edbf33652e9be85d2bcd62c9087d18746fa2b86665793b48809b59e6be'
PROPOSAL='04e1e1bed939f10483e5f52ef4a1203057d2c2314d8c1d66e135c281cd7df3d7'
# Independent future release: (proposal, plan, deployment, permit, freeze, native image).
REVIEWED=frozenset()


def draft(root):
    from make import plan
    h=root/'history'
    need(pin(h/'plan.json')==BASE and pin(h/'jobs.json')==TEMPLATE and
         pin(root/'proposed.json')==PROPOSAL and pin(root/'source/route-v6.json')==WEIGHTS,'draft inputs')
    o=read(root/'proposed.json')
    base=read(h/'plan.json')
    job=read(h/'jobs.json')[0]
    processes=[]
    for label,count in [('coldA',1),('coldB',1),('warm',2)]:
        p=plan(base,label,count,False)
        assignment=[dict(job,episode=s) for s in jobs(p)]
        processes.append(dict(label=label,plan=key(p),jobs=key(assignment),deploy=assignment))
    need(o==dict(schema='unapproved-comparison/130',approved=[],training=False,
        processes=[plan(base,x,n,False) for x,n in [('coldA',1),('coldB',1),('warm',2)]]),'proposal mutation')
    return dict(proposal=PROPOSAL,limits=LIMITS,processes=processes,authorized=False,updates=0,
                arm='N',parallel=1,engineStarts=0,requiredApprovals=3,retries=0)


def check(p,test):
    need(not test,'native only')
    assignment=draft(p)
    o=read(p/'plan.json')
    grant=read(p/'permit.json')
    j=read(p/'jobs.json')
    meta=read(p/'manifest.json')
    selected,=[x for x in assignment['processes'] if x['plan']==pin(p/'plan.json')]
    need(meta['plan']==selected['plan'] and pin(p/'jobs.json')==selected['jobs'] and j==selected['deploy'] and
         grant['plan']==meta['plan'] and grant['jobs']==key(j) and grant['jobDigests']==list(map(key,o['jobs']))
         and grant['model'] is None and grant['training'] is False and grant['updates']==grant['retries']==0
         and grant['engineStarts']==1 and grant['maxGames']==len(jobs(o)),'native binding')
    need((PROPOSAL,key(o),key(j),pin(p/'permit.json'),pin(p/'freeze.json'),meta['entry']) in REVIEWED,
         'no independent native approval')
    return o,grant,j


def checkpoint(p,prior,complete,live):
    """Called while the owner is held at the barrier. No token is sent by this function.
    live() is the supervising host's fresh, logged, owned gate.send sample.
    """
    o,_,deploy=check(p,False)
    meta=read(p/'manifest.json')
    n=len(prior)+(0 if complete else 1)
    need(1<=n<=len(deploy) and (not complete or n==len(deploy)),'process finished')
    records,ev=review(p,meta,n,complete,False)
    need(records[:len(prior)]==prior and all(not x['guard']['fault'] for x in records),'dirty boundary')
    for i,part in enumerate(x for x in ev if x['kind']=='loaded'):
        need(not any(part['data']['old']) and len(part['data']['old'])==i*6,'old world')
    for x in ev:
        if x['kind']=='life_endpoint':need(0<x['data']['load']<=LIMITS['load'],'late setup')
        if x['kind']=='retention':
            proof=x['data']['proof']['instances']
            for owner in ('Barotrauma.GameMain','DDA.EnemyAI.GuardSystem','DDA.EnemyAI.PatrolBridge'):
                hits=[q for q in proof if q['live'] and owner in q['active']]
                need(len(hits)==1 and hits[0]['mvid'] and hits[0]['context']>=0,'actual instance')
    row=live()
    need(row['pid']==meta['pid'] and row['identity']['birth']==meta['birth'] and row['identity']['parent']==meta['parent']
         and row['identity']['exe']==meta['image'] and row['identity']['code']==row['identity']['ip']==row['identity']['children']==0
         and row['site']=='gate.send' and not row['hits'] and row['level'] in (1,2) and
         row['disk']>=LIMITS['disk'] and row['physical']>=LIMITS['physical'] and 0<row['rss']<=LIMITS['rss'],'admission')
    return records,key(row)


def historical(a):
    """Read only the old captures. No conversion to a new-format gate or replay of a world."""
    # Same exports as the future native spec122.py overlay, in a dedicated read-only CLI process.
    sys.modules['spec122']=sys.modules[__name__]
    import audit122
    import verify115
    import decode
    from boundary import feedback
    from journal import rows,guard
    sys.addaudithook(guard)
    d=a/'native/batch'
    need(pin(a/'receipt.json')=='f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa'
         and pin(a/'native/plan.json')==BASE and pin(a/'native/jobs.json')==TEMPLATE,'old identity')
    old=read(a/'receipt.json')
    o=read(a/'native/plan.json')
    deploy=read(a/'native/jobs.json')
    ev=rows(d/'events.jsonl')
    log=rows(d/'runtime.jsonl')
    exe=read(d/'intent.json')['exe']
    first=[i for i,x in enumerate(ev) if x['kind']=='binding']
    last=[i+1 for i,x in enumerate(ev) if x['kind']=='round_end']
    stops=[i+1 for i,x in enumerate(log) if x['channel']=='positions']
    need(len(first)==len(last)==len(stops)==2 and stops[-1]==len(log),'historical shape')
    result=[]
    for i,j in enumerate(o['jobs']):
        part=ev[first[i]:last[i]]
        raw=log[0 if not i else stops[i-1]:stops[i]]
        record=decode.analyze(a,part,raw,o,j,deploy[i],read(a/'native/permit.json'),False,exe,ev[:first[0]])
        feedback(record,j['episode'])
        prior=old['episodes'][i]
        full=read(d/('round'+str(i+1)+'.json'))
        need(key(full)==prior['record'] and all(encode(record[k])==encode(full[k]) for k in record if k!='clocks')
             and record['clocks']['random']==prior['timings']['random'],'original episode')
        need(decode.one(part,'clear')['old']==prior['weak'] and any(prior['weak']),'historical survivors')
        result.append(dict(index=i,tick=record['verdict']['ticks'],new=record['stats']['new'],
                           live=sum(prior['weak']),record=key(full),random=record['clocks']['random']))
    return dict(source=pin(a/'receipt.json'),status=old['status'],episodes=result,resigned=False,eligible=False)


if __name__=='__main__':
    if len(sys.argv)==2:out=draft(Path(sys.argv[1]))
    else:
        need(len(sys.argv)==4 and sys.argv[2]=='--historical','read only arguments')
        out=historical(Path(sys.argv[3]))
    sys.stdout.buffer.write(encode(out))
