"""Isolated native attack pairs. Transfer is descriptive, never a promotion."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import shutil
import tempfile
import threading

from evolve_flow import frozen
from hunt_plan import FIFTH, native, put, read, sha
from domain_native import digest, safe
from paired_report import split_geometry
from paired_score import METRICS, compare, measure, require, validate


ARMS = ('start','joint')
ROUTES = {'team1G1':'graph','team1G2':'space','team1Combat':'combat'}


def identity(job):
    a = job['team1G1'].split('-')[0]
    require(job['arm']=='attack' and a in ARMS and all(job[k]==a+'-'+v for k,v in ROUTES.items())
            and job['team0G1']=='t0_g1' and job['team0Combat']=='t0_cmb','attack isolation')
    return 1,a


def setup(out):
    cfg = frozen(out)
    lock = read(out/'final-lock.json')
    require(read(out/'evaluated.json')==dict(lock=sha(out/'final-lock.json'),
            A=sha(out/'a-test/sealed.json'),B=sha(out/'b-test/sealed.json')) and
            lock['flow']==sha(out/'flow-registration.json') and lock['b']==sha(out/'B/locked.json') and
            lock['league']==sha(out/'league/finished.json'),'final lock drift')
    old = native.frozen(FIFTH)
    files = dict(native.roster())
    require({k:sha(v) for k,v in files.items()}==old['weights'],'frozen roster drift')
    for a in ARMS:
        for name in ROUTES.values():
            key = a+'-'+name
            files[key] = out/'native-weights'/(key+'.json')
            require(sha(files[key])==lock['native'][a][name],'native bundle drift')
        require(read(files[a+'-combat'])['movementIntent']==old['gate'],'movement gate drift')
    weights = {k:sha(v) for k,v in files.items()}
    checks = {a:dict(old,weights=weights) for a in ARMS}
    return cfg,files,checks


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
        for key in (a,a+'/'+job['map']):
            totals.setdefault(key,Counter()).update(v)
            stats.setdefault(key,Counter()).update({k:int(r[f'neural{side}'][k]) for k in native.COUNTERS})
        summaries.append(dict(number=n, arm=a, role=job['arm'], seed=job['seed'], map=job['map'],
                              faction=job[f'team{side}Faction'], result=v,
                              loaded={k:r['release']['files'][k] for k in ROUTES},
                              calls={k:int(r['neural1'][k]) for k in native.COUNTERS}))
    comparisons = []
    for seed, pair in pairs.items():
        ref, alt = [pair[a] for a in ARMS]
        require(dict(ref['job'],**{k:alt['job'][k] for k in checks['start']['routes']})==alt['job'] and
                dict(ref['release']['files'],**{k:alt['release']['files'][k] for k in ROUTES})==alt['release']['files'],
                'pair drift')
        match = dict(compare(ref,alt,checks['start']),seed=seed,map=ref['job']['map'],arm=ref['job']['arm'])
        comparisons.append(dict(match, detail=split_geometry(ref,alt,match,checks['start']['positionTolerance'])))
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
    require(sha(dll)==checks['start']['dll'],'scratch DLL changed')
    cancel = threading.Event()
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='dda-evolve-') as folder:
        tmp = Path(folder).resolve()
        for name,h in checks['start']['binaries'].items():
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
            sha(dest/'scratch'/native.DLL)==checks['start']['dll'], 'native lock drift')
    result = collect(dest,cfg,checks)
    require(read(dest/'report.json')==result,'native replay')
    print('Verified 12 physical games and 6 comparisons',flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=('run','verify'))
    parser.add_argument('out',type=Path)
    args = parser.parse_args()
    (run if args.action=='run' else verify)(args.out.resolve())
