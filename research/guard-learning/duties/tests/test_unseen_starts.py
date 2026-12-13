from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import unseen_starts as study
from patrol import route_native as native


class UnseenStartsTests(TestCase):
    def test_archived_openings_survive_without_trial_logs(self):
        data = study.ARCHIVED_OPENINGS.read_bytes()
        self.assertEqual(sha256(data).hexdigest(),
                         "873373d50722e24bf5e9e58c72436d86188374f2300f57f94dca13790bf7e9e4")
        with TemporaryDirectory() as empty, patch.object(study, "ROOT", Path(empty)):
            station, hunts, used = study.inventory(study.sources())
        self.assertEqual((len(station), len(hunts), len(used)), (72, 39, 107))

    def test_old_sequence_and_cache(self):
        native._starts.cache_clear()
        opts = [native.opening(i) for i in range(28000,28128)]
        self.assertEqual(sha256(json.dumps(opts,sort_keys=True).encode()).hexdigest(),
                         "c024906a42f6354a534d90ed6f5f9bf080b274dd19c3cf30d83bd4f8e2702813")
        self.assertEqual(native._starts.cache_info().misses,2)
        opts[0]["home"] = -1
        self.assertNotEqual(native.opening(28000)["home"], -1)
        layout = opts[0]["layout"]
        data = (native.MOD/"sub"/(layout+".sub")).read_bytes()
        with self.assertRaisesRegex(ValueError, "Map changed"):
            native._starts(layout, data+b"\x00")

    def test_identifiers_only(self):
        f = native.opening(28160)
        stream = BytesIO(b'{}\n'+json.dumps(dict(seed=28160,fixture=f)).encode())
        station,hunts,used = study.inventory(study.rows(stream))
        self.assertEqual(station,set())
        self.assertEqual(used,{28160})
        self.assertIn(study.hunt_key(dict(f,hunterKit=-1),9),hunts)
        self.assertNotIn(study.hunt_key(f,8),hunts)
        with self.assertRaises(ValueError):
            study.inventory([(28160,0,f)])

    def test_skip_repeated_ids_and_profiles_preserving_strata(self):
        key = study.hunt_key(native.opening(28161),study.tier(28161))
        groups = study.propose({28160},{key},28160,3)
        keys = set()
        for group in groups:
            self.assertEqual([s%16 for s in group],list(range(16)))
            self.assertEqual(sum(study.tier(s)==8 for s in group),8)
            self.assertNotIn(28160,group)
            keys.update(study.hunt_key(native.opening(s),study.tier(s)) for s in group)
        self.assertNotIn(key,keys)
        self.assertEqual(len(keys),48)
        with self.assertRaises(ValueError):
            study.propose(set(),set(),28161,1)
        with self.assertRaises(ValueError):
            study.propose({28160},set(),28160,1,1)
        with self.assertRaises(ValueError):
            study.propose(set(),set(),28160,-1)

    def test_geometry_reuse_and_reserved_openings(self):
        seed = 27911
        f = native.opening(seed)
        prior = {study.hunt_key(f,9)}
        self.assertEqual(study.exposure([[seed,seed],[seed]],prior)[1],
                         dict(distinct=1,historical=1,earlierBlock=1,fresh=0))
        with patch.object(study,"sources",return_value=[]):
            result = study.report(1,27904)
        self.assertNotIn(seed,result["development"]["huntSeeds"][0])
        offsets = result["development"]["stationLayoutOffsets"][0]
        self.assertEqual(offsets,[1,1,0,0,0,0,1,0])
        with self.assertRaises(ValueError):
            study.station_offsets(set(),101)
