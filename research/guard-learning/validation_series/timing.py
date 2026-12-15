"""Account for elapsed time once even when two native workers play simultaneously."""
import argparse
import json
import math
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from summary import HASH, decode, encoded, file_hash, require, sha, subset
from verify_run import LIB, read


def timeline(begin, end, lanes):
    """Union of simulation intervals. Other phases can overlap the sole active worker."""
    require(all(type(t) in (int,float) and math.isfinite(t) for t in (begin,end))
            and 0<=begin<end, 'window clock')
    require(len(lanes)==2 and all(len(v)==2 for v in lanes), 'two pairs')
    for pair in lanes:
        last = begin
        for bind, play, stop in pair:
            require(all(type(t) in (int,float) and math.isfinite(t) for t in (bind,play,stop))
                    and last<=bind<play<stop<=end,'worker times')
            last=stop
    first,second=zip(*lanes)
    require(max(s[2] for s in first)<=min(s[0] for s in second), 'second pair before update')
    out={}
    last=begin
    for name,batch in zip(('first','second'),(first,second)):
        binding=min(s[0] for s in batch)
        low,hi=sorted(s[1] for s in batch)
        early,late=sorted(s[2] for s in batch)
        together=max(0.,early-hi)
        out[name+'Bind']=binding-last
        out[name+'Setup']=low-binding
        out[name+'Both']=together
        out[name+'Solo']=sum(t-p for _,p,t in batch)-2*together
        out[name+'Between']=max(0.,hi-early)
        last=late
    out['afterFinal']=end-last
    require(abs(math.fsum(out.values())-(end-begin))<1e-6, 'window length')
    return out


def pair_times(players):
    """Elapsed cleanup and wait intervals per process. They overlap the other lane."""
    names = ('life_endpoint','script_close','script_unloaded','retention','round_end','ack')
    require(set(players)=={'a','b'}, 'worker pair')
    details,stamps={},{}
    for slot,(events,proof,release) in players.items():
        require([e['kind'] for e in events]==list(names)*2, 'boundary sequence')
        clock=[e['mono'] for e in events]
        require(all(type(t) in (float,int) and math.isfinite(t) for t in clock)
                and clock==sorted(clock), 'boundary clock')
        terminal,closing,unloaded,ready,offer,ack=clock[:6]
        require(ready<=proof['at']<=offer<=release['begin']<=release['sent']<=ack and
                release['sent']-release['begin']<24 and 0<=events[5]['data']['seconds']<25,
                'gate timing')
        stamps[slot]=ready
        details[slot]=dict(cleanup=ready-terminal,unload=unloaded-closing,wait=offer-ready,
                           approval=ack-offer,secondCleanup=clock[9]-clock[6],
                           secondUnload=clock[8]-clock[7],secondApproval=clock[11]-clock[10])
    early,late=sorted(stamps.values())
    for _,proof,_ in players.values():
        require({k:v['ready'] for k,v in proof['workers'].items()}==stamps
                and late<=proof['at']<early+120, 'cleanup overlap')
    return dict(skew=late-early,slots=details)


