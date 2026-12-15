import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import startup as s


def guard(level=1,at=1,site='host.account',prev=None):
    return dict(previous='0'*64 if prev is None else s.key(prev),scope='wave-a-b',
                seq=1 if prev is None else prev['seq']+1,at=at,site=site,errors={},hit=[],
                injected=None,decision={1:'normal',2:'warning',4:'critical-grace'}[level],
                raw=dict(pressure=level,disk=13*1024**3,physical=16*1024**3),
                thresholds=dict(pressure=s.GUARD,cap=2,load=177,disk=12*1024**3,physical=12*1024**3,
                                one=1536*1024**2,rss=2560*1024**2),
                basis={'0':dict(bytes=7),'1':dict(bytes=10)},combined=17)


def cold_case():
    base=dict(cursor=100,step=10,state='0'*64,model=s.sha(b'model'))
    packet=s.encoded(dict(game='z',index=0,slot=0,start=base['cursor'],state=base['state'],
                          model=base['model'],step=base['step'],weights='model'))
    stream=[dict(kind=k,pid=555,game='',tick=0,mono=100+i,data={})
            for i,k in enumerate(['boot','hook','hook','content','ready','binding'])]
    stream[4]['data'].update(peer=None,started=False,steam=False,clients=0,errors=[])
    stream[5].update(game='z',data=dict(index=0,packet=s.sha(packet)))
    obs=dict(pid=555,started=99,stageSend=117,cold=276,maxRSSBytes=8192,
             samples=[dict(at=103,rssAt=104.1)])
    issue=dict(sample=1,at=104.8,packet=s.sha(packet))
    return list(map(s.encoded,stream)),obs,issue,packet,base


class StartupTests(unittest.TestCase):
    def test_two_clocks(self):
        proof,data=s.cold(0,*cold_case())
        self.assertEqual(data['initSeconds'],5)
        self.assertEqual(proof['ready'],104)
        self.assertAlmostEqual(data['waitSeconds'],.8)
        self.assertEqual(data['loadHeadroom'],159)
        pair=dict(a=proof,b=dict(pid=777,prefix='0'*64,ready=104.7))
        s.joint(pair,dict(a=dict(at=104.8,workers=pair),b=dict(at=105.2,workers=pair)))

    def test_both_ready_required(self):
        a=dict(pid=31,ready=1,prefix='1'*64)
        b=dict(pid=47,ready=8,prefix='2'*64)
        proofs=dict(a=a,b=b)
        joins=dict(a=dict(at=8,workers=proofs),b=dict(at=8.1,workers=proofs))
        with self.assertRaisesRegex(ValueError,'missed readiness'):
            s.joint(proofs,dict(joins,a=dict(joins['a'],at=7.9)))
        with self.assertRaisesRegex(ValueError,'pair binding'):
            s.joint(dict(proofs,b=dict(b,prefix='3'*64)),joins)
        with self.assertRaisesRegex(ValueError,'slots'):
            s.joint(dict(proofs,b=dict(b,pid=31)),joins)

    def test_before_binding(self):
        case=cold_case()
        for index,change in [(1,dict(cold=277)),(1,dict(pid=999)),(1,dict(stageSend=104.9)),
                             (2,dict(sample=2)),(2,dict(at=105.1)),(2,dict(sample=True)),
                             (2,dict(at=103.8)),(4,dict(cursor=101)),(4,dict(step=9))]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                changed=list(copy.deepcopy(case))
                changed[index].update(change)
                s.cold(0,*changed)
        rows=case[0]
        row=s.decode(rows[4])
        row['data']['peer']=True
        rows[4]=s.encoded(row)
        with self.assertRaisesRegex(ValueError,'isolation'):
            s.cold(0,*case)

    def test_pressure_and_reset(self):
        chain=[]
        for level,at in [(1,0),(2,1),(4,2),(4,6.99),(1,7),(4,8),(2,14)]:
            chain.append(guard(level,at,prev=chain[-1] if chain else None))
        self.assertEqual(s.pressure(chain)['decisions'],{'normal':2,'warning':2,'critical-grace':3})
        with self.assertRaisesRegex(ValueError,'pressure stop'):
            s.pressure([chain[0],guard(4,1,'dispatch',chain[0])])
        with self.assertRaisesRegex(ValueError,'pressure stop'):
            s.pressure(chain[:3]+[guard(4,7,prev=chain[2])])
        with self.assertRaisesRegex(ValueError,'previous'):
            s.pressure(chain[:3]+[dict(chain[3],previous='0'*64)])

    def test_limits(self):
        for change in (dict(injected=1),dict(combined=18),dict(hit=['disk']),
                       dict(raw=dict(guard()['raw'],disk=1024)),
                       dict(thresholds=dict(guard()['thresholds'],load=180))):
            with self.subTest(change=change),self.assertRaises(ValueError):
                s.pressure([dict(guard(),**change)])

    def test_identity(self):
        g=guard()
        g.update(pid=7,number=1,one=7)
        sample=dict(pid=7,birth=100,exe='mock',parent=1,children=0,ip=0,guard=1,
                    rss=7,combined=17,decision='normal',rssAt=1,**g['raw'])
        rec=dict(pid=7,started=0,waitPid=7,exit=0,gone=True,owner=1,birth=100,fault='',
                 samples=[dict(sample,kind='live')])
        rows=[dict(kind='spawn',data=dict(pid=7,started=0,exe='mock')),
              dict(kind='sample',data=sample),dict(kind='wait',data=dict(pid=7,exit=0)),
              dict(kind='gone',data=dict(pid=7,gone=True))]
        s.process(rec,rows,[g])
        for bad in (dict(rec,waitPid=8),dict(rec,exit=1),dict(rec,samples=[]),
                    dict(rec,samples=[dict(rec['samples'][0],ip=1)]),dict(rec,owner=2)):
            with self.assertRaises(ValueError):
                s.process(bad,rows,[g])
        with self.assertRaises(ValueError):
            s.process(rec,rows,[dict(g,number=3)])


if __name__=='__main__':
    unittest.main()
