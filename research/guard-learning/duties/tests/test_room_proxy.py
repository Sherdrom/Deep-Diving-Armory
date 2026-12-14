"""All data here are invented clock/role fixtures. Never invokes an episode."""
from copy import deepcopy
from unittest import TestCase,main
from harness import room_proxy as p,room_proxy_audit as q


class Contract(TestCase):
    def test_missing_and_invalid(self):
        def x(v):
            return p.classify(v,{1,2},1,2,30,True)
        self.assertEqual(x([(0,[0,0]),(30,[3,3])]),(0,None,'none'))
        self.assertEqual(x([(0,[1,1]),(30,[2,1])]),(1,0,'early'))
        self.assertEqual(x([(0,[1,2]),(30,[1,1])]),(1,30,'terminal'))
        for bad in ([],[(0,[1,2])],[(30,[1,1])],[(0,[1,2]),(30,[1,None])],[(0,[1,2]),(30,[1])]):
            self.assertEqual(x(bad),(None,None,'unknown'))

    def test_hunt_late(self):
        def snap(t,hit):
            s = {str(i):dict(hull=i,dead=False,down=False,lastattacker=0) for i in (1,2)}
            if hit:
                s['2'].update(hull=1,down=True,lastattacker=1)
            return dict(final=s,ticks=t,win=hit)
        r = dict(snap(1800,False),fixture=dict(hunters=1),hunters=[1],entrant=2,
                 movement=[[0,1,2],[1830,1,1]],at90=snap(1890,True))
        for task,y in (('hunt30',0),('hunt',1)):
            out = p.endpoint(task,r,{1,2})
            q.validate(task,r,{1,2},out)
            self.assertEqual((out['x'],out['y']),(y,y))
        r['at90']['win']=False
        with self.assertRaises(ValueError):
            p.endpoint('hunt',r,{1,2})

    def test_station_roles_and_clock(self):
        ids=[1,2,3,4,5]
        d={str(i):dict(hull=i,dead=False,down=False,removed=False,captured=False) for i in ids}
        gone=deepcopy(d)
        for i in ('3','5'):
            gone[i]['hull']=6
        r=dict(ids=ids,exit=6,entrants=[3,5],requiredIds=[1,4],end='withdraw',
               trace=[[0,d],[30,gone],[270,gone]])
        gone['1']['hull']=6
        valid=set(range(1,7))
        z=p.endpoint('test',r,valid)
        self.assertEqual(z['x'],0)
        q.validate('test',r,valid,z)
        r['trace'][-1][0]=240
        with self.assertRaises(AssertionError):
            q.validate('test',r,valid,z)

    def test_directions(self):
        groups=[]
        for i,(a,b,c,d) in enumerate([(1,1,1,1),(0,0,0,0),(1,0,0,1),(1,1,1,0),(1,0,1,1)]):
            groups.append(dict(wing=dict(x=a,y=c,line=i),patrol=dict(x=b,y=d,line=i+5)))
        z=p.comparisons(groups)
        self.assertEqual((z['ties'],z['opposite'],z['xOnlyTie'],z['yOnlyTie'],z['mismatch']),(2,1,1,1,3))
        self.assertEqual(p.comparisons(groups[2:3])['order'],'reversed')
        self.assertEqual(p.comparisons(groups[:2])['order'],'zero')
        q.cross(dict(enumerate(groups)),z)
        groups[-1]['wing']['x']=None
        self.assertEqual(p.comparisons(groups)['denom'],4)

    def test_incomplete_or_mismatched(self):
        rows=[dict(seed=17152+i,arm=arm,fixture={'id':i},build=p.BUILD,prepared=[],at90=dict(win=False))
              for i in range(16) for arm in p.ARMS]
        self.assertEqual(len(p.indexed(rows,'hunt')),16)
        for change in ({'arm':'patrol'},{'fixture':{}},{'build':'x'}):
            with self.assertRaises(ValueError):
                p.indexed([dict(rows[0],**change)]+rows[1:],'hunt')
        with self.assertRaises(ValueError):
            p.indexed(rows[:-1],'hunt')


if __name__=='__main__':
    main()
