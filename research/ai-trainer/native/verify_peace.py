"""Run isolated production outpost regressions on macOS, without sparring or training."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import tempfile

from eval_outpost import compile_outpost_probe, run_batch
from evaluate import fixture
from stage import DLL, MOD, check, sha

CASES = [('deep_frozen_armory', 'hidden'), ('deep_frozen_armory', 'retry'),
         ('deep_close_combat_4', 'gone'), ('deep_103_shipyard', 'hidden')]


def verify(row):
    case = row['job']['map'], row['job']['peace']
    check(row['opening'] == row['defendersAlive'] == 3, f'{case} invalid contact or casualties')
    check(row['yielded'] and row['retained'] and row['blocked'], f'{case} emergency, order or blocked trip ignored')
    if case[1] != 'gone':
        check(any(s['sight'] for s in row['contact']), f'{case} no line of sight on return')
        check(0 < row['reacquired'] <= 60, f'{case} failed re-engagement')
    else:
        crossing = row['crossing']
        check(crossing[-1]['room'] == 114 and any(s['ladder'] == 196 and s['objective'] == 'AIObjectiveGoTo'
                                                 for s in crossing),
              f'{case} failed ascent from bilge to deck')
    by_guard = defaultdict(list)
    for s in row['samples']:
        by_guard[s['ID']].append(s)
    check(len(by_guard) == 3, f'{case} roster mismatch')
    for actor, samples in by_guard.items():
        label = f"{case} {actor} {samples[-1]['behavior']}"
        check([s['f'] for s in samples] == list(range(0, 8101, 30)), f'{label} sampling gap')
        # Timers start at the last real cue, which may occur after the initial loss of sight.
        quiet = [s for s in samples if s['f'] >= 4500 and not s['alert'] and not s['visible']]
        check(len(quiet) >= 80 and quiet[-1]['f'] == 8100, f'{label} failed to settle')
        idle = [s for s in quiet if s['objective'] == 'AIObjectiveIdle']
        check(len(idle) >= 60, f'{label} idle starved')
        check(all(s['action'] == 'Guard' and not s['order'] and not s['fight'] and
                  s['objective'] != 'AIObjectiveCombat' for s in quiet), f'{label} stale combat')
        check(quiet[-1]['sent'] > quiet[0]['sent'] and all(s['room'] == s['radio'] for s in quiet),
              f'{label} absent or stale room reports')
        rooms = {s['room'] for s in idle} - {None}
        if samples[-1]['behavior'] == 'Patrol':
            check(len(rooms) > 1, f'{label} never patrolled')
            if case[1] == 'gone':
                escape = [s for s in samples if s['f'] >= 65*60]
                check(escape[0]['room'] == 155 and any(s['ladder'] == 591 and s['climbing'] for s in escape)
                      and rooms - {155}, f'{label} did not climb out of the lower airlock')
        anchor = None
        for s in samples:
            if s['alert'] or not s['climbing'] or s['objective'] != 'AIObjectiveIdle':
                anchor = None
            elif anchor is None or (s['x']-anchor['x'])**2 + (s['y']-anchor['y'])**2 >= 30**2:
                anchor = s
            else:
                check(s['f'] - anchor['f'] < 600, f'{label} stuck climbing for 10s')
        print(label, 'idle', len(idle), 'quiet', len(quiet), 'rooms', len(rooms))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll', type=Path, default=MOD / DLL)
    parser.add_argument('--out', type=Path, help='Optional raw observations and engine/DLL identity')
    args = parser.parse_args()
    jobs = [dict(fixture(name, 27255), mixed=kind == 'gone', arm='neural', peace=kind) for name, kind in CASES]
    digest = sha(args.dll)
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='dda-peace-check-') as folder:
        tmp = Path(folder).resolve()
        engine = compile_outpost_probe(tmp)
        rows = run_batch(tmp, [(args.dll, jobs)], 120)
    check(digest == sha(args.dll) and [r['job'] for r in rows] == jobs, 'changed DLL or wrong job sequence')
    if args.out:
        args.out.write_text(json.dumps(dict(engine=engine, dll=digest, rows=rows)) + '\n')
    for row in rows:
        verify(row)
    print('PASS', engine, digest)


if __name__ == '__main__':
    main()
