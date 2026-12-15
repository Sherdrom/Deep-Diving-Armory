"""Exercise the offline reader on real rows. Historical runs never acquire evaluation status."""
import sys
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import streams
from trusted import ARCHIVES, life, one, sc, sha, spec, unpack

N = ('probe122-partial-20261214-X4obQemM.zip',
     'b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43')
L = ('resident-wave-0204-9f08b52693a45b46.zip',
     'bb899d3e71bb2e89b79ee77b614dccefa3173c31f67707ecf014203633e5e434')


def rows(z, name):
    return [unpack(x) for x in z.read(name+'.jsonl').splitlines()]


def episode(events, runtime, job):
    key = job['episode']
    begin, end = [next(i for i,e in enumerate(events) if e['game']==key and e['kind']==k)
                  for k in ('binding','round_end')]
    subset = events[begin:end+1]
    stage = one(subset,'stage')
    spec.roster(subset,stage['ids'],stage['profile'])
    return subset, [x for x in runtime if x['episode']==key]


class ArchiveRows(unittest.TestCase):
    def opened(self, pin):
        path = ARCHIVES/pin[0]
        self.assertEqual(sha(path.read_bytes()),pin[1])
        return ZipFile(path)

    def test_native_deadline_and_dirty_second_stage(self):
        with self.opened(N) as z:
            base = 'evidence/native/'
            tape, raw = [rows(z,base+'batch/'+k) for k in ('events','runtime')]
            w = z.read('evidence/source/route-v6.json')
            resources = {'DDA.HunterPatrolWeights':sha(w)}
            jobs = unpack(z.read(base+'jobs.json'))
            plan = unpack(z.read(base+'plan.json'))
            for i, count in enumerate((11,5)):
                j = plan['jobs'][i]
                ev, rt = episode(tape,raw,j)
                r = unpack(z.read(base+f'batch/round{i+1}.json'))
                self.assertEqual(r['arm'],'N')
                # R122 predates follow arms. No new claims are made for the old receipt.
                self.assertNotIn('follow',r)
                p = life.inspect([dict(e,kind='neural') if e['kind']=='proposal' else e for e in ev],
                                 j['episode'],r['pid'],r['opening']['ids'],sc.RULE)
                tickets = streams.tickets(ev,rt,j,None,p,unpack(w),r)
                self.assertEqual(len(tickets),count)
                self.assertEqual([d['frame'] for d in r['stats']['deadlines']],[362,362])
                args = (ev,rt,j,jobs[i],None,unpack(w),resources,dict(r,follow=None),r['pid'])
                if i==0:
                    self.assertEqual(streams.project(*args)['tickets'],tickets)
                else:
                    self.assertEqual([d['key']['tick'] for d in p['deaths']],[1175])
                    self.assertEqual(one(ev,'stage')['inactive'],5)
                    with self.assertRaisesRegex(ValueError,'dirty stage'):
                        streams.project(*args)

    def test_live_ranking_and_training_domain_rejection(self):
        with self.opened(L) as z:
            seen = []
            for slot in 'ab':
                base = 'evidence/run/output/'+slot+'/'
                tape, raw = [rows(z,base+'capture/'+k) for k in ('events','runtime')]
                weights = unpack(z.read(base+'source/route-v6.json'))
                jobs = unpack(z.read(base+'jobs.json'))
                for i, j in enumerate(unpack(z.read(base+'plan.json'))['jobs']):
                    ev, rt = episode(tape,raw,j)
                    streams.stage(ev,jobs[i],'L',{})
                    graph = one(ev,'graph')
                    packet = unpack(z.read(base+f'packet{i}.json'))
                    self.assertNotIn('domain',packet)
                    proposal = [e['data'] for e in ev if e['kind']=='proposal']
                    count = 0
                    for n,x in enumerate(rt):
                        if x['channel']!='ranks':
                            continue
                        self.assertEqual(rt[n-1]['channel'],'route_inputs')
                        d = x['data']
                        candidates = unpack(rt[n-1]['data']['wire'])['packet']['rows']
                        best = streams.native_rank(graph,d['id'],d['room'],candidates,d['scores'],weights)
                        self.assertEqual(d['original'],d['legal'][best] if best>=0 else 0)
                        # Keeping the training draw under the evaluation label must be rejected.
                        a = dict(packet,domain='native-eval/1/'+j['episode'])
                        values = [c['values'] for c in candidates]
                        prop = proposal[count]
                        with self.assertRaisesRegex(ValueError,'wrong evaluation draw'):
                            spec.score(a,count,values,prop['mask'],prop['sample'])
                        count+=1
                    self.assertEqual(count,len(proposal))
                    seen.append(count)
            self.assertEqual(seen,[19,41,39,19])


if __name__=='__main__':
    unittest.main()
