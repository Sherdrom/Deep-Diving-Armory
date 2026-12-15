"""Join the standalone four-lane and setup audits with the original six timed commands.

Reads evidence only. No code from the supplied archive is imported or launched.
"""
import argparse
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT/d) for d in ('quad','prefix_delta','map_setup')]
from limits import check, encode, pin, read, sha
from phase_time import PHASES, totals
from report import comparison, timing_rows
from setup_audit import check as setup


def external(root, package, digest):
    clock = totals(root/'marks.jsonl')
    marks = [json.loads(b) for b in (root/'marks.jsonl').read_bytes().splitlines()]
    check(read(root/'clock.json') == clock, 'changed clock')
    for phase in PHASES:
        check(read(root/(phase+'.lock')) == dict(phase=phase), 'phase lock')
    records = {k:read(root/(k+'.json')) for k in PHASES}
    pack, replay = records['pack'], records['unpack']
    check(pack['sha256'] == pin(package) == digest and pack['file'] == package.name and
          replay == dict(pack, head=replay['head'], games=20, updates=5, switches=16), 'archive seal')
    study = read(root/'study.json', records['draft']['study'])
    run = study['run']
    check(records['draft']['tag'] == run and package.name == 'resident-sync4-'+run+'.zip',
          'case identity')
    review = records['inspect']
    check(study['code'] == review['code'] and not review['authorized'] and
          records['draft']['study'] == review['study'] and
          records['prepare']['request'] == records['execute']['request'] == review['request'],
          'phase continuity')
    with ZipFile(package) as z:
        def match(name, h):
            raw = z.read('evidence/'+name)
            check(sha(raw) == h, 'digest '+name)
            return json.loads(raw)
        req = match('run/pending/request.json',review['request'])
        match('run/pending/study.json',review['study'])
        check(req['table'] == review['table'] and req['fork'] == review['fork'] and
              req['root'] == review['root'] and req['files']['source/run.py'] == review['runner'],
              'frozen workers')
        sources = match('run/pending/sources.json', req['files']['sources.json'])
        check(sha(encode(sources)) == review['code'] and
              sources['PRESET.md'] == pin(ROOT/'sync4/PRESET.md'), 'study code')
        r = match('receipt.json',pack['receipt'])
        check(r['approval'] == records['execute']['approval'] and
              r['privateHead'] == replay['head'], 'private receipt')
        complete = match('run/complete.json',records['execute']['complete'])
        left, right = [m['mono']/1e9 for m in marks if m['phase']=='execute']
        check(left <= complete['begin'] <= complete['end'] <= right, 'clock envelope')
    return clock,records


def profiles(package, report):
    samples = []
    with ZipFile(package) as z:
        for label in 'abcd':
            w = report['workers'][label]
            with z.open('evidence/run/output/'+label+'/capture/events.jsonl') as f:
                for i,(events,lines) in enumerate(timing_rows(f,5)):
                    s = setup(events,i,0)
                    g = w['games'][i]
                    check(w['pid']==s['pid'] and s['slot']==label and g['game']==s['game'] and
                          all(g['mono'][e['kind']]==e['mono'] and g['lines'][e['kind']]==lines[e['kind']]
                              for e in events if e['kind']!='script_open'), 'map identity')
                    samples.append(dict(s,lines=lines))
    summary = comparison(samples)
    # Keep full-precision per-episode costs until after differencing the assigned groups.
    for phase, first in [('first',True),('later',False)]:
        group = [s for s in samples if (s['index']==0) == first]
        def difference(k):
            def avg(arm):
                return statistics.mean(s[k] for s in group if s['assignedFast']==arm)
            return avg(True)-avg(False)
        summary[phase]['signedSeconds'] = {k:difference(k) for k in
            ('setup','mapLoad','native','secondWindow','gcWindow','placement','script')}
    return summary


def barriers(workers):
    results = []
    for i in range(5):
        mono = {s:w['games'][i]['mono'] for s,w in workers.items()}
        last = max(v['retention'] for v in mono.values())
        waits = {s:last-v['retention'] for s,v in mono.items()}
        # Intervals below describe the slowest lane. They must not be added to work time.
        last_ack = max(v['ack'] for v in mono.values())
        interval = None
        if i < 4:
            first = min(w['games'][i+1]['mono']['binding'] for w in workers.values())
            interval = first-last
            check(interval >= 0,'next model before last cleanup')
        results.append(dict(step=219+i, earliestToLastReady=max(waits.values()),
                 waitByWorker=waits, meanWait=statistics.mean(waits.values()),
                 lastReadyToLastAck=last_ack-last, lastReadyToFirstNextBinding=interval,
                 firstBindingToLastReady=last-min(v['binding'] for v in mono.values())))
    return results


def verify(root, package, digest):
    clock, records = external(root,package,digest)
    wall = clock['wall']
    p = ROOT/'validation_sync4/audit.py'
    args = [sys.executable,'-I','-B','-S',p,package,'--sha256',digest,
            '--work-seconds',str(wall['workSeconds']),'--elapsed-seconds',str(wall['elapsedSeconds'])]
    result = json.loads(subprocess.check_output(args,stdin=subprocess.DEVNULL))
    check(result['status']=='SYNC4_AUDIT_MATCH' and result['sha256']==digest and
          result['receiptSHA256']==records['pack']['receipt'] and
          result['privateHead']['state']==records['unpack']['head'] and
          result['privateHead']['step']==224 and result['stages']['advance']['allFour_s']>0,
          'independent receipt')
    report = profiles(package,result)
    waits = barriers(result['workers'])
    return dict(schema='private-sync4-report/1', status='PASS_PRIVATE_SYNC4',
                clock=clock, trial=result, placement=report, barriers=waits,
                meanWait=statistics.mean(row['meanWait'] for row in waits),
                totalFourAdvance=math.fsum(b['allFourAdvance_s'] for b in result['batches']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial',type=Path)
    parser.add_argument('archive',type=Path)
    parser.add_argument('sha256')
    cfg = parser.parse_args()
    sys.stdout.buffer.write(encode(verify(cfg.trial,cfg.archive,cfg.sha256)))
