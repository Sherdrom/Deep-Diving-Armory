"""Diagnostic timings reconstructed only from complete, pinned receipts."""
from pathlib import Path
import json
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent/'validation_endurance')]
import audit
from limits import check, encode, pin, read

TWENTY = 'resident-twenty-20261215-en0aca3d333b42.zip'
TWENTY_SHA = 'b5d8b3cda95eea462b6642525c3075dac0ecc8e00501450eb44562940460213b'
CLOCK = 'resident-clock-20261215-en0aca3d333b42.zip'
CLOCK_SHA = 'd5c33bf89e0c49bdb273a8827c1936cc187f554c7337d7b2785cde8273d26510'


def member(path, expected, name):
    check(pin(path) == expected, 'archive drift '+path.name)
    with ZipFile(path) as z:
        return json.loads(z.read('evidence/'+name+'.json'))


def detail(receipt, cap):
    check(receipt['status'] == 'PASS_PRIVATE_ENDURANCE' and receipt['officialUpdates'] == 0 and
          receipt['privateUpdates'] == cap and receipt['distinctGames'] == 2*cap, 'complete pairs')
    measures = receipt['measurements']
    workers = measures['workers']
    check([w['slot'] for w in workers] == ['a','b'] and all(len(w['games']) == cap for w in workers),
          'worker games')
    rows = []
    for i in range(cap):
        games = [w['games'][i] for w in workers]
        end = (min(w['games'][i+1]['mono']['binding'] for w in workers) if i+1 < cap else
               max(g['mono']['final'] for g in games))
        stage = audit.phases([{'clock':g['mono']} for g in games], end)
        rows.append(dict(stage, frames=sum(g['frames'] for g in games)))
    heaps = [[g['managedHeap'] for g in w['games']] for w in workers]
    result = dict(cap=cap, counts=receipt['counts'], changedScores=receipt['changedScores'],
                  sameDrawChanged=receipt['sameDrawChanged'], stages=audit.totals(rows),
                  segments=[audit.totals(rows[i:i+5]) for i in range(0,cap,5)],
                  postGcHeapBytes=heaps, endMinusStartBytes=[v[-1]-v[0] for v in heaps],
                  prefixToAckMean_s=sum(r['toBothAck'] for r in rows)/cap)
    return result


def reference(archives):
    prior = member(archives/CLOCK, CLOCK_SHA, 'audit')
    old = detail(member(archives/TWENTY, TWENTY_SHA, 'receipt'), 20)
    for key, value in prior['cycles']['stages_s'].items():
        audit.near(old['stages'][key], value, 'baseline stage '+key)
    check(prior['sha256'] == TWENTY_SHA, 'benchmark archive')
    return dict(old, work=prior['rates']['work'], elapsed=prior['rates']['elapsed'])


def compare(trial, archives, reference_dir, proof):
    check(proof['status'] == 'PASS_PRIVATE_QUAD' and proof['monitor']['quad'] == pin(trial/'quad.json'),
          'incomplete joint evidence')
    prev, result = reference(reference_dir), proof['result']
    groups = {}
    for label in 'AB':
        pack = read(trial/(label+'.pack.json'))
        group = result['groups'][label]
        data = detail(member(archives/pack['file'], group['archiveSHA256'], 'receipt'), 25)
        check(data['stages']['frames'] == group['totals']['frames'], 'task frame counts')
        groups[label] = data
    metrics = ('gamesPerHour', 'updatesPerHour', 'multiPerHour', 'framesPerSecond')
    ratios = {m:result['rates']['work'][m]/prev['work'][m] for m in metrics}
    return dict(twenty=prev, quad=groups, workRatios=ratios, perChainUpdateRatio=ratios['updatesPerHour']/2,
                bothHigher=ratios['gamesPerHour'] > 1 and ratios['framesPerSecond'] > 1)


if __name__ == '__main__':
    folders = [Path(a) for a in sys.argv[1:4]]
    sys.stdout.buffer.write(encode(compare(*folders, read(Path(sys.argv[4])))))
