"""Offline join of both signed pairs with the outer process and resource records."""
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent/'prefix_delta')]
from coordinator import DATA, PARENT, PUBLICATION, disjoint, sources
from limits import (CAP, DELAY, MAX_RSS, TOTAL, Samples, check, decide, encode, pin,
                    pressure_guard, read, sha)
from phase_time import totals


def binding(plan, digest, claim, idx):
    a, b = plan['controllers'][idx], plan['controllers'][1-idx]
    return sha(encode(dict(schema='endurance-pair/1', run=a['run'], peer=b['run'],
                           request=a['request'], quad=digest, approval=claim['approvals'][idx])))


def stream_pair(folder, assets, stack, digest, plan, claim, idx, launch, final):
    lane = plan['controllers'][idx]
    name = DATA[idx]
    packed = read(folder/(name+'.pack.json'))
    check(packed['file'] == 'resident-quad-'+name+'-'+lane['run']+'.zip', 'pack identity')
    check(read(folder/(name+'.unpack.json')) == dict(packed, switches=2*(CAP-1), updates=CAP),
          'inner cold check')
    path = assets/packed['file']
    check(pin(path) == packed['sha256'], 'archive pin '+name)
    z = stack.enter_context(ZipFile(path))
    check(len(z.namelist()) == len(set(z.namelist())), 'duplicate zip member')
    get = lambda k: json.loads(z.read('evidence/run/'+k+'.json'))
    request, study, spent = get('pending/request'), get('pending/study'), get('claim')
    check(sha(z.read('evidence/run/pending/request.json')) == lane['request'] ==
          spent['request'] == launch['request'] and lane['runner'] == request['files']['source/run.py']
          and sha(z.read('evidence/run/pending/study.json')) == lane['study'] ==
          request['study'] == spent['study'] and lane['run'] == spent['run'] == study['run']
          and lane['domain'] == study['domain'] and study['code'] == lane['code']
          and study['publication'] == PUBLICATION and study['parent'] == PARENT
          and read(folder/(name+'.study.json')) == study, 'study link')
    inspection = read(folder/(name+'.inspect.json'))
    check(inspection['authorized'] is False and inspection['table'] == request['table'] and
          inspection['fork'] == request['fork'] == lane['fork'] and
          inspection['root'] == lane['root'] and
          read(folder/(name+'.draft.json')) == dict(tag=lane['run'], study=lane['study']) and
          read(folder/(name+'.prepare.json'))['request'] == lane['request'], 'phase inputs')
    check(spent['approval'] == claim['approvals'][idx] and
          binding(plan, digest, claim, idx) == claim['bindings'][idx] and
          lane['keys'] == [x for s in 'ab' for x in spent['keys'][s]['keys']], 'pair claim')
    receipt = z.read('evidence/receipt.json')
    check(sha(receipt) == packed['receipt'], 'receipt digest')
    r = json.loads(receipt)
    check(r['approval'] == spent['approval'] and r['privateUpdates'] == CAP and
          r['slotsSwitched'] == 2*(CAP-1) and r['distinctGames'] == 2*CAP and
          r['officialUpdates'] == 0 and r['approvedForTraining'] is False and
          r['status'] == 'PASS_PRIVATE_ENDURANCE', 'pair receipt')
    done = get('complete')
    check(launch['at'] <= done['begin'] < done['end'] <= final['end'], 'controller time')
    workers = []
    for slot in 'ab':
        c, o = [get('output/'+slot+'/'+k) for k in ('created','observed')]
        check(c['pid'] == o['pid'] == o['waitPid'] and o['owner'] == launch['pid'] and
              o['exit'] == 0 and o['gone'] is True and c['name'] == slot and
              done['begin'] <= c['at'] < o['reapedAt'] <= done['end'], 'owner or worker exit')
        workers.append(c)
    check(workers[1]['at']-workers[0]['at'] >= DELAY, 'pair stagger')
    resources = stack.enter_context(z.open('evidence/run/wave-a-b/resources.jsonl'))
    return workers, resources


