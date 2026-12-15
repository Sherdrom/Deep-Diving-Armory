"""Supplement hotcheck's independent raw replay with four complete per-PID timelines."""
from pathlib import Path
from controller import read, require
import lease


def timeline(p, events, decisions):
    observed = read(p/'observed.json')
    result = read(p/'result.json')
    require(len(decisions) == 4 and all(x['mono'] <= y['mono'] for x,y in zip(events,events[1:])),
            'clock discontinuity')
    prior = observed['started']
    games = []
    for i,d in enumerate(decisions):
        tail = 'between' if i < 3 else 'final'
        series = ('binding','load','loaded','stage','life_endpoint','before_clear','clear','retention',
                  'round_end','ack',tail+'_check',tail)
        entries = [(n,e) for n,e in enumerate(events,1) if e['game']==d['job'] and e['kind'] in series]
        require(tuple(e['kind'] for n,e in entries)==series, 'missing phase')
        ts = {e['kind']:e['mono'] for n,e in entries}
        def span(a,b):
            return ts[b]-ts[a]
        offer = read(p/f'release{i}.json')
        require(prior <= ts['binding'] and ts['round_end'] <= offer['begin'] <= offer['sent'] <= ts['ack']
                and ts[tail] <= observed['reapedAt'], 'release timing')
        rss = [x['rss'] for x in observed['samples'] if ts['binding'] <= x['at'] <= ts[tail]]
        guard = d['guard']
        require(not guard['fault'] and guard['liveCount']==d['retained']==d['deferred']['after']==0
                and len(d['cohorts'])==11*(i+1) and not any(c['alive'] for c in d['cohorts']),
                'residual')
        games.append(dict(game=d['job'], index=i, step=219+i, frames=d['firstEndpoint'],
                    lines={e['kind']:n for n,e in entries}, mono=ts, toBinding=ts['binding']-prior,
                    setup=span('binding','stage'), mapLoad=span('load','loaded'),
                    advance=span('stage','life_endpoint'), unloadAndGC=span('life_endpoint','clear'),
                    diagnosis=span('clear','retention'), pairWait=span('retention','round_end'),
                    gate=span('round_end','ack'), postGate=span('ack',tail), throughBoundary=ts[tail]-prior,
                    managedHeap=guard['heap'], postGcRSS=guard['rss'], sampledPeak=max(rss, default=None),
                    retired=d['deferred']['stopped'], samples=len(rss), new=d['stats']['new']))
        prior = ts[tail]
    finish = read(p/'finish.json')['at']
    return dict(pid=result['pid'], slot=p.name, games=games, preparation=result['preparation'],
                peak=result['resources']['peak'], preBind=games[0]['toBinding'],
                exit=observed['reapedAt']-prior, cleanup=finish-observed['reapedAt'],
                total=finish-observed['began'])


def verify(t,v,pin,approval,rows,state,folder):
    claim = lease.validate_claim(t,v,pin,approval)
    # Verify the exact external digest without archiving the capability.
    approved = dict(schema='long-wave-approval/1', request=pin, study=v['study'],
                    run=Path(v['root']).name, parent=v['parent'], fork=v['fork'],
                    engineStarts=2, cap=4, games=8, delay=4, retries=0, privateUpdates=4,
                    officialUpdates=0, training=False, expires=claim['expires'])
    lease.check_grant(approved, v, pin, approval)
    clock = read(t/'window.json')
    done = read(t/'complete.json')
    require(done['claim']==lease.key(claim) and done['window']==lease.key(clock)
            and done['begin'] <= done['consumed'] <= clock['begin'] < clock['end'] <= done['end']
            and state['history'][-1]['ended'] <= done['at'] < claim['expires'], 'completion')
    workers = []
    for name in ('a','b'):
        p = t/'output'/name
        for pattern,template in [('packet*.json','packet{}.json'),('clear-join*.json','clear-join{}.json'),
                                 ('release*.json','release{}.json'),('gate*.ready','gate{}.ready')]:
            require({x.name for x in p.glob(pattern)}=={template.format(i) for i in range(4)}, 'extra message')
        workers.append(timeline(p,rows(p/'capture/events.jsonl'),read(p/'result.json')['decisions']))
    pairs = []
    for i,row in enumerate(state['history']):
        job = folder/('batch-%05d' % (i+1))
        w = read(job/'window.json',row['window'])
        require(read(job/'reserved.json')==lease.reservation(pin,w) and
                read(job/'consumed.json')==dict(window=row['window'],inputs=row['inputs']), 'pair receipt')
        a,b = [x['games'][i]['mono'] for x in workers]
        pairs.append(dict(index=i, step=w['step'], start=w['start'], next=row['child']['cursor'],
                          collected=row['sealed']-row['prepared'], verifyUpdateCommit=row['ended']-row['sealed'],
                          overlap=max(0,min(a['life_endpoint'],b['life_endpoint'])-max(a['stage'],b['stage']))))
    signed = read(t/'wave-a-b/signed.json')
    require(abs(sum(p['overlap'] for p in pairs)-signed['overlap']) < 1e-6, 'cross-pair advance')
    run = done['end']-done['begin']
    full = run+v['buildSeconds']
    require(v['buildSeconds']>0 and run>0, 'run timing')
    return dict(runSeconds=run, includingPreparationSeconds=full, runJobsPerHour=28800/run,
                includingPreparationJobsPerHour=28800/full, launchChecks=done['consumed']-done['begin'],
                frames=sum(j['frames'] for x in workers for j in x['games']),
                completedAfterWindow=done['end']-clock['end'],
                workers=workers,pairs=pairs, clocks='worker mono seconds, dispatcher durations wall seconds',
                pressureWarnings=signed['warning'], sampledCombinedPeak=signed['samplePeak'],
                sumOfPeaks=signed['peakSum'], launchGap=signed['launchGap'], overlap=signed['overlap'],
                beforeWave=signed['begin']-clock['begin'], afterWave=clock['end']-signed['end'])
