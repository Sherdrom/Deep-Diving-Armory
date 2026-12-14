"""No simulations. Exercise eligibility and the paired control statistic."""
from unittest import TestCase
from unittest.mock import patch

from harness import sparring as s


def fake(score, pos):
    return [score, [[1,2],[pos,3]]]


def sample(scores):
    return [dict(graph=f'{f}/{j}', family=f, runner=r,
                 games=[fake(v,k+5) for k,v in enumerate(scores(f,rep,r))])
            for f in s.a.sg.FAMILIES for j in range(16) for rep in range(2) for r in s.c.GENERATIONS]


class Sparring(TestCase):
    def test_nomination_excludes_empty_gain_and_large_net_loss(self):
        def t(extra,net):
            return dict(added=extra, delta=net/128, after=dict(net=net))
        trials=[t(0,0), t(9,-13), t(0,8)]
        self.assertIsNone(s.nominate(trials))
        self.assertEqual(s.nominate(trials+[t(1,7), t(2,-12), t(2,-10), t(2,-10)]), 5)

    def test_trajectory_changes_do_not_count_as_additions(self):
        pairs=[(fake(x,4), fake(y,5)) for x,y in [(0,0),(1,1),(0,-1),(1,0),(-1,1)]]
        d=s.paired(pairs)
        self.assertEqual((d['changed'],d['added'],d['lost']), (5,1,1))
        self.assertEqual(d['matrix'], [[1,0,1],[1,0,0],[0,1,1]])

    def test_shared_gains_cancel(self):
        report=s.assess(sample(lambda *_:(0,1,1)))
        self.assertEqual(report['interval'], [0,0])
        self.assertEqual(report['stats']['total']['overlap'],192)
        self.assertFalse(report['recommend'])

    def test_success_rate_can_veto_strong_supplement(self):
        def scores(f,rep,r):
            if not rep:
                return (0,0,1) if r=='first' else (1,1,0)
            return (-1,-1,0)
        d=s.assess(sample(scores))
        self.assertEqual(d['gates'],dict(interval=True, net=True, catches=False, families=True))
        self.assertFalse(d['recommend'])
        self.assertTrue(s.assess(sample(lambda *_:(0,0,1)))['recommend'])

    def test_revisit_uses_only_own_history_and_public_view(self):
        w=[20,0,0,4,1,0,0,3]
        with patch.object(s.a.gen,'policy',side_effect=lambda v:s.a.duel.Policy('fake',lambda b,x,u:v[4])):
            p=s.policy(w)
            for n,expected in enumerate([1,4,7,7],1):
                self.assertEqual(p.choose(None,s.a.duel.View((8,)*n,(),1,None),.5), expected)
