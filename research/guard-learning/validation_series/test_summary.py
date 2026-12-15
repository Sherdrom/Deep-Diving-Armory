"""Synthetic checks and opt-in integration with two pinned closed archives."""
import argparse
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import summary as s

FIRST_WAVE = OLD = None


def header(wave):
    auth = dict(plan=s.PLAN, grant=s.GRANT, firstBatch=141+2*wave, wave=wave)
    parent = s.FIRST if wave == 1 else 'a'*64
    v = dict(parent=parent, fork=parent, authorization=auth, schema='resident-training/1',
             mode='series', model='hot/1', cap=2, groups=[['a', 'b']], table=dict(a={}, b={}),
             privateUpdates=0, officialUpdates=2)
    r = dict(status='PASS_RESIDENT_TRAINING', officialUpdates=2, authorization=auth)
    return v, r, parent


class Contracts(unittest.TestCase):
    def test_twenty_five_ordered_headers(self):
        prior = None
        for wave in range(1, 26):
            v, r, p = header(wave)
            prior = s.check_request(v, r, False, p, prior)
        self.assertEqual(prior['firstBatch'], 191)
        with self.assertRaisesRegex(ValueError, 'budget'):
            s.check_request(*header(26)[:2], False, 'a'*64, prior)

    def test_gap_or_reuse(self):
        for wave in (1, 3):
            v, r, p = header(wave)
            with self.assertRaisesRegex(ValueError, 'authorization'):
                s.check_request(v, r, False, p, header(1)[0]['authorization'])

    def test_bad_pins_even_when_self_consistent(self):
        for field, val in [('plan', '0'*64), ('grant', 'b'*64), ('wave', True), ('firstBatch', 145)]:
            v, r, p = header(1)
            v['authorization'][field] = val
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'authorization'):
                s.check_request(v, r, False, p, None)

    def test_wrong_parent_or_status(self):
        v, r, p = header(1)
        for k in ['fork', 'parent']:
            with self.assertRaisesRegex(ValueError, k):
                s.check_request(dict(v, **{k: 'b'*64}), r, False, p, None)
        with self.assertRaisesRegex(ValueError, 'status'):
            s.check_request(v, dict(r, status='PASS_VALIDATION_ONLY'), False, p, None)

    def test_claim_inputs(self):
        auth = header(1)[0]['authorization']
        w = dict(n=1, games=['left', 'right'], state='s', model='m', step=24, start=879)
        res = dict(schema='resident-pair/1', authorization=auth, batch='p144-27255-pair-01',
                   release='r', games=w['games'], state='s', model='m', step=24, cursor=879)
        consumption = dict(reservation=s.key(res), inputs='h')
        self.assertEqual(s.check_claim(auth, 'r', w, 'h', res, consumption), 144)
        with self.assertRaisesRegex(ValueError, 'consumption'):
            s.check_claim(auth, 'r', w, 'wrong', res, consumption)
        with self.assertRaisesRegex(ValueError, 'reservation'):
            s.check_claim(auth, 'r', dict(w, games=w['games'][::-1]), 'h', res, consumption)

    def test_first_terminal(self):
        ids = [7, 8, 9]
        live = dict(dead=False, down=False, lastattacker=0)
        dead = dict(live, dead=True)
        self.assertIsNone(s.terminal([dead, live, live], ids, 5370))
        self.assertFalse(s.terminal([dead, live, live], ids, 5400))
        self.assertFalse(s.terminal([dead, dead, live], ids, 30))
        self.assertFalse(s.terminal([live, live, dead], ids, 30))
        self.assertIsNone(s.terminal([live, live, dict(live, down=True)], ids, 30))
        self.assertTrue(s.terminal([live, live, dict(live, down=True, lastattacker=8)], ids, 30))
        self.assertTrue(s.terminal([dead, dead, dict(dead, lastattacker=7)], ids, 5400))

    def test_no_removed_as_dead(self):
        with self.assertRaisesRegex(ValueError, 'missing live'):
            s.raw_state('DDARAID id=8 removed=True', {}, 8)

    def test_strict_json(self):
        for raw in ('{"n":1,"n":2}', '[NaN]'):
            with self.assertRaises(ValueError):
                s.decode(raw)
        with self.assertRaises(ValueError):
            s.same(True, 1, 'typed')


