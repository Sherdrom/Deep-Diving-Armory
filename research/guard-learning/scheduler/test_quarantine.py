"""Only synthetic rows. No launches, training, or writes under the scheduler library."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controller import digest, encode, read, save
from quarantine import second_stream, key, guarded_end


class SecondPrefix(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p=Path(d.name)
        (self.p/'capture').mkdir()
        save(self.p/'freeze.json',{'scope':'test'})
        self.log=[]
        self.rows=[]
        for i,g in enumerate(['first','second']):
            def emit(kind, tick=0, **data):
                self.log.append(dict(game=g,kind=kind,tick=tick,pid=8,data=data))
            seq=[]
            def add(channel, **data):
                seq.append(dict(episode=g,ordinal=len(seq)+1,frame=1,channel=channel,data=data))
            emit('binding')
            add('starts')
            emit('life_motion')
            for j in range(i+1):
                ticket=dict(game=g,seat='h1',seq=j+1,call=j+1,frame=1)
                wire=encode(dict(context=dict(ticket,legal=[32]))).decode()
                ticket['binding']=digest(wire.encode())
                add('enter')
                add('route_inputs',wire=wire,binding=ticket['binding'])
                add('ranks',episode=g,seat='h1',seq=j+1,frame=1,legal=[32])
                emit('life_request',1,slot=1,seq=j+1)
                emit('proposal',1,ticket=ticket,sample=dict(index=0))
                emit('choice',1,n=j+1,ticket=ticket,index=0)
                add('execution')
                add('return')
                add('actions',end=1)
            emit('life_motion',1)
            if i==0:
                add('positions')
                emit('round_end',1,requests=1)
                save(self.p/'prefix0.json',dict(beforeAck=True,index=0,pid=8,freeze=key(read(self.p/'freeze.json')),
                     offer='one',events=digest(b''.join(map(encode,self.log))),total=len(self.log),
                     runtime=digest(b''.join(map(encode,seq)))))
                emit('ack',1,offer='one')
                emit('between_check',1)
                emit('between',1)
            self.rows.extend(seq)
        self.log.append(dict(game='second',pid=8,kind='life_motion',tick=2,data={}))

    def write(self):
        def write(k,rows):
            raw=b''.join(map(encode,rows))
            (self.p/'capture'/(k+'.jsonl')).write_bytes(raw)
            return digest(raw)
        sha=write('events',self.log)
        save(self.p/'stopped-prefix.json',dict(whole=sha,completeLines=len(self.log),
             totalLines=len(self.log)),replace=True)
        write('runtime',self.rows)
        for name in ['route_inputs','ranks','actions']:
            write(name,[r['data'] for r in self.rows if r['channel']==name])

    def check(self,cut=True):
        return second_stream(self.p,'first','second',cut)

    def test_interrupted_lane_alone_needs_one_extra_number(self):
        def proof(a,b,left=False):
            return guarded_end([dict(counter=range(a)),dict(counter=range(b))],7509,
                               [dict(interrupted=left),dict(interrupted=not left)])
        check=proof(17,19)
        self.assertEqual((check['possibleUnlogged'],check['unobservedGuard'],check['next']),
                         (7548,[7547,7548],7549))
        self.assertEqual(proof(19,17)['next'],7547)
        self.assertEqual(proof(19,19,True)['next'],7549)
        self.assertEqual(proof(19,19,True)['possibleUnlogged'],7547)

    def test_closed_old_actions_are_allowed_after_the_ack(self):
        self.write()
        receipt=self.check()
        self.assertEqual((receipt['lastTick'],receipt['runtimeFrame']),(2,1))
        (self.p/'release1.json').touch()
        with self.assertRaisesRegex(ValueError,'scope'):
            self.check()

    def test_torn_or_wrong_source(self):
        self.write()
        path=self.p/'capture/events.jsonl'
        path.write_bytes(path.read_bytes().rstrip())
        with self.assertRaisesRegex(ValueError,'partial'):
            self.check()
        self.log[1]['data']={'forged': True}
        self.write()
        with self.assertRaisesRegex(ValueError,'first prefix'):
            self.check()

    def test_misplaced_or_pending_request(self):
        self.log[-5]['data']['slot']=0
        self.write()
        with self.assertRaisesRegex(ValueError,'origin'):
            self.check()
        self.log.pop(-3)
        self.write()
        with self.assertRaisesRegex(ValueError,'open request'):
            self.check()

    def test_runtime_restart_and_action_cut(self):
        self.rows[-1]['ordinal']=1
        self.write()
        with self.assertRaisesRegex(ValueError,'stream order'):
            self.check()
        self.rows.pop()
        self.write()
        with self.assertRaisesRegex(ValueError,'second cancellation'):
            self.check()

    def test_completed_side_has_one_specific_fault(self):
        for k in ('isolated','clear_check'):
            self.log.append(dict(game='second',kind=k,tick=2,pid=8,data=dict(counts={'coroutines':1})))
        self.log.append(dict(game='second',kind='round_end',tick=2,pid=8,data=dict(requests=2)))
        self.rows.append(dict(self.rows[-1],channel='positions',ordinal=self.rows[-1]['ordinal']+1,frame=2))
        self.write()
        self.assertFalse(self.check(False)['interrupted'])
        with self.assertRaisesRegex(ValueError,'second cancellation'):
            self.check()
        self.log[-2]['data']['counts']['bodies']=1
        self.write()
        with self.assertRaisesRegex(ValueError,'cleanup failure'):
            self.check(False)


if __name__=='__main__':
    unittest.main()
