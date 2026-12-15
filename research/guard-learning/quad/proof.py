"""Verify the joined run without issuing approvals or executing code from supplied archives."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guardcheck
from limits import check, encode, read


def verify(trial, assets, digest):
    monitor = guardcheck.inspect(trial, assets, digest)
    packs = [read(trial/(k+'.pack.json')) for k in ('A','B')]
    wall = monitor['clock']['wall']
    reader = HERE.parent/'validation_endurance/four.py'
    args = [sys.executable, '-I', '-B', '-S', reader, *(assets/p['file'] for p in packs),
            '--sha-a', packs[0]['sha256'], '--sha-b', packs[1]['sha256'],
            '--work-seconds', str(wall['workSeconds']), '--elapsed-seconds', str(wall['elapsedSeconds']),
            '--same-clock']
    result = json.loads(subprocess.check_output(args, stdin=subprocess.DEVNULL))
    check(result['status'] == 'FOUR_BOUNDARIES_MATCH' and result['fourWayPlayObserved'] is True and
          result['totals']['cleanRounds'] == 100 and result['totals']['reapedProcesses'] == 4 and
          result['totals']['officialUpdates'] == 0, 'incomplete joint run')
    pids = []
    for i, group in enumerate(('A','B')):
        g = result['groups'][group]
        check(g['receiptSHA256'] == packs[i]['receipt'] and
              g['archiveSHA256'] == packs[i]['sha256'], 'wrong group receipt')
        pids.extend(g['workers'][s]['pid'] for s in 'ab')
    check(pids == monitor['workers'], 'worker IDs differ')
    return dict(schema='quad-review/1', status='PASS_PRIVATE_QUAD', monitor=monitor, result=result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial', type=Path)
    parser.add_argument('assets', type=Path)
    parser.add_argument('plan_sha256')
    config = parser.parse_args()
    sys.stdout.buffer.write(encode(verify(config.trial, config.assets, config.plan_sha256)))
