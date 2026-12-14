"""Handwritten data only. Exercise the same isolated processes as the two-map replay."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harness import wing_structure as core,wing_transfer as flow,wing_structure_audit as audit


def fixture():
    data,labels = {},{}
    for tag in 'AB':
        data[tag],labels[tag] = [],[]
        for i in range(12):
            d = i%2
            win = str(d)+'0'
            outcomes = {a:[int(a==win),0,-int(a!=win),-a.count('1')] for a in core.OLD}
            data[tag].append([[[0,d],[0,0]],outcomes])
            labels[tag].append([i,{a:'wipe' if a==win else 'draw' for a in core.OLD}])
    sums = audit.recount(data['A']+data['B'])
    old = {x+'/'+y:sums['/'.join(audit.legacy((x,y)))] for x in core.OLD for y in core.OLD}
    cp = dict(synthetic=True,line='native',generation=0,weights=dict(tables=['00','00'],scores=old))
    return data,labels,cp


class Structure(unittest.TestCase):
    def test_workers_and_independent_audit(self):
        data,labels,cp = fixture()
        with TemporaryDirectory() as folder:
            dest = Path(folder)/'experiment'
            lock = flow.experiment(dest,data,[],cp,fixture=True)
            check = audit.verify(dest,lock,cp,data,[],labels)
            self.assertTrue(check['preserved'] and check['screen'])
            self.assertEqual(check['delta'],12)
            fold = check['folds']['A']
            self.assertEqual((fold['S'],fold['E'],fold['eligible']),('00/00','0100/0000',8))
            self.assertEqual(fold['role_changes'],[6,0])
            self.assertEqual(fold['transitions'],[[0,6],[0,6]])
            self.assertEqual(check['imported']['reused'],384)
            cp['weights']['scores']['00/00'][0]+=1
            with self.assertRaises(ValueError):
                audit.verify(dest,lock,cp,data,[],labels)

    def test_tie_and_unobserved_cell(self):
        # A change in a never observed cell cannot improve the fitted model.
        data,_,_ = fixture()
        for _,arms in data['A']:
            for a in arms:
                arms[a]=[int(a=='10'),0,0,0]
        fit = flow.call('fit',batch=data['A'])
        s,e = fit['models']
        self.assertEqual(s['tables'],['1100','0000'])
        self.assertEqual(e['tables'],s['tables'])
        self.assertEqual(fit['distance'],0)
        self.assertEqual(core.choose(e['tables'],e['fallback'],[[1,1],[1,0]]),'00')
        self.assertEqual(core.choose(e['tables'],e['fallback'],[[0,None],[0,1]]),'10')
        # A score tie also holds when an observed cell can change at no cost.
        for (v,arms) in data['A']:
            if v[0][1]==1:
                arms['00']=arms['10']
        self.assertEqual(flow.call('fit',batch=data['A'])['distance'],0)

    def test_sources_and_pairing(self):
        data,_,cp = fixture()
        with self.assertRaisesRegex(ValueError,'wrong parent'):
            flow.call('migrate',batch=data['A']+data['B'],cp=cp,digest='f'*64)
        models = flow.call('fit',batch=data['A'])['models']
        ids = list(map(core.key,models))
        views = [v for v,_ in data['B']]
        with self.assertRaisesRegex(ValueError,'identity'):
            flow.call('predict',models=models,ids=ids[::-1],views=views)
        models[1]['roles'].reverse()
        with self.assertRaisesRegex(ValueError,'binding'):
            flow.call('predict',models=models,ids=list(map(core.key,models)),views=views)
        del data['A'][0][1]['11']
        with self.assertRaisesRegex(ValueError,'schema'):
            flow.call('fit',batch=data['A'])

    def test_geometry_and_mismatch(self):
        def record():
            return dict(ids=[1,2],fixture=dict(elite=7,hunter=9),arm='00',
                 trace=[[0,{'1':dict(hull=7,removed=False),'2':dict(hull=9,removed=False)}]],
                 receipts=dict(resident='DDAWING id=1 role=outpost bit=1 bias=0 weight=0 patrol=0 post=7',
                               hunter='DDAWING id=2 role=hunter bit=0 bias=0 weight=0 patrol=0 post=9'))
        edges = {7:[9,9],9:[7,11]}
        self.assertEqual(flow.observation(record(),edges),[[1,0],[0,1]])
        r = record()
        r['trace'][0][1]['1']['hull']=9
        with self.assertRaises(ValueError):
            flow.observation(r,edges)
        r = record()
        r['receipts']['resident']=r['receipts']['resident'].replace('post=7','post=9')
        with self.assertRaises(ValueError):
            flow.observation(r,edges)
        with self.assertRaises(ValueError):
            flow.observation(record(),{7:[9]})

    def test_no_gain_not_a_pass(self):
        data,labels,cp = fixture()
        for v,_ in data['B']:
            v[0][1]=1-v[0][1]
        # The single-input scores are unchanged by a pure d inversion.
        with TemporaryDirectory() as folder:
            dest = Path(folder)/'experiment'
            lock = flow.experiment(dest,data,[],cp,fixture=True)
            result = audit.verify(dest,lock,cp,data,[],labels)
            self.assertFalse(result['screen'])
            self.assertEqual(result['delta'],-12)


if __name__=='__main__':
    unittest.main()
