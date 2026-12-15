"""Translate engine waves into bounded leases; a process is never itself a batch."""
import importlib.util
from pathlib import Path
import subprocess
import sys

from controller import require, digest, read

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('engine_run', ROOT/'resident/run.py')
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)

BENCH_REQUEST = 'd5426e1ae839ad7a8b2f495d321e041f7b908dfa36a8373256d025a3634b5614'
BENCH_SUMMARY = '59308353e2a64b5d0016d24ad5bbc2022ec40a332e05f063a56661bba37dcc05'


def topology(mode, training):
    waves, cap = engine.schedule(mode)
    # 129 freezes two one-shot learner processes. The existing warm workers only speak N.
    require(not training or mode == 'duo', 'no resident learner protocol')
    return dict(mode=mode, waves=waves, maxGamesPerProcess=cap,
                maxParallel=max(map(len, waves)), policy='L' if training else 'N')


class Wave:
    """Per-slot release barrier; never identify a slot by its completion order."""
    def __init__(self, assignments, cap):
        require(1 <= len(assignments) <= 2 and cap in (1, 2), 'worker budget')
        ids = [game for games in assignments.values() for game in games]
        require(len(ids) == len(set(ids)) == cap*len(assignments) and
                all(len(games) == cap for games in assignments.values()), 'game budget')
        self.assignments = assignments
        self.workers = {}
        self.done = set()
        self.results = {}

    def accept(self, slot, pid, ordinal, game, summary, *, released):
        require(slot in self.assignments and slot not in self.done and pid > 0, 'worker')
        require(pid == self.workers.get(slot, pid) and
                all(other == slot or p != pid for other, p in self.workers.items()), 'worker identity')
        games = self.assignments[slot]
        require(0 <= ordinal < len(games) and game == games[ordinal] and game not in self.results
                and (ordinal == 0 or games[ordinal-1] in self.results), 'wrong or repeated game')
        require(released is True, 'unreleased game')
        self.workers[slot] = pid
        self.results[game] = summary

    def retire(self, slot, pid, clean):
        require(clean is True and self.workers.get(slot) == pid and slot not in self.done and
                all(game in self.results for game in self.assignments[slot]), 'unfinished worker')
        self.done.add(slot)

    def collect(self):
        require(self.done == set(self.assignments), 'incomplete wave')
        return [self.results[game] for games in self.assignments.values() for game in games]


def training_wave(games, rows, cleanup):
    workers, = topology('duo', True)['waves']
    wave = Wave(dict(zip(workers, [[game] for game in games])), 1)
    require(len(cleanup) == len(rows) == len(games) == len(workers), 'training width')
    for row in rows:
        require(row['slot'] in (0, 1), 'slot')
        slot = workers[row['slot']]
        wave.accept(slot, row['pid'], 0, row['game'], row, released=row['closed'] >= row['issued'])
    for entry in cleanup:
        require(entry['slot'] in ('P1', 'P2'), 'recovery slot')
        slot = workers[int(entry['slot'][1])-1]
        wave.retire(slot, entry['pid'], entry['deleted'] is True and entry['absent'] is True
                    and entry['exited'] == 0)
    return wave.collect()


def resident_check(folder):
    """Use the frozen independent auditor and the same wave API on historical N jobs."""
    request = read(folder/'pending/request.json', BENCH_REQUEST)
    summary = read(folder/'summary.json', BENCH_SUMMARY)
    script = folder/'pending/source/audit.py'
    # Only execute the known reader and its pinned sibling sources.
    require((folder/'pending/source').resolve() == folder/'pending/source', 'source location')
    sources = folder/'pending/source'
    actual = {p.name:digest(p.read_bytes()) for p in sources.iterdir() if p.is_file()}
    expected = {key[7:]:v for key,v in request['files'].items() if key.startswith('source/')}
    require(actual == expected and all(p.is_file() and not p.is_symlink()
                                       for p in sources.iterdir()), 'reader sources')
    raw = subprocess.run([sys.executable, '-I', '-B', str(script)], check=True,
                         stdout=subprocess.PIPE, timeout=300).stdout
    require(digest(raw) == BENCH_SUMMARY and summary['status'] == 'PASS'
            and summary['training'] is False and summary['updates'] == 0, 'engine audit')
    spec = topology(request['mode'], False)
    cap = spec['maxGamesPerProcess']
    require(request['groups'] == spec['waves'] and request['cap'] == cap
            and request['training'] is False and request['model'] is None, 'N deployment')
    ordered = []
    pids = []
    for group in spec['waves']:
        wave = Wave({label:request['table'][label]['keys'] for label in group}, cap)
        for label in group:
            out = folder/'output'/label
            result = read(out/'result.json')
            pid = result['pid']
            pids.append(pid)
            require(result['authorized'] is False and result['updates'] == 0
                    and result['cursor'] is None, 'training data in resident check')
            for record in result['decisions']:
                index = record['index']
                ack = read(out/f'release{index}.json')
                prefix = read(out/f'prefix{index}.json')
                ok = (record['retained'] == 0 and all(c['alive'] == 0 for c in record['cohorts'])
                      and prefix['beforeAck'] is True and prefix['pid'] == pid
                      and record['offer'] == ack['offer'] == prefix['offer']
                      and record['stats']['draws'] == 0)
                wave.accept(label, pid, index, record['job'], record, released=ok)
            wave.retire(label, pid, result['exit'] == 0 and result['deleted'] is True
                        and result['status'] == 'PASS')
        ordered.extend(wave.collect())
    require(len(ordered) == summary['jobs'] and sorted(pids) == sorted(summary['workers']),
            'resident totals')
    return dict(status='CHECKED_N_ONLY', processes=len(pids), games=len(ordered),
                concurrentWaves=sum(len(g)>1 for g in spec['waves']), cap=cap,
                trainable=0, updates=0)
