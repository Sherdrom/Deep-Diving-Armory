"""Measure a closed, uninterrupted two-game resident plan, without replaying the engine."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from summary import audit, Segment, encoded, file_hash, require, subset
from verify_run import LIB, read, core

GROUPS = ('scripts', 'components', 'level', 'bodies', 'map', 'submarines',
          'characters', 'ai', 'bridge', 'managers', 'coroutines')
TABLE = dict(n=3, handles=4, bindings=3, counters=9, labels=5)
HUSK_METHOD = 100686146
NATIVE_MODULE = '367c218b-7f67-4b55-b3bb-d522f824b6d7'


def conversion(binding, actor_count):
    """Cross-check the recorded iterator and both actor slots without running the engine."""
    fields = {'kind', 'handle', 'module', 'method', 'character', 'controller',
              'manager', 'item', 'phase', 'transformed'}
    require(set(binding) == fields and binding['kind'] == 'husk' and
            binding['module'] == NATIVE_MODULE and binding['method'] == HUSK_METHOD and
            all(type(binding[k]) is int for k in fields - {'kind','module'}) and
            binding['controller'] == binding['manager'] == binding['item'] == -1,
            'conversion identity')
    phase, source, child = (binding[k] for k in ('phase','character','transformed'))
    require(0 <= source < actor_count and 0 <= phase <= 5, 'conversion origin')
    require((child == -1 if phase < 4 else 0 <= child < actor_count and child != source),
            'conversion phase')


def slot(events, pid, games):
    """Return per-episode timings on the worker's own clock."""
    goals = ['binding', 'stage', 'life_endpoint', 'native_end', 'retired_callbacks',
             'cohorts', 'clear_check', 'clear', 'retention', 'round_end']
    expected = ['boot'] + goals + ['between_check', 'between'] + goals + ['final_check', 'final', 'done']
    keep = set(expected)
    stream = []
    for e in events:
        require(e['kind'] not in ('initial_residual', 'root_report', 'script_paths'), 'residual')
        if e['kind'] in keep:
            stream.append(e)
    require(len(games) == len(set(games)) == 2, 'two different rounds required')
    require([e['kind'] for e in stream] == expected and all(e['pid'] == pid for e in stream), 'lifecycle')
    require(all(0 <= a['wall'] <= b['wall'] for a, b in zip(stream, stream[1:])), 'worker clock')
    rows = []
    previous = 0
    for i, key in enumerate(games):
        start = 1+i*(len(goals)+2)
        batch = stream[start:start+len(goals)]
        require(all(e['game'] == key for e in batch), 'wrong round')
        d = {e['kind']: e['data'] for e in batch}
        times = {e['kind']: e['wall'] for e in batch}
        subset(d['binding'], 'binding', index=i, episode=key)
        subset(d['round_end'], 'end', index=i, episode=key, updates=0, authorized=False)
        require(d['life_endpoint']['terminal'] is True, 'no terminal')
        tickets = d['retired_callbacks']
        n = d['native_end']['pending']['coroutines']
        subset(tickets, 'queue', round=i, pending=n, stopped=n, after=0, refusal='', **{'pass': 0})
        owners = tickets['owners']
        require(len({o['handle'] for o in owners}) == len(owners) == n, 'duplicate stop')
        cohorts = d['cohorts']['rows']
        require([(x['round'], x['kind']) for x in cohorts] ==
                [(r, g) for r in range(i+1) for g in GROUPS] and
                all(x['alive'] == 0 for x in cohorts), 'missing or live cohort')
        require(tickets['before']==cohorts[-1]['total'] and all(0<=o['handle']<tickets['before']
                for o in owners), 'unobserved coroutine')
        before = d['native_end']['bindings']
        by_handle = {b['handle']: b for b in before}
        require(len(before) == len(by_handle), 'duplicate registration')
        actors = next(x['total'] for x in cohorts if x['round'] == i and x['kind'] == 'characters')
        for b in before:
            if b['kind'] == 'husk' or b['method'] == HUSK_METHOD:
                conversion(b, actors)
        for o in owners:
            link = by_handle.get(o['handle'])
            if link is not None or 'binding' in o:
                require(link is not None and encoded(link) == encoded(o.get('binding')) and
                        all(type(o[k]) is int for k in ('component','item','method','handle')) and
                        link.get('component', -1) == o['component'] and
                        all(link[k] == o[k] for k in ('module','method','item')),
                        'unwitnessed binding')
            else:
                require(o['method'] != HUSK_METHOD and o['component'] >= 0 and
                        o['item'] >= 0, 'missing component owner')
        after, barrier = stream[start+len(goals):start+len(goals)+2]
        require(after['game']==barrier['game']==key, 'boundary game')
        for sample in (d['clear_check'], after['data']):
            counts = sample['counts']
            require({'coroutines','session','world','entities','subscribed'}<=set(counts) and
                    not any(counts.values()), 'active table')
            table = sample['table']
            require({k:len(v) for k,v in table.items()}==TABLE and
                    not any(any(v) for v in table.values()), 'bridge not cleared')
        require(d['retention']['subscribers'] == 0, 'subscription')
        for flags in (d['clear']['old'], d['retention']['alive'], d['retention']['after'], barrier['data']['old']):
            require(len(flags) == 6*(i+1) and all(x is False for x in flags), 'object retained')
        pre = times['binding'] - previous
        load = times['stage'] - times['binding']
        play = times['life_endpoint'] - times['stage']
        tail = times['round_end'] - times['life_endpoint']
        require(min(pre, load, play, tail) > 0, 'empty window')
        rows.append(dict(game=key, pid=pid, roundIndex=i, frames=batch[2]['tick'],
                         beforeBinding=pre, load=load, play=play, cleanup=tail,
                         callbacks=[o.get('binding', {}).get('kind','component') for o in owners]))
        previous = times['round_end']
    return rows


