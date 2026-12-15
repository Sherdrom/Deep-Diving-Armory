"""Second reader for two sealed control trials. No engine, training or publication."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intent_trace import follow_actions, forward_checks, require, single

PARENT = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'
MODEL = '9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f'
DESIGN = '8ce5f303276434bf66ed72821247394a9f300220ad509c2b5991221583f3c735'
SEEDS = [27255, 27262]


def sig(data):
    return sha256(data).hexdigest()


def terminal(events, verdict):
    """Independently apply the first-end rule to the per-actor raw 30-frame samples."""
    actors = single(e['data']['ids'] for _,e in events if e['kind']=='stage')
    endpoint, result = single((n,e) for n,e in events if e['kind']=='life_endpoint')
    expected, deceased, ticks = None, {}, []
    for n,e in events:
        frame, kind, data = e['tick'],e['kind'],e['data']
        if kind == 'life_end':
            key, final = data['key'],data['state']
            actor = actors[key['slot']]
            require(actor == final['id'] == key['id'] and data['same'] and
                    frame==key['tick'] and final['dead'] and actor not in deceased, 'death identity')
            deceased[actor] = data
        if kind != 'life_sample':
            continue
        require(frame==30*len(ticks) and expected is None and n<endpoint and frame<=5400,
                'sample order or missed first terminal')
        ticks.append(n)
        states = {i:d['state'] for i,d in deceased.items()}
        require(data['refs']==[deceased[i]['key'] for i in actors if i in deceased], 'death reference')
        for raw in data['raw']:
            require(raw.startswith('DDARAID ') and 'removed=False' in raw, 'actor sample')
            row = dict(s.split('=',1) for s in raw.split()[1:] if '=' in s)
            i = int(row['id'])
            require(i not in states and row['dead']=='False' and row['down'] in ('True','False'),
                    'repeated or invalid actor')
            states[i] = dict(dead=False, down=row['down']=='True',lastattacker=int(row['lastattacker']))
        require(set(states)==set(actors), 'unknown or missing actor')
        entrant = states[actors[2]]
        won = (entrant['dead'] or entrant['down']) and entrant['lastattacker'] in actors[:2]
        if won or entrant['dead'] or all(a in deceased for a in actors[:2]) or frame==5400:
            expected = frame,won
    require(expected is not None and expected==(result['tick'],result['data']['win']) ==
            (verdict['ticks'],verdict['win']) and result['data']['terminal'] and verdict['complete']
            and len(ticks)==len(verdict['samples']), 'first terminal disagreement')
    return dict(frame=expected[0],win=expected[1],samples=len(ticks),deaths=len(deceased),
                endpoint=endpoint,actors=actors)


def recheck_choices(actual, recorded, rbase, ebase):
    require(len(actual)==len(recorded), 'decision count')
    for x,y in zip(actual, recorded):
        for key in ('frame','seat','old','oldGoal','row','call','goal','suggested','applied','score'):
            require(x[key]==y[key], 'decision mismatch '+key)
        require(x['enter']==y['enter']+rbase, 'entry offset')
        if not x['applied']:
            continue
        for key in ('changed','new','options','outcome','reason'):
            require(x[key]==y[key], 'execution mismatch '+key)
        for key in ('execution','rank','close','oldClose','callback','delivered'):
            require(x[key]==(None if y[key] is None else y[key]+rbase),'raw ticket reference '+key)
        require(bool(y['successor'])==x['successor'], 'successor mismatch')
        moved = y['moved']
        require(x['moved']==(None if moved is None else dict(moved,line=moved['line']+ebase)),
                'physical displacement')


def chains(choices):
    """Lengths describe the observed policy only. Stop proposed-policy inference at divergence."""
    depth = {}
    first = None
    for x in choices:
        if x['applied']:
            n = 1 + depth.get((x['seat'],x['old']),0)
            depth[x['seat'],x['new']] = n
            if n>1 and first is None:
                first = {k:x[k] for k in ('seat','frame','row','enter','oldGoal')}
    require(sum(n>1 for n in depth.values())==sum(x.get('nextGate',False) for x in choices),
            'ticket chain continuity')
    return dict(longestObserved=max(depth.values(),default=0),firstWouldBlock=first)


def totals(games):
    calls = sum(x['calls'] for x in games)
    opportunities = [q for x in games for q in x['choices']]
    applied = [q for q in opportunities if q['applied']]
    changed = [q for q in applied if q['changed']]
    completed = [q for q in changed if q['outcome']=='completed']
    counts = lambda values: dict(sorted(Counter(values).items()))
    return dict(games=len(games),wins=sum(x['terminal']['win'] for x in games),
                calls=calls,forced=sum(x['forced'] for x in games),
                opportunities=len(opportunities),suggested=sum(x['suggested'] for x in opportunities),
                held=sum(not x['applied'] for x in opportunities),applied=len(applied),
                memoryResetFlips=sum(x['resetDiffers'] for x in opportunities),
                changed=len(changed),sameGoal=len(applied)-len(changed),
                changedAndExecuted=sum(bool(x['callback'] and x['successor'] and
                                            x['close'] and x['moved']) for x in changed),
                changedAndEntered=len(completed), delivered=sum(bool(x['delivered']) for x in applied),
                issued=sum(x['issued'] is not None for x in applied),
                callbacks=sum(q['callbacks'] for q in applied),
                outcomes=counts(q['reason'] for q in applied),
                changedOutcomes=counts(q['reason'] for q in changed),
                interruptedByGate=sum(q['nextGate'] for q in applied),
                repeatDelayFrames=counts(str(q['end']-q['frame']) for q in applied if q['nextGate']),
                subjectsWithChange=len({(g['game'],q['seat']) for g in games for q in g['choices']
                                        if q.get('changed')}))


def episode(model, slot, i, mode, item, rows, events, runtime, decision):
    info = item['intent']
    job = info['game']
    require(info['mode']==mode and decision['job']==job and item==decision['reach'] and
            item['authorized'] is item['trainable'] is False and item['trainingDraws']==item['updates']==0 and
            decision['index']==i and decision['retained']==0 and not decision['guard']['fault']
            and not decision['guard']['alive'] and not decision['guard']['unresolved'], 'scope or cleanup')
    rt = [(n,x) for n,x in enumerate(runtime, 1) if x['episode']==job]
    ev = [(n,x) for n,x in enumerate(events, 1) if x['game']==job]
    start = single(r['data'] for _,r in rt if r['channel']=='starts')
    t = terminal(ev,decision['evaluation']['verdict'])
    require(t['actors'][:2]==start['ids'] and t['frame']==decision['firstEndpoint']
            and all(z['actor']==start['ids'][int(z['seat'][1])] for z in rows), 'task identity')
    choices, error, ranks = forward_checks(model,rows,rt,job,mode,SEEDS[i])
    follow_actions(rows,choices,rt,ev)
    recheck_choices(choices,info['choices'],rt[0][0]-1,ev[0][0]-1)
    n = sum(q['applied'] for q in choices)
    require(dict(Counter(row['reason'] for row in rows))==info['reasons'], 'opportunity reasons')
    require(len(rows)==info['calls'] and ranks==info['ranks']==info['forced']+n,
            'unaccounted turn')
    return dict(game=job, slot=slot, index=i, mode=mode, seed=SEEDS[i], calls=len(rows),chains=chains(choices),
                terminal=t, choices=choices, forced=info['forced'],ranks=ranks,error=error)


def archive(path, expected, active):
    require(sig(Path(path).read_bytes())==expected,'archive digest')
    with ZipFile(path) as package:
        def raw(name):
            return package.read('evidence/'+name)
        names = ['evidence/SHA256SUMS']
        for line in raw('SHA256SUMS').decode().splitlines():
            code, fn = line.split('  ',1)
            require(sig(raw(fn))==code, 'member '+fn)
            names.append('evidence/'+fn)
        require(len(set(names))==len(names) and sorted(names)==sorted(package.namelist()), 'manifest')
        r = json.loads(raw('receipt.json'))
        plan = raw('run/pending/eval.json')
        p = json.loads(plan)
        data = raw('run/pending/intent.json')
        require(r['status']=='INTENT_DEVELOPMENT_ONLY' and r['schema']=='patrol-intent-audit/1'
                and r['evaluation']==sig(plan) and r['study']==p['study'] and p['seeds']==SEEDS
                and r['study']['active']==active and r['study']['integration']==DESIGN and
                sig(data)==MODEL==r['study']['controller'] and not p['engineRandomnessLocked']
                and not (r['authorized'] or r['updates'] or r['trainingDraws'] or
                         r['trainable'] or r['trainingEligible'] or r['holdout']), 'release binding')
        games = []
        for slot in 'ab':
            lane = p['lanes'][slot]
            require(lane['role']=='L' and lane['published']['step']==219 and
                    lane['published']['model']==PARENT, 'different route controller')
            mode = 'active' if slot==active else 'shadow'
            base = 'run/output/'+slot+'/'
            decisions = json.loads(raw(base+'result.json'))['decisions']
            arm = r['arms'][slot]
            require(len(decisions)==len(arm['rounds'])==2, 'incomplete arm')
            for f,pin in arm['raw'].items():
                require(sig(raw(base+'capture/'+f))==pin, 'raw capture mismatch')
            def read(name):
                return list(map(json.loads, raw(base+'capture/'+name+'.jsonl').splitlines()))
            rt,ev = read('runtime'),read('events')
            jobs = {x['job'] for x in decisions}
            require(len(jobs)==2 and {x['episode'] for x in rt}==jobs and
                    {x['game'] for x in ev if x['game']}==jobs, 'unexpected episode')
            for i,item in enumerate(arm['rounds']):
                games.append(episode(json.loads(data),slot,i,mode,item,read('intent'+str(i)),ev,rt,decisions[i]))
    return dict(run=p['run'],active=active,sha256=expected,games=games)


def report(first, sha_a, second, sha_b):
    trials = [archive(first,sha_a,'a'), archive(second,sha_b,'b')]
    games = [g for w in trials for g in w['games']]
    require(len({g['game'] for g in games})==8 and trials[0]['run']!=trials[1]['run'], 'duplicate')
    active,shadow = [totals([g for g in games if g['mode']==k]) for k in ('active','shadow')]
    require(active['held'] and active['applied'] and active['changedAndExecuted'] and
            shadow['applied']==shadow['changed']==0, 'control activation not demonstrated')
    return dict(schema='intent-control-report/1', windows=trials, active=active, shadow=shadow,
                maxError=max(g['error'] for g in games), status='CONTROL_ONLY',
                sameRandomStream=False, training=False, holdout=False, promotion=False)


if __name__ == '__main__':
    print(json.dumps(report(*sys.argv[1:]),sort_keys=True,separators=(',',':'),allow_nan=False))
