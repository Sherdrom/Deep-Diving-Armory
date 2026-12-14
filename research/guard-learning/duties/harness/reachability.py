"""Offline existence certificates for fixed, recorded room-duel conditions."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import sparring as s
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

duel = s.a.duel
SOURCE = '12c019a6940f00107ccb497ffd09cf65d2240dbfbd33af6f0758741b47d53127'
PROTOCOL = 'b8a135e835cb8e3b04cdc44dd9bba0b2198e111bc58683e57b51d217fa624f91'
LIMIT = 20_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def recorded(league, cross, spar):
    """Recompute recorded choices only. No samples from the held-out allocation."""
    require(digest(spar.read_bytes()) == SOURCE and duel.TURNS == 12, 'Wrong source or horizon')
    with ZipFile(spar) as z:
        s.c.sources(z.read('source.sha256'))
        raw = z.read('plan.json')
        require(digest(raw) == s.PLAN, 'Wrong dev manifest')
        plan = json.loads(raw)
        log = z.read('experiment/main/training.jsonl')
        report = json.loads(z.read('experiment/report.json'))
        trials = json.loads(z.read('experiment/main/search.json'))['trials']
        require(digest(log) == report['files']['training.jsonl'] and report['candidate'] is None
                and len(trials) == 17 and s.nominate(trials) is None, 'Wrong training evidence')
    ids, prior, actors = s.c.load(league)
    require(ids == plan['ids'] and digest(cross.read_bytes()) == plan['cross'], 'Wrong opponents')
    with TemporaryDirectory() as tmp, ZipFile(cross) as z:
        z.extractall(tmp, ['plan.json','protocol.md','delta.json','retired.json'])
        retired = s.c.exclusions(Path(tmp), prior)
        require(digest(encode(retired)) == plan['prior'] and len(retired) == 320, 'Retirement mismatch')
        pairs = [(g['active'][r], g['history'][r]) for row in z.read('results/evaluation.jsonl').splitlines()
                 for stream in json.loads(row)['streams'] for g in [stream['games']] for r in s.c.GENERATIONS]
        history = dict(pairs=len(pairs), paths=sum(x[1]!=y[1] for x,y in pairs),
                       outcomes=sum(x[0]!=y[0] for x,y in pairs),
                       extra=sum(x[0]!=-1 and y[0]==-1 for x,y in pairs),
                       lost=sum(x[0]==-1 and y[0]!=-1 for x,y in pairs))
    rows = list(map(json.loads, log.splitlines()))
    require([r['trial'] for r in rows] == list(range(17)) and all(len(r['games']) == 128 for r in rows),
            'Incomplete trials')
    seekers = [actors[s.l.SEEK]['active']] + [s.policy(t['weights']) for t in trials[1:]]
    cases, counts, positives = [], Counter(), []
    for i, (b,start,role,seed) in enumerate(s.cases(plan)):
        mover = actors[s.l.RUN][role]
        score, base = rows[0]['games'][i]
        result = duel.referee(b, start, base)
        meta = dict(index=i, board=duel.MAPS[i//64], dev=i//2%32, start=list(start), role=role,
                    version=ids[s.l.RUN][role], stream=seed, original=result)
        for k, (row, actor) in enumerate(zip(rows, seekers)):
            game = row['games'][i]
            counts['actions'] += s.verify(game, b, start, actor, mover, seed)
            trace = game[1]
            if score == 1 and k:
                continue
            for turn, ((u,v), (x,y)) in enumerate(zip(trace,trace[1:]), 1):
                options = [j for j in b.links[u] if j == y or (j == v and y == u)]
                if score != 1:
                    counts['miss_ticks'] += 1
                    counts['miss_legal_actions'] += len(b.links[u])
                    require(not options, 'Unexpected one-turn opportunity')
                elif turn == len(trace)-1:
                    require(x in options, 'Recorded positive was not detected')
                    positives.append(dict(**meta, turn=turn, pair=[x,y]))
        if score != 1:
            cases.append((meta, b, mover, base))
    require(len(cases) == 91 and len(positives) == 37 and counts['actions'] == report['actions'],
            'Disagreement with recorded controls')
    return cases, dict(counts=dict(counts), one_turn_opportunities=0, positives=positives, history=history)


def draws(seed):
    rng = Random(seed+'/r')
    return [rng.random() for _ in range(duel.TURNS)]


def search(b, start, mover, seed, limit=LIMIT):
    """BFS. Nodes store [seeker, complete runner trail, recorded next move, checked edges]."""
    require(0 <= limit <= LIMIT, 'Out of budget')
    u, v, goal = start
    randoms = draws(seed)
    nodes = [[u, (v,), None, []]]
    seen = {(u, (v,)): 0}
    parent = [None]
    count = 0
    for index, node in enumerate(nodes):
        if count == limit:
            return dict(status='unknown', nodes=nodes)
        u, trail, _, edges = node
        t = len(trail)
        view = duel.observe(b, trail, u, goal)
        y = node[2] = mover.choose(b, view, randoms[t-1])
        require(type(y) is int and y in view.legal, 'Illegal branch response')
        for x in sorted(b.links[u]):
            if count == limit:
                return dict(status='unknown', nodes=nodes)
            count += 1
            if x == y or (x == trail[-1] and y == u):
                edges.append([x, 'meet' if x == y else 'swap'])
                witness = [[x,y]]
                j = index
                while j is not None:
                    witness.append([nodes[j][0], nodes[j][1][-1]])
                    j = parent[j]
                return dict(status='reachable', nodes=nodes, witness=witness[::-1])
            if y == goal or t == duel.TURNS:
                edges.append([x, 'escape' if y == goal else 'timeout'])
                continue
            key = (x, trail+(y,))
            if key not in seen:
                seen[key] = len(nodes)
                nodes.append([x, key[1], None, []])
                parent.append(index)
            edges.append([x, seen[key]])
    return dict(status='unreachable', nodes=nodes)


def check(proof, b, start, mover, seed, base=None, limit=LIMIT):
    """Check only supplied states/edges. A negative certificate must be closed under every move."""
    nodes = proof['nodes']
    keys = [(u, tuple(trail)) for u,trail,_,_ in nodes]
    require(keys[0] == (start[0], (start[1],)) and len(set(keys)) == len(keys), 'Root or duplicate state')
    rng = Random(seed+'/r')
    tape = [rng.random() for _ in range(duel.TURNS)]
    parents, counts = [None], Counter()
    hit = None
    closed = True
    for i,(u,trail,y,edges) in enumerate(nodes):
        require(i < len(parents), 'Unattached state')
        if not edges:
            require(y is None, 'Uncharged expansion')
            closed = False
            continue
        require(closed and hit is None, 'Continued after cutoff')
        t, v = len(trail), trail[-1]
        view = duel.observe(b, tuple(trail), u, start[2])
        require(type(y) is int and y in view.legal and y == mover.choose(b,view,tape[t-1]), 'Bad branch action')
        legal = sorted(b.links[u])
        require([x for x,_ in edges] == legal[:len(edges)], 'Incomplete action order')
        closed = len(edges) == len(legal)
        counts['expanded'] += 1
        for x,dest in edges:
            require(hit is None and type(x) is int, 'Invalid edge after witness')
            counts['edges'] += 1
            if x == y or {x,y} == {u,v}:
                require(dest == ('meet' if x == y else 'swap'), 'Bad interception')
                hit = (i, x, y, dest)
            elif y == start[2] or t == duel.TURNS:
                require(dest == ('escape' if y == start[2] else 'timeout'), 'Bad terminal')
            else:
                require(type(dest) is int and 0 < dest <= len(parents) and dest < len(nodes)
                        and keys[dest] == (x,tuple(trail)+(y,)), 'Bad child or history')
                if dest == len(parents):
                    parents.append(i)
                else:
                    counts['merged'] += 1
            counts[dest if type(dest) is str else 'live'] += 1
    require(len(parents) == len(nodes) and counts['edges'] <= limit <= LIMIT, 'Invalid proof size')
    status = 'reachable' if hit else 'unreachable' if closed else 'unknown'
    require(proof['status'] == status and (status != 'unknown' or counts['edges'] == limit), 'Unproven verdict')
    result = dict(status=status, edges=counts['edges'], states=len(nodes), expanded=counts['expanded'],
                  merged=counts['merged'], escapes=counts['escape'], timeouts=counts['timeout'])
    if hit:
        j,x,y,terminal = hit
        trace = [[x,y]]
        while j is not None:
            trace.append([keys[j][0],keys[j][1][-1]])
            j = parents[j]
        trace.reverse()
        require(proof['witness'] == trace and duel.referee(b,start,trace) == terminal, 'Bad witness')
        history, fresh = (), Random(seed+'/r')
        for (u,v),(_,y) in zip(trace,trace[1:]):
            history += (v,)
            require(y == mover.choose(b,duel.observe(b,history,u,start[2]),fresh.random()), 'Witness replay')
        result.update(terminal=terminal, turns=len(trace)-1, witness=trace)
        if base is not None:
            change = next(i for i,(p,q) in enumerate(zip(trace,base)) if p[0] != q[0])
            response = next((i for i,(p,q) in enumerate(zip(trace,base)) if p[1] != q[1]), None)
            require(change > 0 and (response is None or response > change), 'Invalid divergence timing')
            result.update(first_change=change, first_response=response, original_trace=base)
    else:
        require('witness' not in proof, 'Spurious witness')
    return result


def totals(rows):
    groups = {}
    for row in rows:
        board, role, result = (row[k] for k in ('board','role','original'))
        for key in ('all',board,role,result,board+'/'+role,board+'/'+role+'/'+result):
            data = groups.setdefault(key, dict(reachable=0, unreachable=0, unknown=0, edges=0))
            data[row['status']] += 1
            data['edges'] += row['edges']
    return groups


def run(folder, archives, verify):
    require(digest((folder/'protocol.md').read_bytes()) == PROTOCOL, 'Changed protocol')
    s.c.sources((folder/'source.sha256').read_bytes())
    cases, evidence = recorded(*archives)
    require(evidence == read(folder/'recorded.json'), 'Recorded controls changed')
    store = folder/'proofs'
    if not verify:
        store.mkdir()
    rows = []
    for meta,b,mover,base in cases:
        path = store/('%03d.json' % meta['index'])
        start, seed = meta['start'], meta['stream']
        if not verify:
            proof = search(b, start, mover, seed)
            s.l.write(store, path.name, proof)
        raw = path.read_bytes()
        checked = check(json.loads(raw), b, start, mover, seed, base)
        rows.append(dict(**meta, **checked, proof=digest(raw)))
    report = dict(source=SOURCE, protocol=PROTOCOL, groups=totals(rows), cases=rows)
    require(len(list(store.iterdir())) == 91 and report['groups']['all']['edges'] <= 1_820_000, 'Budget or case count')
    if verify:
        require(read(folder/'report.json') == report, 'Certificate and report disagree')
    else:
        s.l.write(folder, 'report.json', report)
    return report['groups']['all']


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('folder', 'league', 'cross', 'sparring'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    print(encode(run(args.folder, (args.league,args.cross,args.sparring), args.verify)).decode(), end='')
