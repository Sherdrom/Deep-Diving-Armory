"""The two historical functions run on tiny, fixed, asymmetric data. No simulation."""
from dataclasses import replace
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from harness import following as old70, leaf_value as old68, report_preflight as pre
from harness.named_report import Blocked, Report


def reject_play(*args,**kw):
    raise AssertionError('No matches permitted')


def sources(shared=False,distance=False):
    return [(side,name,side+'/'+name,side+'/'+('D' if shared and name=='F' else name))
            for side in (('seekers',) if distance else ('runners','seekers'))
            for name in (('A','Q2','QV') if distance else ('Z','D','F'))]


def legacy_scores(book,data):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        zero = {p.side:old70.b.zero(p.side) for p in book.panels}
        keys = {k:old70.sha(v) for k,v in zero.items()}
        panel = {p.side:list(p.opponents) for p in book.panels}
        plan = dict(zero=keys,source=dict(external=panel),bootstrap=list(range(70026,70031)))
        for i in range(1,5):
            foe = 'seekers' if i%2 else 'runners'
            for arm in ('D','F'):
                folder = root/arm/str(i)
                folder.mkdir(parents=True,exist_ok=True)
                old70.l.write(folder,'input.json',dict(foe=foe,train=keys[foe],active=keys[foe]))
            prior = root/'D'/str(i-1)
            prior.mkdir(exist_ok=True)
            old70.l.write(prior,'current.json',dict(models={foe:{keys[foe]:zero[foe]}}))
        indices = {k:[] for k in panel}
        count = 0
        with (root/'matches.jsonl').open('xb') as log:
            for slot,items in data.rows:
                refs = []
                for item in items:
                    refs.append(count)
                    count += 1
                    log.write(old70.encode(dict(game=item.game)))
                indices[slot.side].append(refs)
        old70.l.write(root,'external.json',indices)
        return {'contrasts':old70.aggregate(root,plan)['contrasts']}


def legacy_distance(book,data):
    graph = data.graphs['literal-0']
    graphs = [dict(graph,starts=[graph['start']])]
    rows = [(0,0,slot.opponent,{c.name:e.game for c,e in zip(book.panels[0].columns,items)})
            for slot,items in data.rows]
    return {'distance':{name:old68.distances(rows,graphs,name) for name in ('Q2','QV')}}


