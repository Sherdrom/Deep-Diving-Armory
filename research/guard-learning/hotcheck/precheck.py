"""No engine. Exercise the pinned six-pair dispatcher with new and stale assignments."""
import concurrent.futures
import copy
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as Box
from unittest.mock import patch

t = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(t/'pending/source'), str(Path(__file__).resolve().parent)]
import broker
import controller as q
import hot
import run
import verify115
import waves  # Exercise the exact projected worker imports, without launching.
import protocol
import test_learner as fixtures


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('accepted invalid input')


def simulate(root, request):
    fork = q.read(t/'pending/fork.json', request['fork'])
    (root/'pending').mkdir()
    q.save(root/'pending/fork.json', fork)
    b = broker.Broker(root, request)

    def host(name):
        h = Box(name=name, jobs=q.read(t/'output'/name/'jobs.json'), p=root/'output'/name,
                w=root/('unit-'+name), exe='fixture', check=lambda s: None)
        h.p.mkdir(parents=True)
        h.w.mkdir()
        b.deliver(h, 0)
        return h

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool, patch.object(verify115, 'live'):
        for names in request['groups']:
            workers = list(map(host, names))
            for i in range(2):
                cp = copy.deepcopy(b.cp)
                sent, records = [], []
                for slot, h in enumerate(workers):
                    a = q.read(h.p/f'packet{i}.json')
                    sent.append(a)
                    req = fixtures.episode(cp, slot, [[fixtures.A, fixtures.B]]*(1+slot))
                    req['game'] = a['game']
                    d = dict(index=i, guard=dict(fault=None), retained=0, episodeData=req,
                             job=req['game'], stats=dict(new=slot+1, draws=slot+1, valid=1))
                    q.save(h.p/f'decision{i}.json', d)
                    records.append(d)
                games = [d['job'] for d in records]
                reject(hot.validate_pair, cp, games, sent[::-1], records)
                reject(hot.validate_pair, cp, games, sent, records[::-1])
                reject(hot.validate_pair, cp, games, sent, [records[0], records[0]])
                reject(hot.validate_pair, cp, games, sent, [dict(records[0], retained=1), records[1]])
                reject(hot.validate_pair, cp, games, [dict(sent[0], model='0'*64), sent[1]], records)
                fut = [pool.submit(b.barrier, workers[k], i, [records[k]], lambda: None, {}) for k in [1, 0]]
                for f in fut:
                    f.result(timeout=8)
                b.wait(2*request['groups'].index(names)+i+1)
                reject(hot.validate_pair, b.cp, games, sent, records)
    b.done()
    result = q.read(root/'hot/result.json')
    hot.need(result['phase']=='COMPLETE' and result['updates']==6 and result['draws']==18
             and result['retired']==6, 'integration')
    print('synthetic: 6 updates, 36 rejections, re-entry unchanged')


if __name__ == '__main__':
    v = run.validate(t, sys.argv[2])
    for name in v['table']:
        protocol.check(t/'output'/name, False, prelaunch=True)
    with tempfile.TemporaryDirectory(dir='/private/tmp') as root:
        simulate(Path(root), v)