def resumed(wave, cap=2):
    v, r, _ = header(wave)
    parent = s.key(['synthetic segment', wave])
    auth = dict(plan='2'*64, grant='3'*64, firstBatch=148+2*wave, wave=wave)
    v.update(parent=parent, fork=parent, cap=cap, officialUpdates=cap, authorization=auth)
    r.update(authorization=auth, officialUpdates=cap, slotsSwitched=2*(cap-1),
             switches=[] if cap == 1 else ['a', 'b'], batches=[dict(switches=[])]*cap)
    return v, r, parent


class Continuation(unittest.TestCase):
    def setUp(self):
        self.segment = s.Segment(resumed(1)[2], 150, step=29, cursor=1197)

    def test_headers_21_plus_one(self):
        prior, numbers = None, []
        for wave in range(1, 23):
            v, r, p = resumed(wave, 1 if wave == 22 else 2)
            prior = s.check_request(v, r, False, p, prior, self.segment)
            numbers.extend(prior['firstBatch']+i for i in range(v['cap']))
        self.assertEqual(numbers, list(range(150, 193)))
        self.assertEqual(len(numbers)*2, 86)
        v, r, p = resumed(23)
        with self.assertRaisesRegex(ValueError, 'ended'):
            s.check_request(v, r, False, p, prior, self.segment)

    def test_independent_anchor_and_pins(self):
        v, r, p = resumed(1)
        with self.assertRaisesRegex(ValueError, 'anchor'):
            s.check_request(v, r, False, p, None, s.Segment('b'*64, 150))
        with self.assertRaisesRegex(ValueError, 'authorization'):
            s.check_request(v, r, False, p, None, s.Segment(p, 150, plan='4'*64))
        for k, old in [('grant', s.GRANT), ('plan', s.PLAN)]:
            v, r, p = resumed(1)
            v['authorization'][k] = old
            with self.assertRaisesRegex(ValueError, 'independent'):
                s.check_request(v, r, False, p, None, self.segment)
        with self.assertRaisesRegex(ValueError, 'mutually exclusive'):
            s.audit(['unused'], True, segment=self.segment)

    def test_segment_order_and_permit_drift(self):
        prior = resumed(1)[0]['authorization']
        for field, bad in [('wave', 1), ('firstBatch', 151), ('plan', 'b'*64), ('grant', 'a'*64)]:
            v, r, p = resumed(2)
            v['authorization'][field] = bad
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'authorization'):
                s.check_request(v, r, False, p, prior, self.segment)
        v, r, p = resumed(2)
        with self.assertRaisesRegex(ValueError, 'parent'):
            s.check_request(v, r, False, '0'*64, prior, self.segment)

    def test_tail_only_and_no_switch(self):
        for wave, cap in [(2, 1), (22, 2)]:
            v, r, p = resumed(wave, cap)
            with self.assertRaisesRegex(ValueError, 'officialUpdates'):
                s.check_request(v, r, False, p, resumed(wave-1)[0]['authorization'], self.segment)
        v, r, p = resumed(22, 1)
        last = s.Segment(p, 192, wave=22)
        self.assertEqual(s.check_request(v, r, False, p, None, last)['firstBatch'], 192)
        for field, bad in [('slotsSwitched', 2), ('switches', [{}]), ('officialUpdates', 2)]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                s.check_request(v, dict(r, **{field: bad}), False, p, None, last)
        with self.assertRaisesRegex(ValueError, 'wave count'):
            s.audit(['unused'], False, 22, self.segment)

    def test_single_round_worker_final_without_between(self):
        # Handwritten control records only. No training archive or model is created.
        pid, game, name = 99, 'example', 'a'
        ids, rooms = [7, 8, 9], [71, 71, 40]
        job = dict(episode=game, lifeRule='n8-single-life/1', mode='N', seed=27255, rooms=rooms,
                   opening='dda-duty-27255', geometry='deep_meet_on_the_battleground:71:40')
        j = dict(episode=game, ordinal=0, stream=dict(slot=0), arm='L', source='hot/1',
                 model='hot/1', opening=job['opening'], geometry=job['geometry'])
        spec = dict(keys=[game], freeze='f', jobs='j', plan='p', permit='a')
        request = dict(cap=1, table={name: spec})
        packet = dict(model='example', start=5000)
        events = []

        def emit(kind, tick=0, **data):
            events.append(dict(kind=kind, pid=pid, game=game if len(events) >= 5 else '',
                               tick=tick, worlds=tick, mono=len(events), data=data))

        emit('boot', entry='e', exe='x')
        emit('hook')
        emit('hook')
        emit('content')
        emit('ready', clients=0, started=False, steam=False)
        emit('binding', episode=game, index=0, job=s.key(j), deployment=s.key(job), permit='a',
             plan='p', packet=s.key(packet), cursor=0, source='hot/1', authorized=False)
        emit('stage', ids=ids, **dict.fromkeys(['round', 'global', 'physics'], 0.))
        emit('life_start', ids=ids, episode=game, rule=job['lifeRule'])
        for t in range(31):
            emit('eligibility', t, clients=0, declared=True, sandbox=True, mode='outside-crew')
            motions = [dict(id=a, hull=h) for a, h in zip(ids, rooms)]
            emit('life_motion', t, positions=motions, refs=[])
            if t % 30 == 0:
                live = [dict(m, dead=False, captured=False, down=bool(t and m['id'] == 9),
                             lastattacker=7 if t and m['id'] == 9 else 0) for m in motions]
                raw = ['DDARAID removed=False entrantVitalityLoss=0 '+
                       ' '.join(f'{k}={v}' for k, v in x.items()) for x in live]
                positions = [dict(position=m, state=x, loss=0, removed=False) for m, x in zip(motions, live)]
                emit('life_sample', t, positions=positions, raw=raw, bodies=3, refs=[],
                     **dict.fromkeys(['round', 'global', 'physics'], t/60))
        emit('life_endpoint', 30, win=True, terminal=True, states=live, refs=[], decisions=0)
        emit('clear', 30, old=[])
        emit('round_end', 30, index=0, episode=game, requests=0, cursor=0, authorized=False, updates=0)
        prefix = dict(total=len(events), events=s.sha(b''.join(map(s.encoded, events))), beforeAck=True,
                      pid=pid, index=0, freeze='f', offer='ok')
        emit('ack', 30, index=0, offer='ok')
        emit('final_check', 30)
        emit('final', 30, old=[])
        emit('done', 30, updates=0, authorized=False, requests=0)
        runtime = []
        for ch, t, fields in [('starts', 0, dict(ids=ids[:2])),
                              ('closure', 30, dict(end=30, sampled=30, counts=dict(h0=0, h1=0),
                                                   lost=False, fallbacks=0)),
                              ('senses', 30, {}), ('positions', 30, {})]:
            runtime.append(dict(channel=ch, frame=t, ordinal=len(runtime)+1, episode=game,
                                data=dict(fields, episode=game)))
        prefix['runtime'] = s.sha(b''.join(map(s.encoded, runtime)))
        tail = dict(boot='e', end=30, rows=4, done=len(events), runtime=prefix['runtime'],
                    events=s.sha(b''.join(map(s.encoded, events))))
        stats = dict.fromkeys(s.STAT_KEYS, 0)
        ep = dict(game=game, model='example', start=5000, slot=0, reward=1, requests=[])
        dec = dict(guard=dict(liveCount=0, fault=''), cohorts=[], firstEndpoint=30, job=game,
                   index=0, retained=0, offer='ok', episodeData=ep, stats=stats)
        member = dict(status='PASS', pid=pid, jobs=1, frames=30, claims='c',
                      counts=[stats], stage=[dict(key=game, frames=30)])
        prefix_path = 'output/a/'
        data = dict(freeze=dict(name=name, engineStarts=1, entry='e', exe='x', engine='g', **spec),
                    claim=dict(label=name, freeze='f', request=s.key(request)),
                    engine={}, jobs=[job], plan=dict(jobs=[j]), permit={}, packet0=packet, decision0=dec,
                    prefix0=prefix, release0=dict(offer='ok', record=s.key(dec)),
                    result=dict(status='PASS', pid=pid, authorized=False, updates=0, deleted=True,
                                exit=0, stages=member['stage'], decisions=[dec], handoff=dict(tail=tail)))
        ar = Mock()
        ar.obj.side_effect = lambda path, *pins: data[path[len(prefix_path):-5]]
        ar.files = {s.BASE+prefix_path+'capture/'+r['channel']+'.jsonl' for r in runtime}

        def rows(path, stack, digest=None):
            ch = path.split('/')[-1]
            if digest is None:
                yield from (r['data'] for r in runtime if r['channel'] == ch)
            else:
                for line in (events if ch == 'events' else runtime):
                    digest.update(s.encoded(line))
                    yield line

        ar.rows.side_effect = rows
        self.assertEqual(s.worker(ar, request, name, 0, member)[0]['episode'], ep)
        events[-3]['kind'] = 'between_check'
        with self.assertRaisesRegex(ValueError, 'expected final_check'):
            s.worker(ar, request, name, 0, member)


