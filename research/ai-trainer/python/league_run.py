"""Run once, then reconstruct allocations, candidates, selection and scoring from the raw records."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from time import monotonic

from combat_main import read, write, sha256_file
from endgame_audit import require
from graph_torch import canonical, pin
from league_arena import BATCH, TEST, play, policies
from league_plan import verify, old_starts
from league_score import ARMS, check, summarize
from league_search import allocate, proposals, winner, development, decide, select
from team_report import check_native, native_files


class Season:
    def __init__(self, out, pool=None):
        self.out, self.pool = out, pool
        self.cfg = verify(out)
        self.models = policies()
        self.excluded = set(read(out/'history.json')['openings'])
        self.starts = {}
        self.files = {}

    def record(self, name, data):
        path = self.out/name
        if self.pool:
            require(not path.exists(), 'used run path')
            write(path, data)
        else:
            require(read(path)==data, 'cannot reproduce '+name)
        self.files[name] = sha256_file(path)

    def block(self, name, jobs):
        path = self.out/(name+'.jsonl')
        if self.pool:
            start = monotonic()
            with path.open('x') as f:
                for i,r in enumerate(self.pool.map(play, jobs)):
                    print(json.dumps(r, allow_nan=False), file=f, flush=True)
                    if (i+1)%12==0 or i+1==len(jobs):
                        print(name, i+1, '/', len(jobs), round(monotonic()-start,1), 'seconds', flush=True)
        rows = list(map(json.loads, path.read_text().splitlines()))
        for r,(spec,actor,opponent) in zip(rows,jobs,strict=True):
            check(r, spec, actor, opponent)
            seed, h = r['seed'], r['opening']
            require(self.starts.setdefault(seed, h) == h and h not in self.excluded, 'opening mismatch')
        require(len(self.starts) == len(set(self.starts.values())), 'duplicate start')
        self.files[path.name] = sha256_file(path)
        return rows

    def matches(self, schedule, arms, step):
        models = self.models
        jobs = []
        for m,seed,opp,q in schedule:
            require(opp!='reserve' and m in self.cfg['train'], 'evaluation leak')
            for a,model in arms.items():
                for side in (0,1):
                    spec = dict(layout=m, seed=seed, opponent=opp, quota=q, step=step, arm=a, side=side)
                    jobs.append((spec,model,models[opp]))
        return jobs

    def dev(self, name, step):
        slots = [row+['development'] for row in self.cfg['development']]
        return development(self.block('dev-'+name, self.matches(slots, {name:self.models[name]}, step)))

    def search(self):
        base = self.models['base']
        leader, prev, ledger = 'base', [], []
        original = incumbent = self.dev(leader, 0)
        for n in range(1,self.cfg['rounds']+1):
            snap = f'snap{n}'
            schedule, weak = allocate(self.cfg, n, prev)
            parent = self.models[leader]
            variants, move = proposals(base, parent, n, weak)
            arms = dict(parent=parent, **variants)
            self.record(f'round-{n}-plan.json', dict(leader=leader, weakness=weak, schedule=schedule,
                        move=move, weights={k:pin(canonical(v)) for k,v in arms.items()}))
            rows = self.block('train-'+snap, self.matches(schedule, arms, n))
            train = {a:[r for r in rows if r['arm']==a] for a in arms}
            best, scores = winner(train)
            self.models[snap] = variants[best]
            self.record(snap+'.json', self.models[snap]['combat'])
            dev = self.dev(snap, n)
            result = decide(scores, best, original, incumbent, dev)
            prev = train[best if result['promote'] else 'parent']
            if result['promote']:
                incumbent, leader = dev, snap
            item = dict(snapshot=snap, variant=best, training=scores, development=dev,
                        **result, retained=leader)
            ledger.append(item)
            self.record(f'round-{n}.json', item)
            if self.pool:
                print(snap, best, dev['all'], result, 'retained',leader,flush=True)
        choice = select(leader, ledger)
        require(len(self.starts) == 33, 'missing development or train groups')
        self.record('selection.json', dict(baseline=original, rounds=ledger, **choice))
        model = self.models[choice['selected']]
        for k, obj in model.items():
            self.record(k+'.json', obj)
        seal = dict(weights=pin(canonical(model)), registration=sha256_file(self.out/'registered.json'),
                    files=self.files.copy(), starts={str(k):v for k,v in self.starts.items()})
        self.record('locked.json', seal)
        return model

    def evaluate(self, workers=None):
        # Always replay the whole training ledger with no arena, before opening the test.
        require(self.pool is None, 'selection must be locked first')
        actor = self.search()
        jobs = []
        for b,m,seed in self.cfg['evaluation']:
            for opp in TEST:
                for a,model in zip(ARMS,(self.models['base'],actor),strict=True):
                    for s in (0,1):
                        spec = dict(batch=b,layout=m,seed=seed,opponent=opp,arm=a,side=s)
                        jobs.append((spec,model,self.models[opp]))
        token = dict(lock=sha256_file(self.out/'locked.json'), groups=self.cfg['evaluation'])
        if workers:
            with (self.out/'opened.json').open('x') as f:
                json.dump(token, f)
            with ProcessPoolExecutor(workers) as executor:
                self.pool = executor
                rows = self.block('results', jobs)
            self.pool = None
        else:
            rows = self.block('results', jobs)
        require(read(self.out/'opened.json')==token and len(self.starts)==57, 'evaluation lock')
        result = dict(**summarize(self.cfg,rows), games=len(rows)*BATCH, raw=sha256_file(self.out/'results.jsonl'))
        if workers:
            write(self.out/'report.json', result)
        require(result==read(self.out/'report.json'), 'score drift')
        print(result['passed'], result['winMargins'], result['groups']['all/all/all/both'])
        return result


def native(out, season, dll, workers):
    from combat_block import run_arena
    require(dll.is_file() and not (out/'native.json').exists(), 'invalid temporary server')
    with (out/'native-started.json').open('x') as f:
        json.dump(dict(dll=sha256_file(dll), report=sha256_file(out/'report.json')),f)
    data,_ = run_arena(out, 'native', native_files(out), season.cfg['serverSeeds'], workers,
                       server_dll=dll, record_traj=False)
    write(out/'safety.json', check_native(data,out,dll,season.cfg))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase', choices=['train','evaluate','native','verify','selection'])
    p.add_argument('out',type=Path)
    p.add_argument('--server-dll',type=Path)
    p.add_argument('--workers',type=int,default=8)
    a = p.parse_args()
    out = a.out.resolve()
    if a.phase=='train':
        with (out/'started').open('x') as f:
            print(sha256_file(out/'registered.json'),file=f)
        with ProcessPoolExecutor(a.workers) as pool:
            Season(out,pool).search()
        return
    season = Season(out)
    require((out/'started').read_text().strip()==sha256_file(out/'registered.json'), 'changed registration')
    if a.phase=='selection':
        season.search()
        print('Selection replayed')
        return
    season.evaluate(a.workers if a.phase=='evaluate' else None)
    if a.phase=='native':
        native(out,season,a.server_dll.resolve(),a.workers)
    if a.phase=='verify':
        dll = out/'scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
        require(old_starts()==read(out/'history.json'), 'historical sampling changed')
        require(read(out/'native-started.json')==dict(dll=sha256_file(dll),report=sha256_file(out/'report.json'))
                and check_native(read(out/'native.json'),out,dll,season.cfg)==read(out/'safety.json'), 'safety drift')
        print('Replayed frozen season, selection, approval criteria and isolated safety checks')


if __name__ == '__main__':
    main()
