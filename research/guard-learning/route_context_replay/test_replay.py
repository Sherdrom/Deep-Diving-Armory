"""Only hand-built checkpoints and the validation_context in-memory synthetic tapes."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import BytesIO
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import replay as r
import test_audit as toy
from replay import aln, audit, branch, decode, encode, head, key, sha

# Never install these in the CLI. This context only accepts the test reader's
# inert, expired identifiers. No executable, approval file, or claims directory.
def synthetic():
    return patch.multiple(audit, ALLOW=key(toy.REG), API=toy.API, CONTRACT=sha(toy.VERIFY),
                          DEPLOYED=list(map(key,toy.DEPLOY)))


def snapshot(step):
    model = dict(schema=head.SCHEMA, step=step, parent=key(['test',step-1]),
                 base=[1,0,0,4,1,0.5], theta=[(i%9-4)*step/4096 for i in range(64)])
    return dict(schema='six-checkpoint/1', seed=110, optimizer=dict(head.OPT), model=model,
                step=step, previous=key(['synthetic',step-1]), policy=key(model), cursor=step*100,
                velocity=[(i-30)/128 for i in range(64)])


def publications(root):
    previous = dict(state=key('earlier'), step=215)
    pub = {}
    for lane,(number,step) in r.EXPECTED.items():
        cp = snapshot(step)
        tag = key(['only-a-test',lane])
        suffix = f'{number:04d}-{tag[:16]}'
        filename = 'resident-finished-'+suffix+'.json'
        archive = root/('resident-wave-'+suffix+'.zip')
        member = 'evidence/run/hot/synthetic/batch-00002/child.json'
        anchor = dict(state=key(cp), model=cp['policy'], step=step, cursor=cp['cursor'])
        auth = dict(plan=tag,grant=key('synthetic-only'),wave=1,firstBatch=number-1)
        req = key(['not-a-release',lane])
        receipt = dict(status='PASS_RESIDENT_TRAINING',officialUpdates=2,parent=previous['state'],
                       privateHead=key(cp),request=req,authorization=auth,training=dict(parent=anchor))
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr(member,encode(cp))
            z.writestr('evidence/receipt.json',encode(receipt))
        f = dict(schema='resident-finished/1',status='PASS',head=anchor,previous=previous,
                 authorization=auth,lastBatch=number,request=req,member=member,receipt=key(receipt),
                 archive=dict(file=archive.name,sha256=sha(archive.read_bytes())))
        (root/filename).write_bytes(encode(f))
        previous = dict(anchor,file=filename,pin=key(f),receipt=f['receipt'])
        pub[lane] = {k:v for k,v in previous.items() if k!='cursor'}
    return pub


def pack(pub, alter=None, damage=None):
    # The original toy uses a null scorer; the new fixture has the real head's
    # six-column shape, two different sets of hand-written weights and momentum.
    old_lane, old_tapes = toy.lane_files, toy.tapes

    def tapes(job, binding, pid):
        events, raw, side, proof = old_tapes(job,binding,pid)
        ids,_,calls,end,_ = aln.host(job['episode'],events)
        ranks = aln.runtime(job['episode'],ids,raw,end,{s:aln.counters() for s in aln.SEATS})
        joined = []
        for n,(call,rank,item) in enumerate(zip(calls,ranks,side)):
            q = call['sample']
            scores,p,best,_ = head.forward(toy.STUB,rank['rows'],call['mask'])
            q.update(scores=scores,probabilities=p,index=head.pick(p,best,q['draw'])[0])
            if alter:
                alter(n,q)
            target = rank['legal'][q['index']] if rank['legal'] else 0
            idx = rank['line']
            raw[idx]['data']['pick']['actual'] = target
            if target:
                raw[idx+1]['data']['goal'] = target
                raw[idx+2]['data']['target'] = target
            events[call['choice']-1]['data'].update(index=q['index'],target=target)
            joined.append(dict(line=n+1,input=idx,proposal=call['proposal'],choice=call['choice'],
                               ticket=call['ticket'],sample=key(q),column=key(item)))
        proof['joined'] = key(joined)
        return events,raw,side,proof

    def lane_files(files,lane,step,damage):
        step = r.EXPECTED[lane][1]
        with patch.object(toy,'STUB',snapshot(step)['model']):
            arm,receipt,worker,table = old_lane(files,lane,step,damage)
        arm['published'] = pub[lane]
        return arm,receipt,worker,table

    with patch.multiple(toy,lane_files=lane_files,tapes=tapes):
        return toy.fixture(damage)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.pub = publications(self.root)

    def args(self,alter=None,pub=None):
        data,pin,req,approval = pack(pub or self.pub,alter)
        z = self.root/'input.zip'
        z.write_bytes(data.getvalue())
        independent = self.root/'journal.json'
        independent.write_bytes(encode(toy.synthetic(data,pin,req,approval)))
        return [z,pin,req,approval,independent,sha(independent.read_bytes()),self.root]

    def test_cli_and_coverage(self):
        def rounding(n,q):
            if n==1:
                q['scores'][0] += 1e-13
            if n==2:
                q['probabilities'][0] += 1e-14
                q['probabilities'][1] -= 1e-14
        args = self.args(rounding)
        before = {p.name:sha(p.read_bytes()) for p in self.root.iterdir()}
        out = BytesIO()
        with synthetic(), redirect_stdout(SimpleNamespace(buffer=out)), \
                patch.object(head,'update',side_effect=AssertionError('optimizer')), \
                patch.object(branch,'apply_gradient',side_effect=AssertionError('optimizer')):
            self.assertEqual(r.main(list(map(str,args[:6]))+['--publications',str(self.root)]),0)
        result = decode(out.getvalue())
        self.assertEqual(before,{p.name:sha(p.read_bytes()) for p in self.root.iterdir()})
        self.assertEqual((result['status'],result['requests'],result['candidates']),('MATCH',12,24))
        self.assertEqual(result['python']['comparisons'],96)
        self.assertEqual((result['updates'],result['trainingDraws'],result['authorized']),(0,0,False))
        self.assertFalse(result['native']['greedyRecorded'])
        for k in ('maxScoreError','maxProbabilityError'):
            self.assertTrue(0<result['native'][k]<=2e-12)
        for lane,row in result['lanes'].items():
            cp = snapshot(r.EXPECTED[lane][1])
            self.assertEqual(row['stateAfter'],key(cp))
            self.assertEqual(row['velocity'],key(cp['velocity']))
            self.assertEqual(row['cursorBefore'],row['cursorAfter'])
            for w in ('8','16'):
                self.assertEqual(row['extensionPins'][w],row['extensionPins'][w+'Reloaded'])
            for rd in row['rounds']:
                self.assertEqual([x['k'] for x in rd['tickets']],[0,1,5])
                self.assertEqual([x['counter'] for x in rd['tickets']],[0,1,2])
                self.assertEqual([rd[k] for k in ('noRankReturns','resumed')],[1,1])
                # In these four fixed tapes the multi-way draws all land on
                # the first tied maximum. A non-greedy draw is tested below.
                self.assertEqual([x['greedy'] for x in rd['tickets']],[-1,0,1])
                self.assertEqual([x['sampled'] for x in rd['tickets']],[-1,0,1])

    def test_external_pins_and_unmodified_gate(self):
        args = self.args()
        with self.assertRaises(ValueError):
            r.run(*args)  # production never accepts these toy anchors
        with synthetic():
            for i in (1,2,3,5):
                wrong = args.copy()
                wrong[i] = key('wrong')
                with self.subTest(index=i),self.assertRaises(ValueError):
                    r.run(*wrong)
            args[4].write_bytes(encode(dict(schema='validation-context/1')))
            args[5] = sha(args[4].read_bytes())
            with self.assertRaisesRegex(ValueError,'validation bytes'):
                r.run(*args)

    def test_checkpoint_scope(self):
        with synthetic():
            for edit in ('swap','model','chain','velocity'):
                pub = deepcopy(self.pub)
                if edit=='swap':
                    pub['a'],pub['b'] = pub['b'],pub['a']
                elif edit=='model':
                    pub['a']['model'] = key('substitution')
                elif edit=='chain':
                    doc = self.root/pub['b']['file']
                    f = decode(doc.read_bytes())
                    f['previous']['state'] = key('crossed')
                    pub['b']['pin'] = key(f)
                    doc.write_bytes(encode(f))
                else:
                    packfile, = self.root.glob('resident-wave-0346*.zip')
                    with zipfile.ZipFile(packfile) as z:
                        content = {k:z.read(k) for k in z.namelist()}
                    member, = [n for n in content if n.endswith('child.json')]
                    cp = decode(content[member])
                    cp['velocity'][0] += .01
                    content[member] = encode(cp)
                    with zipfile.ZipFile(packfile,'w') as z:
                        for k,v in content.items():
                            z.writestr(k,v)
                with self.subTest(edit=edit),self.assertRaises(ValueError):
                    args = self.args(pub=pub)
                    r.run(*args)
                self.pub = publications(self.root)

    def test_missing_native_vectors(self):
        for name in ('scores','probabilities'):
            def omit(n,sample):
                if n==2:
                    del sample[name]
            args = self.args(omit)
            with synthetic(),self.assertRaisesRegex(ValueError,'missing native'):
                r.run(*args)

    def test_greedy_is_exact_even_inside_score_tolerance(self):
        def break_tie(n,sample):
            if n==2:
                sample['scores'][2] += 1e-13
        args = self.args(break_tie)
        with synthetic(),self.assertRaisesRegex(ValueError,'greedy from native scores'):
            r.run(*args)

    def test_original_draw_and_observer(self):
        def wrong(n,sample):
            sample['draw'] = head.unit('sample',n)
        def damage(host,raw,side):
            side[2]['reach'][0] += .01
        with synthetic():
            for args in [pack(self.pub,wrong),pack(self.pub,damage=damage)]:
                with self.assertRaises(ValueError):
                    audit.review(*args)

    def test_mask_and_one_bit(self):
        cp = snapshot(217)
        versions = r.extensions(cp,key(cp))
        rows = [[.2,.3,.1,.5,.3,.2]]*3
        mask = [False,True,True]
        reach = [.2,.4,.6]
        self.assertEqual(r.compare(cp,versions,rows,mask,reach,.9)[:2],(1,2))
        self.assertRaises(ValueError,r.compare,cp,versions,rows,mask,None,.9)
        original = branch.evaluate
        def move(b,*args):
            s,p,g,h = original(b,*args)
            if b is versions['16Reloaded'] and h is None:
                s[1] = math.nextafter(s[1],math.inf)
            return s,p,g,h
        with patch.object(branch,'evaluate',move),self.assertRaisesRegex(ValueError,'Python drift'):
            r.compare(cp,versions,rows,mask,reach,.9)
        self.assertNotEqual(r.bits([0.],[1.],0,.5),r.bits([-0.],[1.],0,.5))


if __name__=='__main__':
    unittest.main()