class Sealed(unittest.TestCase):
    def test_fixture(self):
        if OLD is None:
            self.skipTest('supply --fixture ZIP')
        report = s.audit([OLD], True, 3)
        self.assertEqual(report['status'], 'FIXTURE_ONLY')
        s.subset(report['totals'], 'legacy', games=12, frames=64800, draws=277, retired=179,
                 updates=6, freshIssued=276, valid=266, freshFeedback=253)
        with self.assertRaisesRegex(ValueError, 'fixture ZIP'):
            s.audit([OLD])

    def test_signed_first_wave(self):
        if FIRST_WAVE is None:
            self.skipTest('supply --first ZIP')
        report = s.audit([FIRST_WAVE], False, 1)
        self.assertEqual(report['status'], 'MATCH')
        s.subset(report['totals'], 'first wave', games=4, wins=0, losses=4, frames=21600,
                 draws=130, retired=28, multi=130, updates=2, freshFeedback=122, valid=127)
        s.subset(report['final'], 'last', step=25, cursor=951,
                 state='e7d37b9d1cf4a8d25d96f30c42f37b38abb0a13992bb1cc5154711f50bee27de')
        first, second = report['waves'][0]['batches']
        self.assertEqual(first['child'], second['parent'])
        self.assertEqual(first['skipped'], list(range(841, 879, 2)))
        self.assertEqual(second['skipped'], list(range(934, 952, 2)))
        with self.assertRaisesRegex(ValueError, 'unexpected wave count'):
            s.audit([FIRST_WAVE], False, 25)

    def test_corrupt_evidence_in_memory(self):
        if FIRST_WAVE is None:
            self.skipTest('supply --first ZIP')
        with open(FIRST_WAVE, 'rb') as f:
            self.assertEqual(s.file_hash(f), s.WAVE1)
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                ar = s.Archive(z)
                root = 'hot/'+ar.obj('hot/result.json')['id']+'/batch-00001/'
                cp = ar.obj('pending/fork.json')
                episodes = ar.obj(root+'input.json')['episodes']
                child = ar.obj(root+'child.json')
                metrics = ar.obj(root+'metrics.json')
        for name, value, why in [('counter', 794, 'counter'), ('index', -1, 'index'),
                                 ('probabilities', [], 'probabilities'), ('call', 3, 'call')]:
            cases = deepcopy(episodes)
            cases[0]['requests'][0][name] = value
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, why):
                s.arithmetic(cp, cases, child, metrics)
        for field, val in [('gradient', '0'*64), ('denominator', 67), ('skipped', []), ('used', [])]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                s.arithmetic(cp, episodes, child, dict(metrics, **{field: val}))
        with self.assertRaisesRegex(ValueError, 'slot'):
            s.arithmetic(cp, episodes[::-1], child, metrics)
        with self.assertRaisesRegex(ValueError, 'slots'):
            s.arithmetic(cp, [dict(episodes[0], reward=1), episodes[1]], child, metrics)
        for field in ('velocity', 'theta'):
            bad = deepcopy(child)
            if field == 'velocity':
                bad[field][63] += .001
            else:
                bad['model'][field][63] += .001
                bad['policy'] = s.key(bad['model'])
            claimed = dict(metrics, childState=s.key(bad), childModel=bad['policy'])
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, r'\[63\]'):
                s.arithmetic(cp, episodes, bad, claimed)

    def test_raw_disagreements_before_summary(self):
        if FIRST_WAVE is None:
            self.skipTest('supply --first ZIP')
        # Perturb only already decoded objects. The transport bytes and the original ZIP never change.
        class Changed(s.Archive):
            fault = ''

            def rows(self, path, stack, digest=None):
                for row in super().rows(path, stack, digest):
                    if row.get('kind') == self.fault == 'life_endpoint':
                        row['data']['win'] = True
                    if self.fault == 'ranks' and (row.get('channel') == 'ranks' or path.endswith('/ranks')):
                        row.get('data', row)['legal'].reverse()
                    if row.get('kind') == self.fault == 'life_request':
                        row['data']['slot'] = 1-row['data']['slot']
                    yield row

        with open(FIRST_WAVE, 'rb') as f:
            self.assertEqual(s.file_hash(f), s.WAVE1)
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                archive = Changed(z)
                for fault, message in [('life_endpoint', 'life_endpoint win'),
                                       ('ranks', 'wire context'), ('life_request', 'life_request')]:
                    archive.fault = fault
                    with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, message):
                        s.audit_archive(archive, False, s.FIRST, None, set())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--first', type=Path)
    args, extra = parser.parse_known_args()
    FIRST_WAVE, OLD = args.first, args.fixture
    unittest.main(argv=[sys.argv[0]]+extra)
