from unittest import TestCase

from station.contact_clock import order, replay


class ContactClockTests(TestCase):
    def test_no_event_ties_or_extrapolation(self):
        self.assertEqual(order({}),"neither")
        self.assertEqual(order(dict(tracked=0)),"seenOnly")
        self.assertEqual(order(dict(shared=0)),"roomOnly")
        self.assertEqual(order(dict(shared=0,tracked=0)),"samePoll")
        self.assertEqual(order(dict(shared=0,tracked=30)),"roomFirst")
        self.assertEqual(order(dict(shared=90,tracked=30)),"seenFirst")

    def test_all_five_paired_cohorts_and_two_visitors(self):
        groups = replay()
        self.assertEqual(len(groups),5)
        for counts in groups.values():
            self.assertEqual(sum(counts[k] for k in ("seenOnly","seenFirst","roomOnly","roomFirst",
                                                       "samePoll","neither")),32)
            self.assertEqual(counts["atStart"],16)
            self.assertLessEqual(counts["onePoll"],counts["roomFirst"])
        a,b = (groups[k,"patrol"] for k in (21000,21600))
        for r in (a,b):
            self.assertEqual((r["apart"],r["seenBeforeOrWithoutRoom"]),(16,9))
        self.assertEqual((a["seenOnly"],a["seenFirst"],a["sound"],a["report"]),(6,3,2,0))
        self.assertEqual((b["seenOnly"],b["seenFirst"],b["sound"],b["report"]),(4,5,3,1))

    def test_only_opposing_strict_orders_are_reversals(self):
        from station.contact_clock import compare, rank
        self.assertEqual(rank({},{},"tracked"),"unknown")
        self.assertEqual(compare(dict(tracked=0,shared=120),dict(shared=0)),"reverse")
        self.assertEqual(compare(dict(tracked=0),dict(tracked=30)),"seenOnly")
        self.assertEqual(compare(dict(shared=0,tracked=0),dict(tracked=0)),"roomOnly")
        self.assertEqual(compare(dict(tracked=0,shared=0),dict(tracked=0,shared=0)),"noOrder")

    def test_common_windows_and_sampling_cadence(self):
        from station.contact_clock import ordering, times, paired_rows
        records = ordering()
        self.assertEqual(len(records),6)
        for r in records.values():
            self.assertEqual(sum(r[k] for k in ("agree","reverse","seenOnly","roomOnly","noOrder")),32)
            for clock in ("tracked","shared"):
                self.assertEqual(sum(r[clock+"_"+k] for k in ("tie","unknown","hand","other")),32)
        self.assertEqual([records[a,t]["reverse"] for a in ("progress","distance","uniform")
                          for t in (30,120)],[2,1,2,2,0,0])
        row = next(paired_rows())
        self.assertEqual(times(row,30,0)[0],dict(shared=0))
        self.assertEqual(times(row,120,90)[0],dict(shared=0))
        self.assertEqual(times(row,30,90)[0]["tracked"],30)