def wave(entry, ref, boundaries=None):
    path=LIB/entry['archive']['file']
    require(path.parent==LIB and not path.is_symlink() and path.name==ref['name'], 'archive path')
    with path.open('rb') as f:
        require(file_hash(f)==entry['archive']['sha256']==ref['sha256'],'archive digest')
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            def get(name, pin=None):
                data=z.read('evidence/'+name+'.json')
                require(pin is None or sha(data)==pin, name)
                return json.loads(data)
            receipt=get('receipt',ref['receipt'])
            window=get('run/window')
            request=get('run/pending/request',window['request'])
            signed=get('run/wave-a-b/signed')
            summary=get('run/summary',window['summary'])
            subset(summary,'window',status='PASS',jobs=4,request=window['request'])
            require(encoded(summary)==encoded(receipt['engine']) and signed['overlap']==summary['trial']['overlap']
                    and receipt['request']==window['request'] and entry['child']['receipt']==ref['receipt'],
                    'receipt')
            lanes=[]
            sync='projected/PairGate.cs' in request['files']
            players={}
            for index,slot in enumerate('ab'):
                member=signed['members'][index]
                keep=('binding','stage','life_endpoint')
                with z.open('evidence/run/output/'+slot+'/capture/events.jsonl') as lines:
                    selected=[e for e in map(json.loads,lines) if e['kind'] in keep+
                              ('script_close','script_unloaded','retention','round_end','ack')]
                tape=[e for e in selected if e['kind'] in keep]
                if sync:
                    items=[e for e in selected if e['kind'] not in ('binding','stage')]
                    require(len(items)==12 and all(e['pid']==member['pid']
                            and e['game']==member['stage'][n//6]['key'] for n,e in enumerate(items)),
                            'cleanup identity')
                    d='run/output/'+slot+'/'
                    players[slot]=(items,get(d+'clear-join'),get(d+'release0'))
                require([e['kind'] for e in tape]==['binding','stage','life_endpoint']*2 and
                        member['pid']==summary['workers'][index] and
                        [e['game'] for e in tape]==[s['key'] for s in member['stage'] for _ in range(3)]
                        and all(e['pid']==member['pid'] for e in tape), 'stage identity')
                clocks=[[e['mono'] for e in tape[i:i+3]] for i in (0,3)]
                require(len(member['stage'])==2 and encoded([c[1:] for c in clocks])==encoded(member['intervals']) and
                        all(abs(stop-play-meta['advance'])<1e-4
                            for (_,play,stop),meta in zip(clocks,member['stage'])), 'advance')
                lanes.append(clocks)
            if sync:
                detail=pair_times(players)
                if boundaries is not None:
                    boundaries.append(detail)
    out=timeline(window['begin'],window['end'],lanes)
    require(abs(out['firstBoth']+out['secondBoth']-signed['overlap'])<1e-6,'play overlap')
    require(window['begin']<=signed['begin']<signed['end']<=window['end'] and
            entry['began']<=entry['prepared']<=entry['sealed']<=entry['ended'], 'dispatch clock')
    out['build']=request['buildSeconds']
    out['otherBeforeSeal']=entry['sealed']-entry['began']-out['build']-(window['end']-window['begin'])
    out['verificationAndPublish']=entry['ended']-entry['sealed']
    require(min(out.values())>=0 and abs(math.fsum(out.values())-entry['ended']+entry['began'])<1e-5,
            'inconsistent clocks')
    return out


def review(plan, grant, audit):
    """audit is the independently computed validation_series/summary.py report."""
    require(HASH.fullmatch(plan) and HASH.fullmatch(grant),'pin')
    root=LIB/'scheduler'/plan
    cfg=read(root/'plan.json',plan)
    state=read(root/'state.json')
    subset(state,'unfinished',phase='COMPLETE',id=plan,grant=grant,pending=None)
    require(state.get('error') is None, 'failed dispatch')
    subset(read(LIB/'scheduler-approvals'/(plan+'.json'),grant),'grant',
           plan=plan,scope='collect-and-update-only')
    subset(audit,'prior audit', status='MATCH',waveCount=cfg['batches'])
    subset(audit['segment'],'audit scope',planPinned=True,grantPinned=True,firstWave=1,
           firstBatch=cfg['firstBatch'],lastBatch=cfg['firstBatch']+cfg['maxUpdates']-1)
    require(2*cfg['batches']==cfg['maxUpdates'], 'pair count')
    history=state['history']
    require(len(history)==len(audit['archives'])==cfg['batches'] and
            4*len(history)==cfg['maxGames']==audit['totals']['games'], 'window count')
    prior=state['started']
    records,joins=[],[]
    for entry,ref in zip(history,audit['archives']):
        require(entry['began']>=prior and entry['status']=='PASS','window order')
        records.append(wave(entry,ref,joins))
        prior=entry['ended']
    elapsed=state['changed']-state['started']
    total={k:math.fsum(r[k] for r in records) for k in records[0]}
    total['outsideWaves']=elapsed-math.fsum(total.values())
    require(prior<=state['changed'] and total['outsideWaves']>=-1e-6, 'elapsed')
    both=total['firstBoth']+total['secondBoth']
    solo=total['firstSolo']+total['secondSolo']
    report=dict(schema='resident-wall/1',plan=plan,grant=grant,seconds=elapsed,stages=total,
                waves=records,anyPlay=solo+both,bothPlay=both,neitherPlay=elapsed-solo-both,
                games=cfg['maxGames'],perHour=3600*cfg['maxGames']/elapsed)
    if joins:
        require(len(joins)==len(records),'mixed synchronization')
        report['pairTiming']=joins
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('plan')
    p.add_argument('grant')
    p.add_argument('audit',type=Path)
    p.add_argument('audit_sha256')
    a=p.parse_args()
    require(not a.audit.is_symlink(), 'summary link')
    data=a.audit.read_bytes()
    require(sha(data)==a.audit_sha256, 'summary digest')
    report=decode(data)
    require(data==(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+'\n').encode(),
            'summary encoding')
    sys.stdout.buffer.write(encoded(review(a.plan,a.grant,report)))
