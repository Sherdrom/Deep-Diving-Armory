"""Check the independent reader against signed originals and in-memory mutations only."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
import switches

FIRST='ae648746fbc0bef0f3fe0272aab547c0acc189465d0646d46783599787257880'
SECOND='179d7a9d9870c8f49ca8da0d45a9c63ee957998a586f4044ec6598872dc5ee1e'


def data(folder):
    run,case=audit.ACCEPTED[0]
    f=folder/('patrol-stability-'+run+'.zip')
    report=audit.audit(1,f,FIRST)
    g=next(x for x in report['games'] if x['mode']=='guarded' and any(q['veto'] for q in x['choices']))
    slot,i=g['slot'],g['index']
    with ZipFile(f) as z:
        def read(name):
            return z.read('evidence/run/output/'+slot+'/'+name)
        def raw(name):
            return list(map(json.loads,read('capture/'+name+'.jsonl').splitlines()))
        model=json.loads(z.read('evidence/run/pending/intent.json'))
        item=json.loads(z.read('evidence/receipt.json'))['arms'][slot]['rounds'][i]
        decision=json.loads(read('result.json'))['decisions'][i]
        args=dict(model=model,slot=slot,i=i,mode='guarded',item=item,decision=decision,
                  rows=raw('intent'+str(i)),events=raw('events'),runtime=raw('runtime'))
    return audit.reader(case['seeds']),g,args


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader,cls.g,cls.args=data(FOLDER)
        cls.v=next(q for q in cls.g['choices'] if q['veto'])
        cls.hit=next(q for q in cls.g['choices'] if q.get('reason')=='entered')

    def refuse(self,why,**changes):
        with self.assertRaisesRegex(ValueError,why):
            self.reader.episode(**dict(self.args,**changes))

    def test_unaltered(self):
        self.assertEqual(self.reader.episode(**self.args),self.g)
        self.assertEqual(self.g['chains']['longestObserved'],1)
        self.assertTrue(self.v['preserved']['moreFrames']>0)

    def test_wrong_plan(self):
        wrong=audit.reader([27255,27262], audit.W1_PLAN)
        with self.assertRaisesRegex(ValueError,'release binding'):
            wrong.archive(FOLDER/('patrol-stability-'+audit.ACCEPTED[0][0]+'.zip'),FIRST,'a')

    def test_stopped_lane_never_accepted(self):
        self.assertTrue(set(list(audit.MATRIX)[2:]).isdisjoint(k for k,_ in audit.ACCEPTED))

    def test_other_lane(self):
        self.refuse('scope or cleanup',mode='open')

    def test_veto_and_history(self):
        for k,v,msg in [('protectedRank',False,'rank history'),('veto',False,'rank history'),
                        ('applied',True,'authority'),('suggested',False,'authority'),
                        ('options',35,'veto changed'),('oldGoal',999,'veto changed'),
                        ('activeSeq',999,'veto changed'),('ranked',True,'extra ranking')]:
            with self.subTest(k=k):
                x=deepcopy(self.args['rows'])
                x[self.v['row']-1][k]=v
                self.refuse(msg,rows=x)

    def test_false_new_rank(self):
        x=list(self.args['runtime'])
        ref=self.v['returned']-1
        x.insert(ref,deepcopy(x[self.v['preserved']['rank']-1]))
        self.refuse('unexpected extra ranking',runtime=x)

    def test_forced_untouched(self):
        x=deepcopy(self.args['rows'])
        q=next(row for row in x if row['branch']=='no_goal')
        q['ranked']=False
        self.refuse('extra ranking',rows=x)

    def test_forged_outcome(self):
        for ref,k in [('execution','goal'),('callback','goal'),('close','target')]:
            with self.subTest(ref=ref):
                x=list(self.args['runtime'])
                i=self.hit[ref]-1
                x[i]=deepcopy(x[i])
                x[i]['data'][k]=999
                self.refuse('invalid replacement|dispatch',runtime=x)

    def test_no_future_feedback_into_memory(self):
        x=deepcopy(self.args['rows'])
        x[0]['h'][1]=0.8
        self.refuse('memory or score',rows=x)

    def test_forged_switch(self):
        x=list(self.args['runtime'])
        k=self.v['preserved']['close']-2
        self.assertEqual(x[k]['channel'],'switches')
        x[k]=deepcopy(x[k])
        x[k]['data']['frame']+=1
        with self.assertRaisesRegex(ValueError,'wrong switch closure'):
            switches.attribute(self.g,x,self.args['rows'])

    def test_next_call_on_same_seat(self):
        result=switches.attribute(self.g, self.args['runtime'], self.args['rows'])
        first=next(q for q in result['actions'] if q['vetoAt'] is not None)
        self.assertEqual((first['seat'],first['goal'],first['next']),('h0',115,'Listen'))
        r=first['resume']
        self.assertEqual((r['enter'],r['frame'],r['goal'],r['rank']),(5794,1583,157,5797))
        self.assertTrue(r['received'] and r['priorInLegal'] and r['changed'])
        self.assertFalse(r['eligible'] or r['applied'])
        self.assertEqual(r['branch'],'no_goal')
        # The same seat has no next call if that prefix is all that was observed.
        rows=list(enumerate(self.args['runtime'][:r['enter']-1],1))
        self.assertIsNone(switches.next_request(self.g,rows,{},first['actionLine'],
                          rows[first['actionLine']-1][1]['data']))

    def test_mismatched_successor(self):
        x=list(self.args['runtime'])
        x[5796]=deepcopy(x[5796])
        x[5796]['data']['pick']['actual']=115
        with self.assertRaisesRegex(ValueError,'successor goal'):
            switches.attribute(self.g,x,self.args['rows'])

    def test_turnover_requires_adjacent_dispatches(self):
        def action(target, at):
            return dict(start=at, issued=at, end=at+15, target=target, outcome='interrupted',
                        reason='policy_change', legal=[1,2])
        a, b=action(1,2),action(2,62)
        moves={('h0',1):(10,a), ('h0',2):(20,b), ('h1',1):(12,action(3,10))}
        result=switches.turnover(moves,{('h0',1):(9,dict(next='Listen'))})
        self.assertEqual(len(result),1)
        self.assertEqual((result[0]['engine'],result[0]['issuedGap'],result[0]['pause']),('Listen',60,45))
        for key,value in [('issued',None),('target',2),('outcome','completed')]:
            altered=deepcopy(moves)
            altered['h0',1][1][key]=value
            self.assertEqual(switches.turnover(altered,{}),[])
        moves['h0',3]=moves.pop(('h0',2))
        with self.assertRaisesRegex(ValueError,'discontinuous'):
            switches.turnover(moves,{})

    def test_swapped_archive(self):
        name=audit.ACCEPTED[1][0]
        path=FOLDER/('patrol-stability-'+name+'.zip')
        with self.assertRaisesRegex(ValueError,'archive digest'):
            audit.audit(2,path,FIRST)
        with self.assertRaisesRegex(ValueError,'release binding'):
            audit.audit(1,path,SECOND)


if __name__=='__main__':
    FOLDER=Path(sys.argv.pop(1))
    unittest.main()
