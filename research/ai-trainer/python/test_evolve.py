"""Stage 8 invariants. No training, formal evaluation, or live server."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np
import torch

from evolve_arena import alter_gate, fingerprint, originals, sanitize
from evolve_eval import comparisons, curve
from evolve_flow import native_schedule
from evolve_joint import SIGMA, direction, gate, make_schedule, rebuild, vector
from evolve_league import judge, schedule, transition
from evolve_native import identity
from evolve_panel import after_sight, freeze, study, process
from evolve_review import describe, sensitivity
from evolve_scale import plan, split, prior, canonical
from hunt_arena import initial
from hunt_plan import TEST, MAIN_LAYOUTS
from hunt_score import COUNTS
from league_arena import mount


def mock_arm(n, wins, timeouts=45, finish=30.):
    return dict(games=n,wins=wins,timeouts=timeouts,remnants=23,missing=2.,freeConversion=finish,
                actual=dict(changedPointReached=1,combatChanged=1))


def observation(seed,layout,domain,arm,batch,win):
    row = dict(batch=batch,layout=layout,domain=domain,seed=seed,arm=arm,stats={},route={},
               totals=dict(pointCommit=1,combatIssued=1),
               games=[dict(attackSight=1,favored=2,outcome=1 if x<win else -1) for x in range(24)])
    m = np.zeros(len(COUNTS))
    m[:3] = win,24-win,0
    return row,m


class Evolution(unittest.TestCase):
    def test_splits(self):
        cfg = plan()
        split(cfg,prior())
        self.assertEqual(sum(len(sum(s['rounds'],[]))*24*4 for s in cfg['streams']),73728)
        self.assertEqual(len({str(v['directions']) for v in cfg['streams']}),3)
        self.assertEqual(len(comparisons()),29)
        self.assertEqual([len(x['starts']) for x in schedule(6)],[18]*6)
        with self.assertRaises(ValueError):
            schedule(7)

    def test_opening_order_only(self):
        from evolve_replay import restore_order
        from evolve_runner import by_seed
        data = {str(j):'fp-'+str(j) for j in [10,7,5,8,6,9,11,12]}
        saved = sorted(data.values())
        self.assertEqual(list(restore_order(data,saved).values()),saved)
        self.assertEqual(restore_order(data,saved),data)
        with self.assertRaisesRegex(ValueError,'membership'):
            restore_order(data,saved[:-1]+['another'])
        with self.assertRaisesRegex(ValueError,'membership'):
            restore_order(data,saved[:-1]+saved[:1])
        for items in [list(data.items()),list(data.items())[::-1]]:
            chunk = by_seed(dict(openings=dict(items),files={'a':'b'}))
            self.assertEqual(list(chunk['openings']),list(map(str,range(5,13))))
            self.assertEqual(chunk['files'],{'a':'b'})

    def test_exact_zero(self):
        d = sensitivity([1,-1,0,0,0,0,0,0],[True]*6+[False]*2)
        self.assertTrue(d['originalTie'])
        counts = describe([d])['standard']
        self.assertEqual((counts['fromTie'],counts['bothTie'],counts['reverse']),(2,4,0))
        seven = sensitivity([1,1,-1,-1],[True]*3+[False])
        self.assertTrue(seven['originalTie'])
        self.assertEqual(len(seven['omissions']),3)
        v = sensitivity([5,-2,0,0,0,0,0,0],[True]*6+[False]*2)
        self.assertEqual(describe([v])['standard']['perOmissionReverse'],1/6)

    def test_mask_at_export_and_restore(self):
        before = fingerprint(originals())
        base = sanitize(initial())
        cfg = make_schedule(11,1)
        x = vector(base)
        self.assertEqual(rebuild(base,x),base)
        self.assertNotEqual(before,fingerprint(base))
        gen = torch.Generator().manual_seed(39173)
        fused = torch.rand(28,64,generator=gen)
        node = torch.rand(28,32,generator=gen)
        for pack in [base,rebuild(base,x+SIGMA*direction(cfg,0,'C','joint'))]:
            p = mount(json.loads(canonical(pack)),1,1)
            for name,index in [('cooperation',7),('interaction',5)]:
                f = torch.rand(28,8,generator=gen)
                def score():
                    return p.space.score_head(name,fused,node,f)
                val = score()
                f[:,index] += 1
                self.assertTrue(torch.equal(score(),val))
                f[:,0] += 1
                self.assertFalse(torch.equal(score(),val))
            f = torch.rand(28,18,generator=gen)
            val = p.combat(fused,f)
            self.assertEqual(tuple(val.shape),(28,6))
            for j in (13,14,16):
                f[:,j] += 1
                self.assertTrue(torch.equal(val,p.combat(fused,f)))
            f[:,11] += 1
            self.assertFalse(torch.equal(val,p.combat(fused,f)))
        self.assertEqual(before,fingerprint(originals()))

    def test_matching_common_direction(self):
        cfg = make_schedule(15,4)
        for step in range(4):
            for phase,w1,w2 in [('B',32,246),('C',246,326)]:
                x,y = (direction(cfg,step,phase,k) for k in ('control','joint'))
                np.testing.assert_array_equal(x[:w1],y[:w1])
                self.assertEqual((np.count_nonzero(x),np.count_nonzero(y)),(w1,w2))

    def test_shadow_gate_has_no_side_effect(self):
        shape = (2,1,5)
        z = np.zeros(shape)
        room = np.zeros((1,1))
        env = SimpleNamespace(n1=5,t=2,dt=.25,tier=7,ep=np.array([0]),at=z.astype(int),
                              awake=np.ones(shape,bool),throw_stun=z,escape_until=z,fire=room,breach=room,
                              water=room,visual=z.astype(int),actor_id=np.arange(10).reshape(shape))
        f = np.ones((5,18))
        valid = np.ones((5,6),bool)
        p = mount(sanitize(initial()),1,1).gate
        p.decide(env,1,np.zeros(5,int),f,valid)
        env.t += 1
        snapshot = deepcopy(p)
        raw = np.ones(5,int)
        alt = alter_gate(p,env,raw,f,valid)
        for k in ('age','previous','target'):
            np.testing.assert_array_equal(getattr(p,k),getattr(snapshot,k))
        self.assertEqual(p.stats,snapshot.stats)
        np.testing.assert_array_equal(alt,p.decide(env,1,raw,f,valid))
        self.assertEqual(p.stats['choices'],5)

    def test_contact_order(self):
        facts = [(None,3),(2,1),(1,1),(1,None),(2,4)]
        m = after_sight(dict(games=[dict(attackSight=t,favored=u,outcome=(i==2)) for i,(t,u) in enumerate(facts)]))
        self.assertEqual(list(m),[1,2])

    def test_grouped_uncertainty(self):
        data = [observation(100*b+i*10+j,m,d,a,b,6+(a=='a')+(j==1))
                for b in range(2) for i,m in enumerate(MAIN_LAYOUTS) for j in range(3)
                for d in TEST for a in ('r','a')]
        rows,measures = zip(*data)
        result = study(rows,measures,{'contrast':[('r','a')]*3},388,500)
        metric = result['groups']['contrast']['held/all/all']
        self.assertEqual((metric['independentGroups'],metric['perStreamGames']),(18,864))
        for key in ('wins','seenConversion'):
            np.testing.assert_allclose(metric['ci95'][key],[100/24]*2)
        self.assertEqual(result['summary']['held']['a']['seenFavored'],864)

    def test_development_only(self):
        d = {f'{s}-{a}-{i}':mock_arm(192,60+(i==8)*10)
             for s in range(3) for a in ('basic','hunt') for i in (8,16,32)}
        d['anchor'] = mock_arm(192,60)
        self.assertEqual(curve(d)['selected'],'anchor')
        for s in range(3):
            d[f'{s}-hunt-32'] = mock_arm(192,64+s)
        self.assertEqual(curve(d)['selected'],'1-hunt-32')
        d['0-hunt-32'] = mock_arm(192,65)
        self.assertEqual(curve(d)['selected'],'0-hunt-32')
        data = dict(start=mock_arm(192,65),control=mock_arm(192,64),joint=mock_arm(192,70,44,34))
        self.assertTrue(gate(data)['passed'])
        data['joint']['actual']['changedPointReached'] = 0
        self.assertFalse(gate(data)['passed'])

    def test_bounded_league(self):
        cfg = schedule(1)[0]
        for gain in (0,1):
            data = []
            for j in cfg['starts']:
                for a in ('incumbent','challenger'):
                    row,m = observation(j['seed'],j['layout'],'standard',a,j['batch'],5+gain*(a=='challenger'))
                    data.append((dict(row,opponent=j['opponent']),m))
            r = judge(*zip(*data),cfg)
            self.assertEqual(transition('original','new',r),'new' if gain else 'original')

    def test_native_and_immutable_io(self):
        jobs = native_schedule()
        for x,y in zip(jobs[::2],jobs[1::2],strict=True):
            self.assertEqual({identity(x)[1],identity(y)[1]},{'joint','start'})
            self.assertEqual(x['seed'],y['seed'])
            with self.assertRaises(ValueError):
                identity(dict(x,team1Combat=y['team1Combat']))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            freeze(root,'step.json',dict(k=1),True)
            freeze(root,'step.json',dict(k=1),False)
            with self.assertRaises(ValueError):
                freeze(root,'step.json',dict(k=2),True)
            self.assertEqual((root/'step.json').read_bytes(),canonical(dict(k=1)))
            freeze(root,'step-04.json',{},True)
            with self.assertRaisesRegex(ValueError,'missing sealed job'):
                process(root/'train-04',[({},None,None)],object(),[])


if __name__=='__main__':
    unittest.main()
