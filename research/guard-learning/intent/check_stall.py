"""Read the frozen extension against two registered development streams without acting."""
import argparse
from collections import Counter
import math
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import PUBLICATION
from .head import Head
from .model import ROUTE, check, dump, head_bounds, load, parse, sha
from .session import Access, LEGACY, RENEW, Session
from .stall import HEAD, THRESHOLD, Watch, windows
from .transfer import FROZEN, replay_games

QUAD = '77588c75fd690dd55fea640be4d3d9eca9caaec6cbd3fb4b72ccd763494fd5a1'
FIT = '66b98ad0e8823e663cdcf7b69bde162df4e7ee8b7b4b03f9d441d7e5daa57fb8'


def quad_bank(folder):
    raw = (folder/'manifest.json').read_bytes()
    check(sha(raw) == QUAD, 'quad manifest digest')
    manifest = parse(raw)
    src = manifest['source']
    check(manifest['schema'] == 'intent-quad/1' and manifest['split'] == 'replay-only' and
          (src['publication'], src['model'], src['step'], src['opening']) ==
          (PUBLICATION, ROUTE, 219, 27255), 'quad publication')
    entries = manifest['games']
    check(len({e['game'] for e in entries}) == 100 and
          [(e['group'], e['slot'], e['index'], e['source']['step']) for e in entries] ==
          [(g, s, i, 219+i) for g in 'AB' for s in 'ab' for i in range(25)], 'quad census')
    return replay_games(folder, manifest)


def checked_branch(parent, folder):
    obj = load(parent.read_bytes(), FROZEN)
    fit = (folder/'fit.json').read_bytes()
    check(sha(fit) == FIT, 'stall fit')
    meta = parse(fit)
    pins = meta['files']
    check(all(sha((folder/n).read_bytes()) == pin for n, pin in pins.items()), 'branch files')
    ext = Head.restore(obj, (folder/'stall.json').read_bytes(), pins['stall.json'])
    model = load(ext.export(), pins['expanded.json'])
    check(ext.name == HEAD and ext.detach() == obj, 'parent drift')
    return model, meta['positive']/meta['total']


def predict(game, model):
    # Lock proposals on enter. Actual outcomes first enter the record in complete().
    session = Session(game.key, model)
    watches = {s: Watch(game.key, s) for s in game.sequences}
    proposed = {}
    for i, (obs, outcome) in enumerate(game.calls):
        ticket = session.begin(obs)
        check(session.action(ticket, Access(True, True)) == LEGACY, 'observer override')
        watch = watches[obs.seat]
        choice = watch.consider(ticket, Access(True, True), experiment=True)
        proposed[i] = (ticket.probability(HEAD), choice == RENEW)
        session.complete(ticket, outcome)
    session.end()
    _, refs = windows(game)
    check({i for i, (_, yes) in proposed.items() if yes} ==
          {r.index for r in refs if proposed[r.index][0] >= THRESHOLD}, 'offline/online proposals')
    return [dict(game=game.key, frame=game.calls[r.index][0].frame, **r._asdict(),
                 probability=proposed[r.index][0], alarm=proposed[r.index][1]) for r in refs]


def section(rows, prior):
    first = {}
    for r in rows:
        if r['alarm']:
            first.setdefault(r['game'], r)
    seen = [r for r in rows if r['label'] is not None]
    alarms = [r for r in seen if r['alarm']]
    others = [r for r in seen if not r['alarm']]
    hits = sum(r['label'] for r in alarms)
    misses = sum(r['label'] for r in others)
    n = len(seen)
    return dict(windows=len(rows), status=Counter(r['status'] for r in rows),
                complete=n, positive=hits+misses, proposals=sum(r['alarm'] for r in rows),
                firstByGame=first, alarms=len(alarms), hits=hits,
                alarmRate=hits/len(alarms) if alarms else None,
                quietRate=misses/len(others) if others else None,
                separates=bool(alarms and others and hits*len(others) > misses*len(alarms)),
                highest=max((r['probability'] for r in rows), default=None),
                brier=math.fsum((r['probability']-r['label'])**2 for r in seen)/n if n else None,
                constant=math.fsum((prior-r['label'])**2 for r in seen)/n if n else None)


def evaluate(parent, folder, data):
    model, prior = checked_branch(parent, folder)
    bounds = head_bounds(model, HEAD, THRESHOLD)
    games = quad_bank(data)
    records = [[r for game in group for r in predict(game, model)]
               for group in (games[:50], games[50:])]
    groups = {k: section(rows, prior) for k, rows in zip('AB', records)}
    total = section(records[0]+records[1], prior)
    passed = (bounds['belowPossible'] and bounds['aboveOrEqualPossible'] and
              total['complete'] > 0 and total['brier'] < total['constant'] and
              all(r['separates'] for r in groups.values()))
    return dict(schema='stall-check/1', manifest=QUAD, fit=FIT, model=sha(dump(model)),
                trainingRate=prior, bounds=bounds, byGroup=groups, total=total,
                passed=passed, control=False, trace=sha(dump(records)))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('parent', type=Path)
    p.add_argument('folder', type=Path)
    p.add_argument('data', type=Path)
    args = p.parse_args()
    print(dump(evaluate(args.parent, args.folder, args.data)).decode(), end='')
