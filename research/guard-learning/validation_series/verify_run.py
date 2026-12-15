"""Reconcile the 100-game trial across approved plans, including rejected windows."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import summary as raw
from summary import require, decode, sha, same, subset

sys.path.insert(0, str(HERE.parent/'scheduler'))
from quarantine import readback

LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
START = 143
LIMIT = 100


def read(path, pin=None):
    require(not path.is_symlink(), 'link instead of evidence')
    data = path.read_bytes()
    require(pin is None or sha(data)==pin, 'digest '+path.name)
    obj = decode(data)
    require(raw.encoded(obj)==data, 'encoding '+path.name)
    return obj


def core(ref):
    return {k:ref[k] for k in ('state','model','cursor','step')}


def check_chain(plans, partial=False, *, initial=None):
    """Use the historical trial by default, or a caller-pinned new 100-game trial."""
    first_id, first_grant, first_state, begin = initial or (raw.PLAN,raw.GRANT,raw.FIRST,START)
    require(plans and plans[0]==first_id and len(set(plans))==len(plans), 'wrong or repeated plan')
    if initial is not None:
        require(all(raw.HASH.fullmatch(v) for v in (first_id,first_grant,first_state))
                and type(begin) is int and begin>=150 and first_id!=raw.PLAN and first_state!=raw.FIRST,
                'invalid new trial anchors')
    seen, normal, discarded, spans = set(), [], [], []
    prior = start = None
    for i, pid in enumerate(plans):
        require(raw.HASH.fullmatch(pid), 'plan id')
        folder = LIB/'scheduler'/pid
        plan = read(folder/'plan.json',pid)
        state = read(folder/'state.json')
        grant = state['grant']
        permit = read(LIB/'scheduler-approvals'/(pid+'.json'),grant)
        subset(permit,'scope',plan=pid,scope='collect-and-update-only')
        if not i:
            require(grant==first_grant and plan['parent']['state']==first_state, 'initial anchors')
            start = prior = plan['parent']
        left = LIMIT-len(seen)
        first = begin+len(seen)//2
        subset(plan,'budget',schema='bounded-resident/1',maxGames=left,maxUpdates=left//2,
               firstBatch=first,pairBatches=left//2,batches=(left+3)//4,scenario=27255,
               retries=0,promotion=False,deployment=False,parent=prior)
        require(left>0 and state['id']==pid and state['phase'] in ('FAILED','COMPLETE'), 'unsettled plan')
        require(not spans or state['started']>=spans[-1]['end'], 'plans overlap')
        rows = state['history']
        segment = raw.Segment(prior['state'],first,last_batch=begin+LIMIT//2-1,
                              cursor=prior['cursor'],step=prior['step'],plan=pid,grant=grant) if i or initial is not None else None
        packs = [LIB/row['archive']['file'] for row in rows]
        require(all(p.parent==LIB and not p.is_symlink() for p in packs), 'archive paths')
        report = raw.audit(packs,expect_waves=len(rows),segment=segment) if rows else None
        for j, row in enumerate(rows):
            wave = report['waves'][j]
            a = report['archives'][j]
            child = row['child']
            require(Path(child['file']).name==child['file'], 'publication path')
            published = read(LIB/child['file'], child['pin'])
            pack = dict(file=a['name'],sha256=a['sha256'])
            subset(published,'publication',schema='resident-finished/1',previous=prior,
                   head=core(child),receipt=a['receipt'],archive=pack,status='PASS',
                   lastBatch=wave['batches'][-1]['number'],authorization=wave['authorization'])
            same(wave['batches'][0]['parent'],core(prior),'first parent')
            same(wave['batches'][-1]['child'],core(child),'last child')
            slots = [s for b in wave['batches'] for s in b['slots']]
            subset(row,'dispatch history',outcomes=[s['reward'] for s in slots],
                   previous=prior['state'],start=prior['cursor'],archive=pack,status='PASS',
                   pairs=len(wave['batches']),**{k:wave['totals'][k] for k in
                                               ('draws','retired','multi','valid','frames')})
            require(child['receipt']==a['receipt'], 'receipt')
            seen.update(s['game'] for s in slots)
            normal.extend(wave['batches'])
            prior = child
        same(state['parent'],prior,'last published parent')
        spans.append(dict(plan=pid,grant=grant,phase=state['phase'],begin=state['started'],end=state['changed'],
                          signedSeconds=sum(r['ended']-r['began'] for r in rows),
                          signed=report['totals']['games'] if rows else 0,
                          archives=report['archives'] if rows else []))
        if state['phase']=='FAILED':
            job = folder/('batch-%05d'%(len(rows)+1))
            stop = read(job/'quarantined.json')
            subset(stop,'quarantine',status='QUARANTINED',updates=0,accepted=0,authorized=False,
                   previous=prior,authorization=dict(plan=pid,grant=grant,firstBatch=first+2*len(rows),
                                                     wave=len(rows)+1))
            same(stop['fence'],read(job/'rejected-fence.json'),'retired fence')
            require(stop['attempted']==len(stop['slots']) and stop['attempted'] in (2,4),'missing attempts')
            last = first+2*len(rows)+stop['attempted']//2-1
            name = 'resident-retired-%04d-%s.json'%(last,pid[:16])
            ref = read(LIB/name)
            head = dict(core(prior),state=stop['state'],cursor=stop['next'])
            subset(ref,'retirement',schema='resident-retired/1',head=head,previous=prior,
                   lastBatch=last,receipt=raw.key(stop))
            pack = ref['archive']
            require(Path(pack['file']).name==pack['file'], 'quarantine path')
            same(stop,readback(LIB/pack['file'],pack['sha256']),'negative evidence')
            seen.update(s['game'] for s in stop['slots'])
            require(stop['remaining']==LIMIT-len(seen),'remaining budget')
            discarded.append(stop)
            spans[-1]['rejected'] = dict(archive=pack,attempts=stop['attempted'],
                                         provisional=stop.get('provisional',{}).get('discarded'))
            prior = dict(head,file=name,pin=raw.key(ref),receipt=ref['receipt'])
        else:
            require(state['pending'] is None and len(rows)==plan['batches'] and i==len(plans)-1,'early stop')
    batches = [s for b in normal for s in b['slots']]
    accepted = len(batches)
    rejected = sum(d['attempted'] for d in discarded)
    require(accepted+rejected==len(seen)<=LIMIT,'duplicate or extra game')
    require(partial or len(seen)==LIMIT,'incomplete test')
    require(prior['step']==start['step']+len(normal) and accepted==2*len(normal),'step count')
    # Each accepted segment is contiguous within itself. Include the skipped spans separately.
    draws = sum(b['draws'] for b in normal)
    skipped = sum(b['retired'] for b in normal)
    lost = sum(len(d['used']) for d in discarded)
    unused = sum(len(d['skipped']) for d in discarded)
    require(start['cursor']+draws+skipped+lost+unused==prior['cursor'],'cursor conservation')
    active = sum(s['end']-s['begin'] for s in spans)
    elapsed = spans[-1]['end']-spans[0]['begin']
    signed = sum(s['signedSeconds'] for s in spans)
    wins = sum(s['reward']==1 for s in batches)
    return dict(status='MATCH' if len(seen)==LIMIT else 'PREFIX',attempted=len(seen),accepted=accepted,
                rejected=rejected,updates=len(normal),discardedUpdates=sum('provisional' in d for d in discarded),
                first=start,final=prior,wins=wins,losses=accepted-wins,frames=sum(s['frames'] for s in batches),
                draws=draws,retired=skipped,rejectedDraws=lost,rejectedRetired=unused,
                decisions=sum(b['multi'] for b in normal),valid=sum(s['valid'] for s in batches),
                issued=sum(s['freshIssued'] for s in batches),feedback=sum(s['freshFeedback'] for s in batches),
                maxWeightError=max(b['maxWeightError'] for b in normal),
                maxGradientError=max(b['maxGradientError'] for b in normal),
                elapsed=elapsed,active=active,signed=signed,acceptedPerActiveHour=accepted*3600/active,
                segments=spans)


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('plans',nargs='+')
    ap.add_argument('--prefix',action='store_true',help='check a closed prefix without claiming completion')
    ap.add_argument('--initial',nargs=4,metavar=('PLAN','GRANT','STATE','FIRST_BATCH'),
                    help='independent anchors for another bounded 100-game trial')
    args = ap.parse_args()
    initial=(*args.initial[:3],int(args.initial[3])) if args.initial is not None else None
    sys.stdout.buffer.write(raw.encoded(check_chain(args.plans,args.prefix,initial=initial)))
