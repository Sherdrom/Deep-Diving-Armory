"""Second reader. Check proposed resumptions from the actual predecessor and successor timelines."""
import json
import math
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/'intent_stability'
sys.path.insert(0,str(BASE))
from audit import dump, require, TRACE
import switches

DESIGN=sha256((HERE/'PLAN.md').read_bytes()).hexdigest()
RUNS={'iplcff7108559f6':'a','ipl67c9cea5d59f':'b'}


def adaptation():
    """Keep the pinned alternative math and ticket lineage, with both policies under protection."""
    src=(BASE/'audit.py').read_bytes()
    require(sha256(src).hexdigest()=='a24310a864d9ceae264aed04cc0a0c9b51e922c248ed6e0d0faf17acb2c18f7c'
            and sha256((BASE/'switches.py').read_bytes()).hexdigest()==
            '6852874afe5f353a5749ed257bbe7d02c65a5c2cb88f9384515f84fe6c394598','changed reader')
    text=src.decode().split('def audit(index,')[0]
    for old,new in [
        ('patrol-intent-stability/1','patrol-intent-resume/1'),
        ('patrol-stability-audit/1','patrol-resume-audit/1'),
        ('mode in ("guarded","open")','mode in ("single","resume")'),
        ("mode=='guarded' and suggested and protected","suggested and protected"),
        ("mode = 'guarded' if slot==active else 'open'", "mode = 'resume' if slot==active else 'single'"),
        ("mode=='guarded' and p['close']", "mode in ('single','resume') and p['close']"),
        ("(mode=='open' or not q['protectedRank'])","not q['protectedRank']")]:
        require(text.count(old)==1,'wrong reader anchor')
        text=text.replace(old,new)
    d=dict(__file__=str(BASE/'audit.py'),__name__='resume_trace')
    exec(compile(text,d['__file__'],'exec'),d)
    return SimpleNamespace(**d)


def check_game(g, runtime, events, rows, results):
    game=g['game']
    run=[(n,x) for n,x in enumerate(runtime,1) if x['episode']==game]
    def channel(name):
        return [(n,x['data']) for n,x in run if x['channel']==name]
    def keyed(channel_name, field='actor'):
        return TRACE.index_unique(channel(channel_name), lambda p:(p[1][field],p[1]['seq']))
    actions=keyed('actions')
    starts=keyed('execution','seat')
    changes=keyed('switches')
    motions=TRACE.index_unique(((n,e) for n,e in enumerate(events,1) if e['game']==game and
                                e['kind']=='life_motion'), lambda p:p[1]['tick'])
    replies=TRACE.index_unique(((n,d['previous']) for n,d in channel('before') if d['previous']),
                               lambda p:(p[1]['actor'],p[1]['seq']))
    calls=TRACE.index_unique(enumerate(rows,1),lambda p:(p[1]['seat'],p[1]['call']))
    require(set(actions)==set(starts),'unmatched start')
    details=[]
    for (seat,seq),(sw,s) in changes.items():
        if s['next']!='Listen':
            continue
        end,old=actions[seat,seq]
        nxt=switches.next_request(g,run,calls,end,old)
        if not nxt:
            continue
        r=rows[nxt['row']-1]
        if r['pauseAt'] is None:
            continue
        kept=g['mode']=='resume'
        require(sw+1==end and r['rankSeq']==seq and old['issued'] is not None and
                old['issued']<old['end']==s['frame']==r['pauseAt'] and not s['safety']
                and old['reason']=='policy_change' and old['outcome']=='interrupted'
                and old['roomChanges']==old['unreachable']==0 and old['openPath']>0
                and old['origin']==old['lastRoom']==r['origin']!=old['target']==r['rankGoal']
                and old['target'] in old['legal'] and old['start']==r['rankFrame']
                and r['frame']-old['start']<360 and 0<nxt['afterFrames']<=60,'unsupported restoration')
        require(r['restored'] is kept and not r['eligible'] and not r['applied'] and
                r['ranked'] is not kept and
                ((kept and nxt['branch']=='cache' and not nxt['changed'] and nxt['rank'] is None) or
                 (not kept and nxt['branch']=='no_goal' and nxt['priorInLegal'])), 'wrong return')
        item=dict(seat=seat,seq=seq,goal=old['target'],switch=sw,closed=end,kept=kept,request=nxt,
                  replacement=None)
        details.append(item)
        key=seat,seq+1
        if key not in starts or runtime[starts[key][0]-1]['frame']!=r['frame']:
            continue
        start,ex=starts[key]
        final,a=actions[key]
        require((ex['legal'] is None)==kept and a['target']==ex['goal']==r['goal']
                and end<nxt['enter']<start<final and a['start']==r['frame'],'wrong execution')
        callback=[n for n,d in channel('callback') if (d['seat'],d['seq'])==key
                  and start<n<final and d['goal']==a['target']]
        require(bool(callback)==(a['issued'] is not None) and len(callback)==a['requests'],
                'unconfirmed dispatch')
        delivered=replies.get(key)
        require(not delivered or (delivered[0]>final and delivered[1]==a),'wrong receipt')
        def pos(t):
            return next((p for p in motions[t][1]['data']['positions'] if p['id']==r['actor']),None)
        move=None
        if callback and a['end']>a['issued']:
            before=pos(a['issued']-1)
            for t in range(a['issued']+1,a['end']+1):
                at=pos(t)
                if before and at and math.hypot(before['x']-at['x'],before['y']-at['y'])>1:
                    move=dict(frame=t, event=motions[t][0])
                    break
        if a['outcome']=='completed':
            require(a['reason']=='entered' and pos(a['end'])['hull']==a['target'],'arrival')
        item['replacement']=dict(start=start,firstCallback=callback[0] if callback else None,
                                 callbacks=len(callback),move=move,close=final,reason=a['reason'],
                                 end=a['end'],issued=a['issued'],receipt=delivered[0] if delivered else None)
    require(sorted(x['request']['row'] for x in details)==
            [i for i,r in enumerate(rows,1) if r['pauseAt'] is not None],'missing Listen evidence')
    require(all(r['restored'] is (r['pauseAt'] is not None and g['mode']=='resume') for r in rows),
            'unmarked restoration')
    require(results==dict(qualified=len(details),restored=sum(x['kept'] for x in details)),
            'counter mismatch')
    g['pauses']=details
    g['turnover']=switches.attribute(g,runtime,rows)['turnover']
    require(not any(x.get('nextGate') for x in g['choices']),'chained reassignment')