def suite():
    expected = pre.fixture()['expected']
    base,dist = pre.example(),pre.example('distance')
    outcomes = {}
    def check(name,book,errors=(),impl=Report,shared=False):
        calls = []
        def callback(bound):
            calls.append(id(bound.engine))
            assert bound.engine.book is book and type(bound.engine) is impl
            return bound(pre.probe(book,shared=shared))
        try:
            value = pre.before(book,callback,sources=sources(shared,book.metric=='distance'),implementation=impl)
        except Blocked as e:
            assert not calls and errors and sorted(str(e).split(','))==sorted(errors),(name,str(e),errors)
            outcomes[name] = dict(calls=0,blocked=str(e))
            return None
        assert not errors and len(calls)==1,name
        outcomes[name] = dict(calls=1)
        return value

    canonical = pre.independent(base,pre.probe(base))['contrasts']
    distance = pre.independent(dist,pre.probe(dist))['distance']
    for tag,groups in expected['distance'].items():
        for kind,counts in groups.items():
            assert [distance[tag][kind][k] for k in ('n','net')]==counts
    for name,report in canonical.items():
        assert sum(report['blocks'])==16*expected['signed']['both'][name]
        target,reference = name.split('-')
        for side,part in report['sides'].items():
            total = part['scores']['total']
            assert sum(part['blocks'])==16*expected['signed'][side][name]
            assert total['before']['net']==16*expected['nets'][side][reference]
            assert total['after']['net']==16*expected['nets'][side][target]

    captured = {}
    class Legacy(Report):
        def __call__(self,data):
            result = (legacy_scores if self.book.metric=='contrasts' else legacy_distance)(self.book,data)
            captured.update(result)
            return result
    check('legacy68',dist,expected['legacy_faults'][:4],Legacy)
    check('legacy70',base,expected['legacy_faults'][4:],Legacy)
    assert captured['contrasts']['D-F']==canonical['D-F']
    for order in permutations(('Z','D','F')):
        result = check('permutation_'+''.join(order),pre.example(order=order))
        assert result['contrasts']==canonical
    assert check('distance',dist)['distance']==distance
    shared = check('shared',pre.example(shared=True),shared=True)['contrasts']['D-F']
    assert shared['delta']==0 and all(sum(r['scores']['total']['after'][k] for k in ('wins','losses','draws'))==128
                                      for r in shared['sides'].values())

    left,right = base.panels
    z,d,f = left.columns
    def wrong(cols):
        return replace(base,panels=(replace(left,columns=cols),right))
    check('swapped_source',wrong((z,replace(d,name='F'),replace(f,name='D'))),['binding.sources'])
    check('wrong_role',replace(base,panels=(replace(left,side='seekers'),replace(right,side='runners'))),
          ['binding.sources'])
    check('missing_identity',wrong((z,d)),['binding.identity'])
    check('duplicate_identity',wrong((z,d,replace(f,source=d.source))),['binding.identity'])

    class Missing(Report):
        def __call__(self,data):
            return super().__call__(replace(data,rows=data.rows[1:]))
    class Duplicate(Report):
        def __call__(self,data):
            return super().__call__(replace(data,rows=data.rows+data.rows[:1]))
    class Sign(Report):
        def __call__(self,data):
            result = super().__call__(data)
            result['contrasts']['D-F']['delta'] *= -1
            return result
    class Perspective(Report):
        def project(self,data):
            boards,games = super().project(data)
            for slot,lookup in games.items():
                if slot.side=='runners':
                    for name,(score,path) in lookup.items():
                        lookup[name] = (-score,path)
            return boards,games
    class Direction(Report):
        def distances(self,boards,events):
            result = super().distances(boards,events)
            for table in result.values():
                table['closer'],table['farther'] = table['farther'],table['closer']
            return result
    class Target(Report):
        def contrast(self,events,names,target,reference):
            wrong = 'F' if (target,reference)==('D','Z') else target
            return super().contrast(events,names,wrong,reference)
    class Reference(Report):
        def contrast(self,events,names,target,reference):
            wrong = 'Z' if (target,reference)==('D','F') else reference
            return super().contrast(events,names,target,wrong)

    check('missing_pair',base,['pairs.missing'],Missing)
    check('duplicate_pair',base,['pairs.duplicate'],Duplicate)
    check('wrong_sign',base,['contrasts.D-F'],Sign)
    check('wrong_perspective',base,['contrasts.D-F','contrasts.D-Z','contrasts.F-Z'],Perspective)
    check('wrong_target',base,['contrasts.D-Z'],Target)
    check('wrong_reference',base,['contrasts.D-F'],Reference)
    check('reversed_distance',dist,expected['legacy_faults'][:4],Direction)
    assert all(outcomes[k]['calls']==0 for k in expected['block'])
    sums = {name:sum(value['blocks']) for name,value in captured['contrasts'].items()}
    return dict(cases=outcomes,accepted=sum(c['calls'] for c in outcomes.values()),
                blocked=sum(not c['calls'] for c in outcomes.values()),legacy_totals=sums,
                expected_totals={name:sum(value['blocks']) for name,value in canonical.items()},
                legacy_distance=captured['distance'],distance=distance)


class BoundReportTests(TestCase):
    def test_preflight(self):
        from unittest.mock import patch
        with patch.object(old70.a.duel,'play',reject_play),patch.object(old70.a.gen,'game',reject_play):
            self.assertEqual(suite()['blocked'],13)


if __name__=='__main__':
    old70.previous.forbid_games()
    print(json.dumps(suite(),sort_keys=True))
