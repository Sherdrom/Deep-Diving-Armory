"""Synthetic four-game review. No engine, dispatcher, grant store or production checkpoint."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as r


def put(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = r.encode(obj)
    path.write_bytes(data)
    return r.digest(data)


def tape(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def parent():
    m = dict(schema='ordered-six-residual/1', base=[1, 0, 0, 4, 1, .5],
             step=25, parent='a'*64, theta=[(i % 9 - 4)/32 for i in range(64)])
    return dict(schema='six-checkpoint/1', model=m, policy=r.head.digest(m), previous='b'*64,
                step=25, cursor=801, seed=110, velocity=[0.]*64, optimizer=r.head.OPT.copy())


def decision(cp, game, slot, i, multi):
    requests = []
    if multi:
        # Equal descriptors give a real choice but zero log-gradient. The next
        # version must still be bound even though every score is unchanged.
        rows = [[.25, 0., 1., .5, .1, .8]]*2
        scores, p, best, _ = r.head.forward(cp['model'], rows, [True, True])
        c = cp['cursor'] + slot
        u = r.head.unit('sample', c)
        requests.append(dict(rows=rows, counter=c, draw=u, scores=scores, probabilities=p,
                             index=r.head.pick(p, best, u)[0], seat='h0', call=1))
    ep = dict(game=game, slot=slot, start=cp['cursor'], model=cp['policy'], reward=-1, requests=requests)
    stats = dict(draws=len(requests), new=len(requests), valid=0, cache=0, freshIssued=0,
                 freshFeedback=0, closed=0, callbackRows=0)
    return dict(job=game, index=i, offer=r.head.digest(game), guard=dict(fault=None, liveCount=0),
                cohorts=[dict(alive=0)], retained=0, episodeData=ep, stats=stats)


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name).resolve()
        self.pending = self.t/'pending'
        self.cp = parent()
        self.names = ['a', 'b']
        self.auth = dict(plan='synthetic-run', grant='c'*64, wave=2, firstBatch=145)
        files = {'fork.json': put(self.pending/'fork.json', self.cp)}
        src = self.pending/'source'
        src.mkdir()
        for file in ('scheduler/controller.py', 'policy110/head.py', 'hotcheck/learner.py',
                     'hotcheck/hot.py', 'hotcheck/broker.py'):
            data = (r.ROOT/file).read_bytes()
            (src/Path(file).name).write_bytes(data)
            files['source/'+Path(file).name] = r.digest(data)
        self.v = dict(schema='resident-training/1', mode='series', model='hot/1', groups=[self.names],
                      privateUpdates=0, officialUpdates=2, cap=2, parent=files['fork.json'],
                      fork=files['fork.json'], authorization=self.auth, files=files, buildSeconds=2,
                      table={name: dict(keys=[f'toy-{name}-{i}' for i in (0, 1)]) for name in self.names})
        self.pin = put(self.pending/'request.json', self.v)
        self.plan = dict(parent=r.hot.anchor(self.cp), batches=2, seconds=900,
                         scope='resident-training', release=self.pin)
        self.run = r.head.digest(self.plan)
        self.folder = self.t/'hot'/self.run
        put(self.folder/'plan.json', self.plan)
        self.engine = dict(status='PASS', request=self.pin, jobs=4, workers=[80, 81])
        # Substitute only the separately frozen native-tape verifier. Everything
        # from signed worker records to the independent 110 gradient is read back.
        replay = patch.object(r, '_replay', return_value=(self.engine, tape))
        replay.start()
        self.addCleanup(replay.stop)
        self.build()

    def build(self, no_signal=False):
        cp = self.cp
        history, decisions, events = [], [[], []], [[], []]
        for i in range(self.v['cap']):
            job = self.folder/('batch-%05d' % (i+1))
            games = [self.v['table'][n]['keys'][i] for n in self.names]
            window = dict(state=r.head.digest(cp), model=cp['policy'], step=cp['step'], start=cp['cursor'],
                          batch=f'pair-{i}', n=i, names=self.names, games=games)
            packets, batch = [], []
            for slot, (name, game) in enumerate(zip(self.names, games)):
                pid = self.engine['workers'][slot]
                d = decision(cp, game, slot, i, slot == 1 and not (no_signal and i == 1))
                path = self.t/'output'/name
                decisions[slot].append(d)
                batch.append(put(path/f'decision{i}.json', d))
                packets.append(put(path/f'packet{i}.json', r.hot.packet(cp, game, i, slot)))
                put(path/f'prefix{i}.json', dict(pid=pid, index=i, beforeAck=True, offer=d['offer']))
                put(path/f'release{i}.json', dict(record=batch[-1], offer=d['offer']))
                now = 1 + 5*i + slot
                for j, (kind, payload) in enumerate((
                        ('binding', dict(episode=game, packet=packets[-1])),
                        ('round_end', dict(episode=game)), ('ack', dict(offer=d['offer'])))):
                    events[slot].append(dict(kind=kind, mono=now+j, pid=pid, data=dict(payload, index=i)))
            data = dict(episodes=[ds[i]['episodeData'] for ds in decisions], packets=packets,
                        decisions=batch, valid=0)
            child, metrics = r.learner.advance(cp, data['episodes'])
            put(job/'child.json', child)
            history.append(dict(child=r.hot.anchor(child), previous=window['state'], status='PASS',
                                window=put(job/'window.json', window), batch=window['batch'], start=cp['cursor'],
                                inputs=put(job/'input.json', data), metrics=put(job/'metrics.json', metrics),
                                multi=sum(metrics['multi']), valid=0, draws=metrics['draws'],
                                retired=len(metrics['skipped']), began=5*i, prepared=5*i+1, sealed=5*i+2, ended=5*i+3))
            cp = child
        for slot, name in enumerate(self.names):
            path = self.t/'output'/name
            put(path/'result.json', dict(pid=self.engine['workers'][slot], decisions=decisions[slot],
                                         exit=0, deleted=True))
            (path/'capture').mkdir(exist_ok=True)
            (path/'capture/events.jsonl').write_bytes(b''.join(map(r.encode, events[slot])))
        self.state = dict(id=self.run, phase='COMPLETE', history=history, parent=r.hot.anchor(cp),
                          pending=None, started=0, deadline=900,
                          completed=dict(run=self.run, index=len(history), window=history[-1]['window']))
        self.commit()
        put(self.t/'wave-a-b/signed.json', dict(begin=0, end=10, overlap=0))
        put(self.t/'window.json', dict(begin=0, end=12))

    def commit(self):
        put(self.folder/'state.json', self.state)
        put(self.t/'hot/result.json', r.summary(self.state))

    def test_receipt_no_overlap_no_score_change_zero_slot(self):
        result = r.review(self.t, self.pin)
        self.assertEqual(result['status'], 'PASS_RESIDENT_TRAINING')
        self.assertEqual(result['authorization'], self.auth)
        self.assertEqual(result['parent'], r.head.digest(self.cp))
        self.assertEqual(result['privateHead'], self.state['parent']['state'])
        self.assertEqual([b['counts'] for b in result['batches']], [[0, 1], [0, 1]])
        self.assertEqual([(b['parent'], b['child']) for b in result['batches']], [(25, 26), (26, 27)])
        self.assertEqual((result['officialUpdates'], result['slotsSwitched'], result['distinctGames']), (2, 2, 4))
        self.assertEqual(result['changedScores'], 0)
        self.assertEqual(result['sealedDraws'], 4)
        self.assertEqual(result['jobsPerHour'], 14400/12)
        self.assertEqual(result['includingBuild'], 14400/14)

    def test_odd_tail_uses_both_slots_only_once(self):
        self.v.update(cap=1, officialUpdates=1)
        for member in self.v['table'].values():
            member['keys'] = member['keys'][:1]
        self.pin = put(self.pending/'request.json', self.v)
        self.engine.update(jobs=2, request=self.pin)
        self.plan.update(release=self.pin, batches=1)
        self.run = r.head.digest(self.plan)
        self.folder = self.t/'hot'/self.run
        put(self.folder/'plan.json', self.plan)
        self.build()
        result = r.review(self.t, self.pin)
        self.assertEqual((result['officialUpdates'], result['slotsSwitched'], result['distinctGames']), (1, 0, 2))
        self.assertEqual(result['training']['parent']['step'], 26)
        self.assertEqual(result['jobsPerHour'], 7200/12)

    def test_scope(self):
        for change in (dict(parent='d'*64), dict(groups=[['b', 'a']]), dict(officialUpdates=3),
                       dict(privateUpdates=6), dict(mode='duo'), dict(model=None), dict(schema='local-hotcheck/1'),
                       dict(authorization=None), dict(authorization=dict(self.auth, grant='bad')),
                       dict(authorization=dict(self.auth, wave=0)), dict(authorization=dict(self.auth, wave=True)),
                       dict(authorization=dict(self.auth, firstBatch=142)), dict(authorization=dict(self.auth, plan=''))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                r._scope(dict(self.v, **change), self.cp)
        for cp in (dict(self.cp, step=23), dict(self.cp, cursor=2**44)):
            key = r.head.digest(cp)
            with self.assertRaisesRegex(ValueError, 'official parent'):
                r._scope(dict(self.v, fork=key, parent=key, files={'fork.json': key}), cp)

    def test_batch_count_and_sequence(self):
        good = list(self.state['history'])
        for history in (good[:1], good[::-1], [good[0]]*2, good + good[:1],
                        [good[0], dict(good[1], began=1)], [good[0], dict(good[1], previous='x')]):
            self.state['history'] = history
            self.commit()
            with self.assertRaises(ValueError):
                r.review(self.t, self.pin)
        self.state['history'] = good
        self.commit()
        (self.folder/'batch-00003').mkdir()
        with self.assertRaisesRegex(ValueError, 'batch sequence'):
            r.review(self.t, self.pin)

    def test_no_signal_cannot_commit_as_two_updates(self):
        self.build(no_signal=True)
        with self.assertRaises(ValueError):
            r.review(self.t, self.pin)

    def test_early_next_binding(self):
        f = self.t/'output/b/capture/events.jsonl'
        events = tape(f)
        events[1]['mono'], events[2]['mono'] = 6.25, 6.5
        f.write_bytes(b''.join(map(r.encode, events)))
        with self.assertRaisesRegex(ValueError, 'early second binding'):
            r.review(self.t, self.pin)

    def test_stale_packet(self):
        path = self.t/'output/a'
        (path/'packet1.json').write_bytes((path/'packet0.json').read_bytes())
        with self.assertRaises(ValueError):
            r.review(self.t, self.pin)

    def test_resealed_foreign_input(self):
        p = self.folder/'batch-00002/input.json'
        data = r.read(p)
        data['episodes'].reverse()
        self.state['history'][1]['inputs'] = put(p, data)
        self.commit()
        with self.assertRaisesRegex(ValueError, 'foreign training data'):
            r.review(self.t, self.pin)


if __name__ == '__main__':
    unittest.main()