def counts(games):
    trace=adaptation()
    out=trace.metrics(games)
    changes=[t for g in games for t in g['turnover']]
    opportunities=[x for g in games for x in g['pauses']]
    follow=[p['replacement'] for p in opportunities if p['replacement']]
    relevant=[p for p in follow if p['issued'] is not None]
    out.update(qualified=len(opportunities),restored=sum(p['kept'] for p in opportunities),
               changedOnReturn=sum(p['request']['changed'] is True for p in opportunities),
               dispatchedOnReturn=len(relevant),motionOnReturn=sum(bool(p['move']) for p in relevant),
               deliveredOnReturn=sum(bool(p['receipt']) for p in relevant),
               endedOnReturn=trace.counts(p['reason'] for p in relevant),
               turnover=len(changes),quick=sum(t['issuedGap']<=60 for t in changes),
               byCause=trace.counts(t['engine'] or t['cause'] for t in changes))
    return out


def window(archive, pin, run):
    slot=RUNS[run]
    data=adaptation().reader([27255,27262],DESIGN).archive(archive,pin,slot)
    require(data['run']==run,'wrong window')
    with ZipFile(archive) as z:
        receipt=json.loads(z.read('evidence/receipt.json'))
        for g in data['games']:
            base='evidence/run/output/'+g['slot']+'/capture/'
            def records(name):
                return list(map(json.loads,z.read(base+name+'.jsonl').splitlines()))
            signed=receipt['arms'][g['slot']]['rounds'][g['index']]['intent']
            check_game(g,records('runtime'),records('events'),records('intent'+str(g['index'])),
                       signed['pauses'])
    return data


def summary(windows):
    require([w['run'] for w in windows]==list(RUNS) and
            len(set(w['sha256'] for w in windows))==2,'incomplete crossover')
    games=[g for w in windows for g in w['games']]
    stats={mode:counts([g for g in games if g['mode']==mode]) for mode in ('single','resume')}
    activated=bool(stats['resume']['motionOnReturn'] and stats['single']['qualified'])
    return dict(schema='listen-crossover/1',plan=DESIGN,windows=windows,counts=stats,
                engineRandomnessLocked=False,production=False,training=False,
                status='ACTIVATED' if activated else 'NO_EXPOSURE')


if __name__=='__main__':
    if sys.argv[1]=='pair':
        path=Path(sys.argv[2])
        doc=summary([window(path/('patrol-resume-'+run+'.zip'),pin,run)
                     for run,pin in zip(RUNS,sys.argv[3:])])
    else:
        run,archive,pin=sys.argv[1:]
        doc=window(Path(archive),pin,run)
    sys.stdout.buffer.write(dump(doc))
