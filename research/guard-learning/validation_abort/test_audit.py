"""Pure hand fixtures for the cut bound, ticket sequencing and lock semantics."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit as a


class TestCut(unittest.TestCase):
    def test_incident_and_tightness(self):
        r = a.bound(7509,[list(range(7509,7543,2)),list(range(7510,7548,2))],[False,True])
        self.assertEqual(r['observedEndExclusive'],7547)
        self.assertEqual(r['safeNext'],7549)
        self.assertEqual(r['possibleNotConfirmed'],[7548])
        self.assertEqual(r['reservedOnly'],[7543,7545,7547])
        self.assertNotIn(7548,r['confirmed'])
        self.assertEqual(7547+1,7548)  # subsequent B draw would reuse the uncertain id

    def test_asymmetric_cuts(self):
        for na in range(6):
            for nb in range(6):
                for interrupted in ([False,False],[False,True],[True,False],[True,True]):
                    lanes = [[9+i+2*k for k in range(n)] for i,n in enumerate((na,nb))]
                    r = a.bound(9,lanes,interrupted)
                    # Exhaust both sides of the pre-append cut without invoking a policy.
                    possible = set()
                    for x in range(1+interrupted[0]):
                        for y in range(1+interrupted[1]):
                            possible.update(range(9,9+2*(na+x),2))
                            possible.update(range(10,10+2*(nb+y),2))
                    self.assertEqual(possible,set(r['confirmed']+r['possibleNotConfirmed']))
                    self.assertEqual(possible | set(r['reservedOnly']),set(range(9,r['safeNext'])))
                    self.assertLessEqual(r['safeNext'],r['observedEndExclusive']+2)
                    self.assertTrue(not possible or max(possible)>=r['safeNext']-2)

    def test_reject_gaps_and_reuse(self):
        for lanes in ([[9,13],[10]], [[9,9],[]], [[10],[9]], [[],[10.0]]):
            with self.assertRaisesRegex(ValueError,'striped counter'):
                a.bound(9,lanes,[False,True])
        with self.assertRaisesRegex(ValueError,'counter limit'):
            a.bound(2**44-2,[[],[]],[False,True])

    def test_half_ticket_not_guessed(self):
        for kind in ('life_request','proposal','choice'):
            with self.assertRaisesRegex(ValueError,'incomplete ticket'):
                a.requests([(1,dict(kind=kind))],[],[],{})

    def test_bad_clock(self):
        with self.assertRaisesRegex(ValueError,'unobserved sample'):
            a.first_terminal([(1,dict(kind='life_motion',tick=30,data={}))],[1,2,3])

    def test_locks_are_not_all_consumptions(self):
        tmp = Path('mock')
        claims = Path('claims')
        records = [dict(state=a.key(n),batch=str(n),games=[str(n)+'a',str(n)+'b']) for n in [0,1]]
        consumed = dict(reservation=a.key(records[0]),inputs=a.key('input'))
        memory = {}
        for r in records:
            memory[claims/(r['state']+'.json')] = a.encode(r)
            for name in a.lock_names(r)[:5]:
                memory[tmp/name] = a.encode(r)
        memory[tmp/a.lock_names(records[0])[-1]] = a.encode(consumed)
        def missing(p):
            a.need(p not in memory,'unexpected update')
        with patch.object(a,'raw',side_effect=memory.__getitem__),patch.object(a,'absent',side_effect=missing):
            result = a.check_locks(tmp,claims,records,consumed)
            self.assertTrue(result['0']['update'])
            self.assertFalse(result['1']['update'])
            memory[tmp/a.lock_names(records[1])[-1]] = a.encode(consumed)
            with self.assertRaisesRegex(ValueError,'unexpected update'):
                a.check_locks(tmp,claims,records,consumed)


if __name__=='__main__':
    unittest.main()
