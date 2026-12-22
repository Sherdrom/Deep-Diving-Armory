"""Single-use isolated transfer check. All six pairs are descriptive."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import shutil
import tempfile
import threading

from domain_experiment import audit
from domain_plan import ARMS, FIFTH, native, put, read, sha
from paired_report import split_geometry
from paired_score import METRICS, compare, measure, require, validate


def identity(job):
    side = int(job['arm']=='attack')
    return side, job[f'team{side}Combat']


def setup(out):
    cfg = audit(out)
    old = native.frozen(FIFTH)
    files = dict(native.roster(), **{a:out/(a+'.json') for a in ARMS})
    weights = {k:sha(v) for k,v in files.items()}
    checks = {a:dict(old, weights=weights, gate=read(files[a])['movementIntent']) for a in ARMS}
    return cfg, files, checks


def safe(row):
    require(all(not int(row[f'neural{s}'][k]) for s in (0,1) for k in ('intentIllegal','sameFrameSafetyYield')),
            'illegal or unsafe intent')


def digest(dest):
    return {str(p.relative_to(dest)):sha(p) for p in sorted(dest.glob('game-*/*')) if p.is_file()}


def collect(dest, cfg, checks):
    totals, stats, pairs, summaries = {}, {}, {}, []
    for n,job in enumerate(cfg['nativeJobs']):
        side, a = identity(job)
        folder = dest/f'game-{n:02}'
        r = read(folder/'results.jsonl')
        server = read(folder/'exit.json')
        require(server['status']==0 and server['ready'] and read(folder/'request.json')==job and
                read(folder/'opening.json')=={k:r[k] for k in ('job','opening','release')} and
                '(deny network*)' in (folder/'policy.sb').read_text(), 'native provenance')
        validate(r,job,checks[a])
        safe(r)
        pairs.setdefault(job['seed'],{})[a] = r
        v = dict(zip(METRICS, measure(r,side).tolist()))
        for key in (a, a+'/'+job['arm']):
            totals.setdefault(key,Counter()).update(v)
            stats.setdefault(key,Counter()).update({k:int(r[f'neural{side}'][k]) for k in native.COUNTERS})
        summaries.append(dict(number=n, arm=a, role=job['arm'], seed=job['seed'], map=job['map'],
                              faction=job[f'team{side}Faction'], result=v))
    comparisons = []
    for seed, pair in pairs.items():
        ref, alt = [pair[a] for a in ARMS]
        match = dict(compare(ref,alt,checks['plain']),seed=seed,map=ref['job']['map'],arm=ref['job']['arm'])
        comparisons.append(dict(match, detail=split_geometry(ref,alt,match,checks['plain']['positionTolerance'])))
    require(len(pairs)==6, 'incomplete pairs')
    for v in totals.values():
        v['games'] = int(v['wins']+v['losses']+v['timeouts'])
        v['seconds'] /= v['games']
    return dict(games=summaries, totals=totals, usage=stats, comparisons=comparisons,
                units='counts and mean seconds', diagnosticOnly=True)


def run(out):
    cfg, files, checks = setup(out)
    dest = out/'native'
    dest.mkdir()
    dll = dest/'scratch'/native.DLL
    dll.parent.mkdir(parents=True)
    shutil.copy2(FIFTH/'scratch'/native.DLL,dll)
    require(sha(dll)==checks['plain']['dll'],'scratch DLL changed')
    cancel = threading.Event()
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='dda-domain-') as folder:
        tmp = Path(folder).resolve()
        for name,h in checks['plain']['binaries'].items():
            shutil.copy2(FIFTH/'probe'/name,tmp/name)
            require(sha(tmp/name)==h,'probe drift')
        put(dest/'started.json',dict(evaluation=sha(out/'evaluated.json'), dll=sha(dll)))
        with ThreadPoolExecutor(max_workers=cfg['nativeWorkers']) as pool:
            def one(n,j):
                try:
                    native.execute(dest,tmp,checks[identity(j)[1]],files,n,j,cancel)
                    if not cancel.is_set():
                        safe(read(dest/f'game-{n:02}/results.jsonl'))
                except BaseException:
                    cancel.set()
                    raise
            tasks = [pool.submit(one,n,j) for n,j in enumerate(cfg['nativeJobs'])]
            for task in as_completed(tasks):
                task.result()
    require(not cancel.is_set(), 'cancelled')
    put(dest/'report.json',collect(dest,cfg,checks))
    put(dest/'sealed.json',dict(raw=digest(dest), report=sha(dest/'report.json'), start=sha(dest/'started.json')))


def verify(out):
    cfg, _, checks = setup(out)
    dest = out/'native'
    seal = read(dest/'sealed.json')
    require(seal['raw']==digest(dest) and seal['report']==sha(dest/'report.json') and
            seal['start']==sha(dest/'started.json') and
            read(dest/'started.json')==dict(evaluation=sha(out/'evaluated.json'),
                                           dll=sha(dest/'scratch'/native.DLL)) and
            sha(dest/'scratch'/native.DLL)==checks['plain']['dll'], 'native lock drift')
    result = collect(dest,cfg,checks)
    require(read(dest/'report.json')==result,'native replay')
    print('Verified 12 physical games and 6 comparisons',flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=('run','verify'))
    parser.add_argument('out',type=Path)
    args = parser.parse_args()
    (run if args.action=='run' else verify)(args.out.resolve())
