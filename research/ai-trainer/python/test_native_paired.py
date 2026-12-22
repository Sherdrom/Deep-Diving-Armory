"""Protocol checks with synthetic outcomes, no dedicated worlds."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'native'))
import paired_accept as runner
import paired_score as score


def demo(winner='timeout', sight=30):
    alive = [0 if winner=='team1' else 3,0 if winner=='team0' else 2]
    return dict(winner=winner,alive0=alive[0],alive1=alive[1],seconds=120,frames=7200,
                ending=[dict(dead=i>=n,incapacitated=i>=n) for n in alive for i in range(5)],
                firstTeamSight=[sight,sight],firstSight=sight,firstDown=720,firstTeamDown=[720,750],
                firstRemnant=6000)


class NativePairTest(unittest.TestCase):
    def test_balanced_batches(self):
        groups = runner.schedule()
        self.assertEqual(24,len({x['seed'] for x in groups}))
        self.assertEqual(72,len(runner.jobs(groups)))
        for b in (0,1):
            g = [t for t in groups if t['batch']==b]
            self.assertEqual([2]*6,sorted(Counter(tuple(t['order']) for t in g).values()))
            for m in runner.ARENA_MAPS:
                rows = [t for t in g if t['map']==m]
                self.assertEqual([2,2],sorted(Counter(t['team0Faction'] for t in rows).values()))
                self.assertEqual([2,2],sorted(Counter(t['side'] for t in rows).values()))
                self.assertEqual({(t['home'],t['target']) for t in rows},set(runner.OPENINGS[m]))
                self.assertTrue(all(t['maxFrames']==(10800 if m==runner.ARENA_MAPS[2] else 7200) for t in rows))

    def test_only_one_side_differs(self):
        for g in runner.schedule():
            variants={t['arm']:t for t in runner.jobs([g])}
            for s in (0,1):
                other = variants[score.ARMS[s+1]]
                self.assertEqual({k for k,v in variants['mirror'].items() if other[k]!=v},{'arm',f'team{s}Combat'})
                self.assertEqual(other[f'team{s}Combat'],'learned')
        files = runner.roster()
        self.assertEqual(runner.sha(files['learned']),runner.BASE_SHA)
        self.assertEqual(runner.sha(files['t0_cmb']),runner.sha(files['t1_cmb']))

    def test_mirror_shared_and_timeout_denominator(self):
        triples = [[demo('team0'),demo('team0'),demo('team1')],[demo(),demo(),demo()]]
        result = score.group(triples,(0,1),np.array([[1,1],[2,0],[0,2]]))
        self.assertEqual(result['baseline']['physicalGames'],2)
        self.assertEqual(result['baseline']['n'],4)
        self.assertEqual(result['baseline']['losses'],1)
        self.assertEqual(result['baseline']['timeouts'],2)
        self.assertEqual(result['candidate']['physicalGames'],4)
        self.assertEqual(result['delta']['wins'],25.)
        self.assertEqual(result['delta']['timeouts'],0.)
        self.assertEqual(result['baseline']['timing']['firstToDown']['mean'],11.5)

    def test_timeout_and_casualties(self):
        for when,group in [(None,'noSight'),(30,'remnants')]:
            data = dict(zip(score.METRICS,score.measure(demo(sight=when),0)))
            self.assertEqual(data[group],1)
            self.assertEqual(data['dead'],2)
            self.assertEqual(data['incapacitated'],0)
            self.assertEqual(data['first'],0)
        r=demo()
        r['alive1']=3
        self.assertEqual(dict(zip(score.METRICS,score.measure(r,0)))['stalemate'],1)

    def test_id_float_and_real_equipment(self):
        d = runner.RUNS/'guard-pace-EFfHLytR/validation-native.json'
        units = json.loads(d.read_text())['rows'][0]['opening']['units']
        release = [dict(active=True,team=i//5,slot=i%5,prefab=str(i),hull=1,x=u['x'],y=u['y'],vitality=100)
                   for i,u in enumerate(units)]
        ref = dict(opening=dict(units=units,hulls=[]),release=dict(actors=release))
        alt = deepcopy(ref)
        u=alt['opening']['units'][0]
        u['id'] += 2
        u['items'].reverse()
        u['x'] += .01
        cfg = dict(positionTolerance=.1,numericTolerance=.001)
        self.assertTrue(score.compare(ref,alt,cfg)['comparable'])
        self.assertFalse(score.compare(ref,alt,cfg)['raw'])
        u['firearms'][0]['rounds'] -= 1
        self.assertFalse(score.compare(ref,alt,cfg)['comparable'])
        u['firearms'][0]['rounds'] += 1
        alt['release']['actors'][1]['y'] += 2
        self.assertFalse(score.compare(ref,alt,cfg)['comparable'])

    def test_comparability_overrides_positive_result(self):
        keys = ('all/all/both','0/all/both','1/all/both','all/all/attack','all/all/defense')
        groups = {k:dict(delta={'wins':4},ci95={'wins':[.2,8]}) for k in keys}
        self.assertTrue(score.verdict(groups,[dict(comparable=True)],True)['passed'])
        self.assertFalse(score.verdict(groups,[dict(comparable=False)],True)['passed'])
        groups['1/all/both']['delta']['wins']=0
        self.assertFalse(score.verdict(groups,[dict(comparable=True)],True)['passed'])

    def test_hull_numbers_are_not_geometry(self):
        from paired_report import split_geometry
        hulls = [dict(id=i,x=1,y=2,width=3,height=4,range=800+i) for i in (1,2)]
        units=[dict(id=i,x=10*i,y=20,items=[],talents=[]) for i in range(10)]
        a=dict(opening=dict(hulls=hulls,units=units),release=dict(actors=units))
        b=deepcopy(a)
        b['opening']['hulls'].reverse()
        b['opening']['hulls'][0]['id']=3
        info=dict(seed=1,map='test',arm='defense',comparable=True,raw=False,geometry=True,slots=[])
        result=split_geometry(a,b,info,.1)
        self.assertFalse(result['sameHullXYWHByID'])
        self.assertTrue(result['exactHullXYWH'] and result['equalRanges'])
        b['opening']['hulls'][0]['range']+=10
        self.assertEqual(split_geometry(a,b,info,.1)['maxRangeDiff'],10)
        b['opening']['hulls'].pop()
        self.assertIsNone(split_geometry(a,b,info,.1)['equalRanges'])
