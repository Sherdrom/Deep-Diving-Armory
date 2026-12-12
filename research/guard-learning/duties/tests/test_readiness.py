from copy import deepcopy
import json
from unittest import TestCase

from patrol import contact_pair, readiness


class ReadinessTests(TestCase):
    def test_equal_opening_weight_and_sparse_groups(self):
        rows = [(1,False,True,(1,1,1))]*8+[(2,False,True,(0,0,1))]
        self.assertEqual(readiness.estimate(rows),[.5,.5,1])
        fit = readiness.fit(rows)
        self.assertEqual(fit["Fresh"][1],fit["Fresh"][0])
        self.assertEqual(fit["Repeat"],[[.5,.5,1]]*3)
        with self.assertRaisesRegex(ValueError,"No calibration"):
            readiness.fit([])

    def test_confounded_native_path_state_is_not_assumed_available(self):
        cal,_ = readiness.verified()
        self.assertEqual(readiness.calibration(),cal)
        self.assertEqual([g["n"] for g in cal["groups"]],[235,97,98])
        self.assertEqual([g["counts"][2][1] for g in cal["groups"]],[25,0,0])
        for group in cal["groups"][1:]:
            self.assertLess(group["errors"][1],group["errors"][0])
        missing = cal["missingRepeats"]
        self.assertEqual(missing[1:],[[],[]])
        eligible = [row for row in missing[0] if row[-2]]
        self.assertEqual({(r[0],r[3]) for r in eligible},{("apart",2)})
        self.assertEqual(sum(r[-1] for r in eligible),25)

    def test_frozen_histories_and_oracle_differ(self):
        _,groups = readiness.verified()
        self.assertEqual([g["union"] for g in groups],[3587,2872,1970,1696])
        self.assertEqual(sum(sum(g["decisions"]) for g in groups),119020)
        self.assertEqual(sum(sum(g["exits"]) for g in groups),8845)
        self.assertEqual(sum(g["exits"][1] for g in groups),7883)
        for g in groups:
            self.assertGreater(g["ceiling"],g["scores"][0])
            self.assertLess(max(g["scores"][4],g["scores"][6]),g["scores"][0])

    def test_impossible_decisions_and_drift_rejected(self):
        rows = list(map(json.loads,readiness.FILE.read_bytes().splitlines()))
        base = list(map(json.loads,contact_pair.FILE.read_bytes().splitlines()))
        for key,value in (("exits",[0,10**6]),("affected",-1),("ceiling",0),("changed",0)):
            altered = deepcopy(rows)
            altered[0][key] = value
            with self.assertRaises(ValueError):
                readiness.check(altered,base)
        rows[0]["scores"][0] += .01
        with self.assertRaisesRegex(ValueError,"Unpaired"):
            readiness.check(rows,base)