def review(plan_id, grant):
    require(all(len(h)==64 and set(h)<=set('0123456789abcdef') for h in (plan_id,grant)), 'digest')
    root = LIB/'scheduler'/plan_id
    plan = read(root/'plan.json', plan_id)
    state = read(root/'state.json')
    subset(state, 'incomplete', phase='COMPLETE', id=plan_id, grant=grant, pending=None)
    require(state.get('error') is None, 'unexpected failure')
    subset(read(LIB/'scheduler-approvals'/(plan_id+'.json'),grant), 'scope',
           plan=plan_id, scope='collect-and-update-only')
    history = state['history']
    n = len(history)
    require(n>0 and plan['maxGames']==4*n and plan['batches']==n and plan['maxUpdates']==2*n, 'plan capacity')
    parent = plan['parent']
    first = plan['firstBatch']
    segment = Segment(parent['state'], first, last_batch=first+2*n-1, step=parent['step'],
                      cursor=parent['cursor'], plan=plan_id, grant=grant)
    paths = [LIB/row['archive']['file'] for row in history]
    require(all(p.parent==LIB and not p.is_symlink() for p in paths), 'bad archive path')
    full = audit(paths, segment=segment, expect_waves=n)
    rows = []
    end = state['started']
    for i,(record, wave, ar, path) in enumerate(zip(history,full['waves'],full['archives'],paths)):
        require(end <= record['began'] < record['ended'], 'overlapping dispatch')
        end = record['ended']
        subset(record, 'dispatched', previous=parent['state'], status='PASS', pairs=2,
               archive=dict(file=ar['name'],sha256=ar['sha256']))
        head = record['child']
        require(head['receipt']==ar['receipt'] and core(head)==wave['batches'][-1]['child']
                and Path(head['file']).name==head['file'], 'unpublished checkpoint')
        subset(read(LIB/head['file'],head['pin']), 'published', previous=parent, head=core(head),
               archive=record['archive'], receipt=head['receipt'], status='PASS',
               authorization=wave['authorization'],lastBatch=first+2*i+1)
        with path.open('rb') as f:
            require(file_hash(f)==ar['sha256'], 'changed ZIP')
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                for j, name in enumerate(('a','b')):
                    games=[b['slots'][j]['game'] for b in wave['batches']]
                    with z.open('evidence/run/output/'+name+'/capture/events.jsonl') as lines:
                        rows.extend(slot((json.loads(line) for line in lines),wave['workers'][j],games))
        parent=head
    require(parent==state['parent'] and end<=state['changed'], 'final checkpoint')
    elapsed=state['changed']-state['started']
    require(len(rows)==4*n and len({r['game'] for r in rows})==len(rows) and
            sum(r['frames'] for r in rows)==full['totals']['frames'], 'games')
    def mean(i):
        selected=[r for r in rows if r['roundIndex']==i]
        return {k:statistics.mean(r[k] for r in selected)
                for k in ('beforeBinding','load','play','cleanup')}
    return dict(status='MATCH',plan=plan_id,grant=grant,final=parent,seconds=elapsed,
                gamesPerHour=3600*len(rows)/elapsed,first=mean(0),second=mean(1),
                callbacks=dict(Counter(k for r in rows for k in r['callbacks'])),
                archives=full['archives'],totals=full['totals'],episodes=rows)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('plan')
    cli.add_argument('grant')
    args=cli.parse_args()
    sys.stdout.buffer.write(encoded(review(args.plan,args.grant)))