def walk(log, pairs, dispatches, final):
    streams = [Samples(), Samples()]
    guard = pressure_guard()
    prev = '0'*64
    last = final['begin']
    peak = full = sent = 0
    levels = Counter()
    floor = {}
    workers = [w['pid'] for pair, _ in pairs for w in pair]
    check(len(set(workers + final['controllers'])) == 6, 'duplicate process')
    for n, line in enumerate(log, 1):
        row = json.loads(line)
        t, raw = row['at'], row['raw']
        check(line == encode(row) and row['n'] == n and row['previous'] == prev and
              last <= t <= final['end'] and t-final['begin'] < TOTAL and
              len(row['positions']) == 2, 'host chain')
        prev = sha(line)
        last = t
        for i, pos in enumerate(row['positions']):
            s = streams[i]
            check(type(pos) is int and pos >= s.seq and (i < sent or pos == 0), 'log position')
            for _ in range(pos-s.seq):
                b = pairs[i][1].readline()
                check(b.endswith(b'\n'), 'incomplete pair row')
                s.accept(json.loads(b))
            check(s.last <= t, 'future RSS')
        rss = sum(s.amount() for s in streams)
        peak = max(peak, rss)
        full += sum(len(s.latest) for s in streams) == 4
        site = row['site']
        choice, issues = decide(guard, site, t, raw, rss)
        check(row['rss'] == rss and row['hit'] == issues == [] and row['choice'] == choice,
              'resource decision')
        levels[choice] += 1
        for k in ('physical', 'disk'):
            floor[k] = min(floor.get(k, raw[k]), raw[k])
        ready = sent == 1 and streams[0].ready(pairs[0][0][1]['at'], t)
        check(site == ('dispatch' if sent == 0 or ready else 'watch'), 'stagger rule')
        if site == 'dispatch':
            d = dispatches[sent]
            check(d['previous'] == prev and d['n'] == n and d['pid'] == final['controllers'][sent]
                  and t <= d['at'] <= pairs[sent][0][0]['at'] and
                  t-final['begin'] < 180, 'dispatch linkage')
            sent += 1
    for idx, s in enumerate(streams):
        check(not pairs[idx][1].read(1) and not s.latest and len(s.peaks) == 2 and
              [s.pids[0], s.pids[1]] == workers[2*idx:2*idx+2], 'unconsumed log or wrong worker')
    check(sent == 2 and full > 0 and final['allFour'] == full and final['peak'] == peak and
          levels['warning'] == final['warnings'] and final['last'] == prev and
          final['ticks'] == sum(levels.values()), 'end of host log')
    return dict(workers=workers, hostSamples=sum(levels.values()), allFour=full, pressure=levels,
                peakSampleBytes=peak, lowestBytes=floor, pairRows=[s.seq for s in streams],
                createdOffsets=[r['at']-pairs[0][0][0]['at'] for pair, _ in pairs for r in pair])


def inspect(folder, assets, digest):
    plan = read(folder/'quad.json', digest)
    claim = read(folder/'quad.claim.json')
    final = read(folder/'complete.json')
    check(plan['source'] == sources() and plan['engines'] == 4 and plan['games'] == 100 and
          plan['parent'] == PARENT and plan['publication'] == PUBLICATION and
          plan['cap'] == CAP and plan['privateUpdates'] == 50 and plan['delay'] == DELAY and
          plan['retries'] == plan['officialUpdates'] == 0 and plan['rss'] == MAX_RSS and
          plan['wall'] == TOTAL and plan['clock'] == 'CLOCK_MONOTONIC', 'experiment limits')
    disjoint(plan['controllers'])
    check(claim['quad'] == digest == final['quad'] and len(set(claim['approvals'])) == 2
          and len(final['controllers']) == 2 and not (folder/'first.json').exists(), 'claim mismatch')
    clock = totals(folder/'marks.jsonl')
    times = [json.loads(b)['mono']/1e9 for b in (folder/'marks.jsonl').read_bytes().splitlines()]
    check(clock == read(folder/'clock.json') and times[6] <= final['begin'] <= claim['at'] <
          final['end'] <= times[7] and pin(folder/'host.jsonl') == final['digest'], 'phase clock')
    launches = [read(folder/(k+'.launch.json')) for k in DATA]
    with ExitStack() as stack:
        pairs = [stream_pair(folder, assets, stack, digest, plan, claim, i, launch, final)
                 for i, launch in enumerate(launches)]
        log = stack.enter_context((folder/'host.jsonl').open('rb'))
        stats = walk(log, pairs, launches, final)
    return dict(status='OUTER_TRACE_MATCH', quad=digest, clock=clock, **stats)


if __name__ == '__main__':
    sys.stdout.buffer.write(encode(inspect(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])))
