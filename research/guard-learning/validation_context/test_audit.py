"""Hand-authored, in-memory fixtures only. Never construct a grant or access a launch path."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
from alignment import Graph, count_request, counters, draw_at, encode, join, key, replay, sha, summarize


LAYOUT = dict(ids=[11, 13, 19, 23, 29, 31, 37, 41, 43],
              links=[[1], [0, 2], [1, 3], [2, 4], [3, 5], [4], [7], [6], []])
VERIFY = b'raise AssertionError("do not execute the archive")\n'
INTERFACE = dict(observer={'verify.py': sha(VERIFY)}, upstream='synthetic', dda='test')
API = key(INTERFACE)
REG = dict(set='synthetic-only')
ENGINE = {'Probe.dll': key('no executable'), 'test': key('no layout')}
DEPLOY = [dict(episode=None, seed=n, opening=f'static-{n}', geometry='chain', sub=ENGINE['test'],
               start=dict(sub_path='test')) for n in audit.SEEDS]
STUB = dict(base=[0.]*6, theta=[0.]*64, step=1)
# Fixed test vectors from the first 13 hex digits of SHA-256, independently of the reader.
# Counter 2 falls inside the second interval of a five-way tie in each fixture.
DRAWS = {
    'synthetic-a-024': [.7894591580062235, .8397757103538305, .21691270350697256],
    'synthetic-a-17': [.1581312860910965, .2396243164684736, .20091552927591783],
    'synthetic-b-00': [.5883539556471907, .5422989060965869, .37752182397379996],
    'synthetic-b-19': [.377258358658893, .2618175557436452, .3762134031914718],
}


def jsonl(entries):
    return b''.join(map(encode, entries))


def tapes(job, binding, pid):
    game = job['episode']
    ev, raw, side, joined = [], [], [], []
    ids = [5, 6, 7]

    def event(tick, kind, **data):
        ev.append(dict(game=game, tick=tick, pid=pid, kind=kind, data=data))
        return len(ev)

    def row(t, channel, **data):
        raw.append(dict(episode=game, frame=t, ordinal=len(raw)+1, channel=channel, data=data))
        return len(raw)

    event(0, 'binding', **binding)
    event(0, 'graph', **LAYOUT)
    event(0, 'stage', ids=ids)
    event(0, 'life_start', episode=game, rule='n8-single-life/1', ids=ids)
    row(0, 'starts', ids=ids[:2], episode=game)
    # Three components: isolated 43, edge 37--41, and 11--13--19--23--29--31.
    # Slots share frame 1. Empty at h0 consumes a counter, but not an execution.
    cases = [(0, 1, 1, 43, [], [], [], [], -1),
             (1, 1, 1, 37, [41], [1], [1], [60], 0),
             (0, 2, 2, 19, [11, 13, 23, 29, 31], [2, 1, 1, 2, 3], [1, 2, 2, 2, 1],
              [137, 185, 200, 185, 137], 1)]
    for k, (s, call, t, origin, legal, dist, degree, amounts, index) in enumerate(cases):
        draw = DRAWS[game][k]
        seat = 'h'+str(s)
        ticket = dict(game=game, seat=seat, call=call, seq=1, frame=t)
        context = dict(ticket, origin=origin, legal=legal, opening=job['opening'], geometry=job['geometry'])
        rows = [dict(id=i, values=[0, 0, 0, 1/d, 0, m/5]) for i, d, m in zip(legal, dist, degree)]
        wire = encode(dict(context=context, packet=dict(version='route-descriptor/1', rows=rows))).decode().strip()
        ticket['binding'] = sha(wire.encode())
        row(t, 'enter', seat=seat, call=call, origin=origin)
        row(t, 'before', seat=seat)
        line = row(t, 'route_inputs', wire=wire, binding=ticket['binding'])
        target = legal[index] if legal else 0
        row(t, 'ranks', seat=seat, frame=t, seq=1, id=ids[s], room=origin, legal=legal,
            pick=dict(actual=target))
        if legal:
            row(t, 'execution', seat=seat, seq=1, legal=legal, goal=target, origin=origin)
        row(t, 'return', seat=seat, call=call, target=target or None)
        sample = dict(counter=k, draw=draw, index=index, scores=[0.]*len(legal),
                      probabilities=[1./len(legal) for _ in legal])
        event(t, 'life_request', slot=s, id=ids[s], seq=1)
        p = event(t, 'proposal', ticket=ticket, sample=sample, mask=[True]*len(legal))
        c = event(t, 'choice', source='frozen-six/1', n=k+1, ticket=ticket, index=index, target=target)
        item = dict(ticket, ordinal=k+1, schema='route-reach6-side/1', graph=sha(encode(LAYOUT)[:-1]),
                    reach=[x/480 for x in amounts])
        side.append(item)
        joined.append(dict(ticket=ticket, line=k+1, proposal=p, choice=c, input=line,
                           sample=key(sample), column=key(item)))
    row(3, 'enter', seat='h0', call=3, origin=19)
    row(3, 'return', seat='h0', call=3, target=13)
    row(3, 'execution', seat='h0', seq=2, legal=None, goal=13)
    row(30, 'closure', episode=game, counts=dict(h0=2, h1=1), lost=False, end=30)
    row(30, 'positions')
    event(30, 'life_endpoint', terminal=True, decisions=3)
    i = job['ordinal']
    seal = dict(index=i, episode=game, rows=3, name=f'reach{i}.jsonl', sha=sha(jsonl(side)),
                api=API, job=key(job), detached=True)
    event(30, 'reach_seal', **seal)
    event(30, 'before_clear')
    event(30, 'round_end', cursor=3)
    proof = dict(schema='reach6-join/1', seal=seal, graph=key(LAYOUT), packet=job['packet'],
                 counts=dict(requests=3, noRankReturns=1, resumed=1), candidates=6,
                 joined=key(joined), trainingDraws=0, updates=0, trainable=False, authorized=False)
    return ev, raw, side, proof


def lane_files(files, lane, step, damage):
    model = dict(STUB, step=step)
    publication = dict(file=f'resident-finished-000{step}-{lane*16}.json', step=step,
                       pin=key('test'), receipt=key('test'), state=key('test'), model=key(model))
    arm = dict(role='L', published=publication)
    pid = 100+step
    jobs, deployed = [], []
    folder = f'output/{lane}/'
    for i, dep in enumerate(DEPLOY):
        game = {'a': ('synthetic-a-024', 'synthetic-a-17'),
                'b': ('synthetic-b-00', 'synthetic-b-19')}[lane][i]
        domain = 'native-eval/1/'+game
        packet = dict(schema='eval-weights/1', domain=domain, step=step,
                      weights=encode(model).decode(), game=game, index=i, model=key(model))
        files[folder+f'packet{i}.json'] = encode(packet)
        deployed.append(dict(dep, episode=game))
        jobs.append(dict(schema='route-context-job/1', episode=game, ordinal=i, arm='L',
                         opening=dep['opening'], geometry=dep['geometry'], source='frozen-six/1',
                         stream=dict(domain=domain,start=0), packet=key(packet), trainable=False, authorized=False))
    docs = dict(plan=dict(jobs=jobs), jobs=deployed, permit=dict(dummy=lane))
    worker = dict(keys=[j['episode'] for j in jobs], **{k: key(v) for k, v in docs.items()})
    docs['freeze'] = dict(name=lane, engineStarts=1, engine=key(ENGINE), host='test',
                          entry=ENGINE['Probe.dll'], observer='test')
    for name, value in docs.items():
        files[folder+name+'.json'] = encode(value)
    ev, rt, decisions, capture = [], [], [], {}
    for i, j in enumerate(jobs):
        bind = dict(index=i, episode=j['episode'], job=key(j), deployment=key(deployed[i]),
                    permit=worker['permit'], plan=worker['plan'], cursor=0,
                    source=j['source'], packet=j['packet'], authorized=False)
        events, raw, side, proof = tapes(j, bind, pid)
        if lane == 'a' and i == 1 and damage:
            damage(events, raw, side)
            # Refresh the raw transport, claim-independent inventory and observer seal.
            seal = next(x['data'] for x in events if x['kind'] == 'reach_seal')
            seal['sha'] = proof['seal']['sha'] = sha(jsonl(side))
        ev.extend(events)
        rt.extend(raw)
        capture[f'reach{i}.jsonl'] = jsonl(side)
        decisions.append(dict(index=i, job=j['episode'], retained=0, evaluation=dict(pid=pid),
                              guard=dict(fault=False), reach=proof))
    files[folder+'result.json'] = encode(dict(decisions=decisions))
    capture.update({'events.jsonl': jsonl(ev), 'runtime.jsonl': jsonl(rt)})
    for name, data in capture.items():
        files[folder+'capture/'+name] = data
    receipt = dict(rounds=[d['reach'] for d in decisions], raw={k: sha(v) for k,v in capture.items()})
    return arm, receipt, worker, dict(worker, freeze=key(docs['freeze']))


def fixture(damage=None, *, fake=False):
    files, arms, lanes, workers, table = {}, {}, {}, {}, {}
    for step, lane in enumerate('ab', 1):
        lanes[lane], arms[lane], workers[lane], table[lane] = lane_files(files, lane, step, damage)
    e = dict(schema='route-context-draft/1', run='ctx0123456789ab', seeds=audit.SEEDS, allow=key(REG),
             registry=REG, lanes=lanes, training=False, holdout=False, updates=0,
             template=dict(build='test'), code='synthetic', engineRandomnessLocked=False)
    m = dict(schema='route-context-source/1', fixture=fake, evaluation=key(e), api=INTERFACE,
             workers=workers, readers={'evalspec.py': sha(VERIFY)}, managed={},
             training=False, authorized=False, updates=0)
    build = dict(entry=ENGINE['Probe.dll'], host='test', observer='test', registered={})
    files.update({'pending/eval.json': encode(e), 'pending/observation.json': encode(m),
                  'pending/build.json': encode(build), 'pending/engine.json': encode(ENGINE),
                  'pending/source/evalspec.py': VERIFY})
    req = dict(schema='route-context-release/1', training=False, updates=0, mode='pair', cap=2,
               delay=4, groups=[['a', 'b']], model='frozen-eval/1', observation=key(m), evaluation=key(e),
               table=table, helper='test', files={k: sha(v) for k,v in audit.under(files, 'pending/').items()})
    # Test-only, expired values. Test anchors intentionally differ from every production anchor.
    auth = key(dict(schema='route-context-approval/1', run=e['run'], request=key(req),
                    observation=key(m), evaluation=key(e), allow=e['allow'], seeds=e['seeds'],
                    lanes=lanes, engineStarts=2, games=4, delay=4, retries=0,
                    training=False, holdout=False, updates=0, expires=2))
    claim = dict(schema='route-context-consumption/1', run=e['run'], request=key(req),
                 approval=auth, at=1, expires=2)
    files.update({'pending/request.json': encode(req), 'context-claim.json': encode(claim)})
    receipt = dict(schema='route-context-audit/1', status='DIAGNOSTIC_ONLY', request=key(req),
                   observation=key(m), api=API, arms=arms, authorized=False, trainable=False,
                   trainingEligible=False, holdout=False, updates=0, trainingDraws=0,
                   native=dict(claim=key(claim), approval=auth, entry=build['entry'], summary=key('stub')))
    payload = {'run/'+k:v for k,v in files.items()}
    payload.update({'receipt.json': encode(receipt), 'verify.py': VERIFY})
    payload['SHA256SUMS'] = ''.join(f'{sha(x)}  {n}\n' for n,x in payload.items()).encode()
    b = BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        for name, value in payload.items():
            z.writestr('evidence/'+name, value)
    return BytesIO(b.getvalue()), sha(b.getvalue()), key(req), auth


def synthetic(*args):
    with patch.multiple(audit, ALLOW=key(REG), API=API, CONTRACT=sha(VERIFY),
                        DEPLOYED=list(map(key, DEPLOY))):
        return audit.review(*args)


def data(rows, kind):
    return next(x['data'] for x in rows if x.get('kind', x.get('channel')) == kind)


class ReviewTests(unittest.TestCase):
    def test_pair(self):
        r = synthetic(*fixture())
        self.assertTrue(r['prngRegenerated'])
        t = r['totals']
        self.assertEqual([t[k] for k in ('requests', 'candidates', 'empty', 'forced', 'multi',
                                      'noRankReturns', 'resumed', 'possiblePairs')], [12,24,4,4,4,4,4,40])
        self.assertEqual([t[k] for k in ('sixChosenTied', 'sevenChosenTied', 'resolvedTiedPairs')], [4,0,4])
        self.assertEqual(t['sixTiedPairsRate'], .1)
        self.assertEqual([x['totals']['multi'] for x in r['openings']], [2, 2])
        for arm in r['lanes'].values():
            self.assertEqual(arm['totals']['sixWithDuplicates'], 2)
            for row in arm['rounds']:
                self.assertEqual(row['seats']['h0']['multi'], 1)
                self.assertIsNone(row['seats']['h1']['sixChosenTiedRate'])

    def test_scope_and_pins(self):
        with self.assertRaisesRegex(ValueError, 'opening registry|draft'):
            audit.review(*fixture())
        with self.assertRaisesRegex(ValueError, 'observer scope'):
            synthetic(*fixture(fake=True))
        for i, pin in enumerate(['ZIP SHA','REQUEST','claim binding'], 1):
            args = list(fixture())
            args[i] = '0'*64
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, pin):
                synthetic(*args)

    def test_clock_and_roster(self):
        cases = [
            ('stage identity', lambda ev,r,s: data(ev,'stage').update(ids=[5,8,7])),
            ('runtime episode', lambda ev,r,s: r[3].update(episode='synthetic-a-0')),
            ('event owner', lambda ev,r,s: ev[5].update(pid=11)),
            ('closure counts', lambda ev,r,s: data(r,'closure').update(lost=True)),
            ('runtime truncation', lambda ev,r,s: r.pop()),
            ('outer call', lambda ev,r,s: data(r,'enter').update(call=2)),
            ('execution number', lambda ev,r,s: data(r,'execution').update(seq=2)),
            ('rank binding', lambda ev,r,s: data(r,'ranks').update(id=6)),
            ('request actor', lambda ev,r,s: data(ev,'life_request').update(slot=1)),
            ('host ticket', lambda ev,r,s: data(ev,'proposal').update(mask=[False])),
            ('wire hash', lambda ev,r,s: data(r,'route_inputs').update(wire='{}')),
            ('actual', lambda ev,r,s: data(ev,'choice').update(target=37)),
            ('counter', lambda ev,r,s: data(ev,'proposal')['sample'].update(counter=3)),
            ('draw', lambda ev,r,s: data(ev,'proposal')['sample'].update(draw=0)),
            ('draw mismatch', lambda ev,r,s: data(ev,'proposal')['sample'].update(draw=.23)),
            ('executed target', lambda ev,r,s: data(r,'execution').update(goal=11)),
            ('choice order', lambda ev,r,s: ev.pop(5)),
            ('side/runtime/request count', lambda ev,r,s: s.pop()),
            ('seventh column', lambda ev,r,s: s[-1]['reach'].__setitem__(1, .45)),
            ('seventh column', lambda ev,r,s: s[0].update(graph='0'*64)),
            ('seventh column', lambda ev,r,s: s[1].update(game='synthetic-a-0')),
            ('seventh column', lambda ev,r,s: s.reverse()),
            ('seventh column', lambda ev,r,s: s.__setitem__(1,s[0])),
            ('seventh column', lambda ev,r,s: s[0].update(seat='h1')),
        ]
        for reason, damage in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                synthetic(*fixture(damage))

    def test_unresolved_and_partial(self):
        c = counters()
        x = [1,0,0,1,0,.2]
        count_request(c, [x]*3, [.5,.5,.25], 1)
        count_request(c, [x]*3, [.5,.5,.25], 2)
        count_request(c, [x, x, x[:-1]+[.20000000000000004]], [.5]*3, 2)
        t = summarize(c)
        self.assertEqual((t['sixTiedPairs'], t['sevenTiedPairs']), (7,3))
        self.assertEqual((t['sixChosenTied'], t['sevenChosenTied']), (2,1))
        self.assertEqual(t['sevenWithDuplicates'], 3)
        self.assertIsNone(summarize(counters())['sixTiedPairsRate'])

    def test_six_hop_cutoff_and_order(self):
        g = Graph(dict(ids=list(range(1,10)),
                       links=[[j for j in (i-1,i+1) if 0 <= j < 9] for i in range(9)]))
        self.assertEqual(g.reach[1], (60+30+20+15+12+10)/480)
        self.assertEqual(list(g.rooms[1]), [2,3,4,5,6,7])
        with self.assertRaisesRegex(ValueError, 'candidate order'):
            g.column(1,[3,2,4,5,6,7],[])
        graph = deepcopy(LAYOUT)
        graph['links'][0] = []
        with self.assertRaisesRegex(ValueError, 'adjacency'):
            Graph(graph)

    def test_scores_and_cdf(self):
        # tanh(log(3)/2)=1/2, one residual weight and two options.
        import math
        w = [0.]*64
        w[0], w[56] = math.log(3)/2, 2
        m = dict(STUB, theta=w)
        rows = [[1,0,0,0,0,0], [0]*6]
        s = dict(counter=5, draw=.1574828677872958, index=0, scores=[1,0],
                 probabilities=[math.e/(math.e+1), 1/(math.e+1)])
        self.assertEqual(replay(m, 'synthetic-toy1', 5, rows, s, 'test'), 0)
        for change, why in [(dict(scores=[1,1]),'scores'), (dict(index=1),'index'),
                            (dict(draw=.15748286778729584),'draw mismatch'),
                            (dict(probabilities=[.7,.3]),'probabilities')]:
            with self.assertRaisesRegex(ValueError, why):
                replay(m, 'synthetic-toy1', 5, rows, dict(s,**change), 'test')

    def test_draw_is_bound_to_episode_and_counter(self):
        for game, expected in DRAWS.items():
            self.assertEqual([draw_at(game, i) for i in range(3)], expected)
        sample = dict(counter=0, draw=DRAWS['synthetic-a-024'][0], index=0)
        # Even a forced choice must reject a draw from the adjacent episode.
        with self.assertRaisesRegex(ValueError, 'draw mismatch'):
            replay(STUB, 'synthetic-a-17', 0, [[0]*6], sample, 'test')


if __name__ == '__main__':
    unittest.main()
