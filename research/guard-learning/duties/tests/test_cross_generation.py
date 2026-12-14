"""Synthetic scores only. No games."""
from unittest import TestCase
from unittest.mock import patch

from harness import cross_generation as c


def sample(main, control=(1, -1)):
    def games(pair):
        return dict(first=[-1, []], previous=[pair[0], []], current=[pair[1], []])
    return [dict(streams=[dict(games={k: games(control if k == 'control' else main(j, i, k))
                                      for k in c.FOES}) for i in range(2)]) for j in range(32)]


class CrossGeneration(TestCase):
    def test_extra_opponent_cannot_change_primary(self):
        up = lambda j,i,k: (0,1)
        report = c.assess(sample(up))
        self.assertTrue(report['replicated'])
        self.assertEqual(report['scopes']['main'], c.assess(sample(up, (-1,1)))['scopes']['main'])
        primary = report['scopes']['main']['current-previous']
        self.assertEqual(primary['matrix'][2][0], 192)
        self.assertEqual(primary['improved'], 32)
        self.assertEqual(report['scopes']['control']['current-previous']['matrix'][0][1], 64)

    def test_zero_escape_lower_bound_fails_despite_fewer_losses(self):
        report = c.assess(sample(lambda j,i,k: (-1,0)))
        self.assertEqual(report['gates'], dict(escape=False, net=True, families=True))
        self.assertFalse(report['replicated'])

    def test_one_family_down_or_net_loss_veto(self):
        mixed = c.assess(sample(lambda j,i,k: (0,1) if j<16 else (int(i==0 and k=='active'),0)))
        self.assertEqual(mixed['gates'], dict(escape=True, net=True, families=False))
        worse = c.assess(sample(lambda j,i,k: (0,1) if k=='active' else (0,-1)))
        self.assertEqual(worse['gates'], dict(escape=True, net=False, families=True))

    def test_wrong_stream_stops_before_action_checks(self):
        rows = [dict(graph='g', streams=[dict(seed='bad')])]*32
        with patch.object(c, 'fixtures', return_value=[('g', None, None, ['x','y'], {})]):
            with self.assertRaisesRegex(ValueError, 'Mismatched stream'):
                c.validate(None, None, rows)
