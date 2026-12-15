"""Fail on anchor drift. All edits target the new disposable staging directory."""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/'hotcheck'), str(ROOT/'scheduler')]
import prepare as h
import gate

base, once, need, alter = h.base, h.once, h.need, h.alter


def span(s, start, stop, a, b, count=1):
    lo = s.index(start)
    hi = s.index(stop, lo) if stop else len(s)
    body = s[lo:hi]
    need(body.count(a) == count, 'regional anchor '+a)
    return s[:lo] + body.replace(a, b) + s[hi:]


def plans(d, t, domain):
    make = h.derive(base.worker_plans, [
        ("'native-residency-development'", repr(gate.SCOPE)),
        ('-{label}-{i}-N', '-{label}-{i}-L'),
        ('ordinal=i,scope=tag,episode=game', "ordinal=i,scope=tag,episode=game,arm='L',source='hot/1',"
         "model='hot/1',stream=dict(slot=wave.index(label),domain="+repr(domain)+")"),
        ("schema='resident-n/1'", "schema='long-wave-worker/1',model='hot/1'"),
        ('training=False,model=None', "training=False,model='hot/1'")])
    return make(d, t, gate.GROUPS, 4)


def native(d, t, trust, domain):
    src = h.native(d, t, trust)
    h.pair_gate(src)
    alter(src/'Cycle.cs', [
        ('jobs.Length>=1 && jobs.Length<=Trust.Cap', 'jobs.Length==4 && jobs.Length==Trust.Cap'),
        ('if(index==0) PairGate.Join(game);', 'PairGate.Join(game,index);')])
    alter(src/'HotPolicy.cs', [
        ('start>=0', 'index>=0 && index<4 && start>=(1L<<52) && start<(1L<<53) && '
         'p.GetProperty("domain").GetString()=="'+domain+'"'),
        ('Draw("sample",counter)', 'Draw("'+domain+'",counter)')])
    f = src/'PairGate.cs'
    a = once(f.read_text(), 'Join(string episode)', 'Join(string episode,int index)')
    a = once(a, 'Only the first boundary of a two-pair training wave.', 'All four isolated pairs.')
    for suffix, count in [('open', 3), ('tmp', 2), ('ready', 1)]:
        a = span(a, 'internal static void Join', None, '"pair.'+suffix+'"', '$"pair{index}.'+suffix+'"', count)
    f.write_text(a)
    return src


def broker(s):
    # Early and late arrivals remain separated by both the signed game key and ordinal.
    a = (s/'broker.py').read_text()
    for old, new in [
        ("if request['schema'] == 'resident-training/1':",
         "need(request['schema']=='long-wave/1' and self.pairs==[['a','b']]*4, 'one wave')\n"
         "        if request['schema'] == 'long-wave/1':"),
        ("self.plan['scope'] = 'resident-training'", "self.plan['scope'] = "+repr(gate.SCOPE)),
        ("self.cleared = {}", "self.cleared = [{} for _ in self.pairs]"),
        ('[n%2]', '[n]'), ('n%2 == i', 'n == i'), ('*2+i', '*4+i'), ("w['n'] % 2", "w['n']"),
        ('if i == 0 and self.request[\'cap\'] == 2:', 'if 0 <= i < 4:'),
        ('self.deliver(host, 1)', 'if i < 3:\n                self.deliver(host, i+1)'),
        ('def clear_ready(self, host, cwd):', 'def clear_ready(self, host, cwd, i):'),
        ("if getattr(host, 'paired', False):", """paired = getattr(host, 'paired', -1)
        need(0 <= i < 4 and paired in (i-1,i), 'cleanup order')
        if paired == i:"""),
        ("cwd/'pair.ready', cwd/'pair.open'", "cwd/f'pair{i}.ready', cwd/f'pair{i}.open'"),
        ("cwd/'gate0.ready', cwd/'gate0.ack'", "cwd/f'gate{i}.ready', cwd/f'gate{i}.ack'"),
        ("host.p/'clear-join.json'", "host.p/f'clear-join{i}.json'"),
        ("host.paired = True", "host.paired = i"),
        ("self.request['cap']==2 and self.current==0", "self.request['cap']==4 and self.current==i"),
        ("end['data']['index']==0", "end['data']['index']==i"),
        ("'hot.py', 'head.py'", "'hot.py', 'head.py', 'lease.py'"),
        ('For official runs the private first packet', 'The first private packet'),
        ('write to gate0.ack', 'write to any gate ACK')]:
        a = once(a, old, new)
    for token in ('host.jobs', 'self.pairs'):
        a = span(a, '    def clear_ready', '    def barrier', token+'[0]', token+'[i]')
    a = span(a, '    def clear_ready', '    def barrier', 'self.cleared', 'self.cleared[i]', 7)
    (s/'broker.py').write_text(a)


def reader(s, domain):
    h.readers(s, True, 4)
    shutil.copyfile(HERE/'gate.py', s/'lease.py')
    shutil.copyfile(HERE/'measure.py', s/'measure.py')
    broker(s)
    alter(s/'control.py', [('        if not request.exists():return',
        '        if i<4 and not self.broker.clear_ready(self,cwd,i):return\n        if not request.exists():return')])
    alter(s/'waves.py', [('Session.broker.wait(2*len(data))', 'Session.broker.wait(0)')])
    budget = ("v['privateUpdates']==0 and v['officialUpdates']==v['cap']",
              "v['privateUpdates']==4 and v['officialUpdates']==0")
    alter(s/'wavecheck.py', [budget, ("v['cap'] in (1,2)", "v['cap']==4"),
        ("z['heaps'][1]-z['heaps'][0] for z in workers if len(z['heaps'])==2",
         "b-a for z in workers for a,b in zip(z['heaps'],z['heaps'][1:])")])
    alter(s/'run.py', [budget, ("'resident-training/1'", repr(gate.SCHEMA)),
        ("'failed.json','summary.json'", "'failed.json','summary.json','claim.json','hot','window.json',"
         "'complete.json','wave-a-b','unit-a','unit-b'"),
        ("            c.need(not (self.t/'revoked').exists(),'revoked')",
         "            self.broker.authorize()\n            c.need(not (self.t/'revoked').exists(),'revoked')")])
    runner = s/'run.py'
    runner.write_text(runner.read_text().split('def main(digest):')[0]+'''def main(pin,approval):
    begin=time.clock_gettime(time.CLOCK_MONOTONIC)
    os.umask(0o077)
    v=validate(T,pin)
    sys.path.insert(0,str(HERE))
    import lease,control,audit
    lease.launch(T,v,pin,approval,guarded(control),begin)


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='inspect':
        v=validate(T,sys.argv[2])
        sys.path.insert(0,str(HERE))
        import lease, control, audit
        lease.preflight(T,v,sys.argv[2])
    else:
        main(*sys.argv[1:])
''')
    alter(s/'protocol.py', [
        ("'resident-l-check/1'", "'long-wave-worker/1'"), ("'resident-training'", repr(gate.SCOPE)),
        ('(deny network*)', '(deny network*)\n(deny file-read* (subpath "'+str(gate.REGISTRY)+'"))'),
        ('    keys=boundary.jobs(o)', """    keys=boundary.jobs(o)
    need(p.name in ('a','b') and len(jobs)==4 and all(
        j['stream']==dict(slot=('a','b').index(p.name),domain="""+repr(domain)+""") and
        j['scope']==o['scope'] and b['seed']==27255 and b['lifeRule']=='n8-single-life/1'
        for j,b in zip(o['jobs'],jobs)), 'long wave stream')""")])
    alter(s/'boundary.py', [('cap=2','cap=4'), ("o['cap']<=LIMITS['cap']", "o['cap']==LIMITS['cap']"),
        ("[:len(out[0]['cohorts'])]==out[0]['cohorts']", "[:len(out[i-1]['cohorts'])]==out[i-1]['cohorts']")])
    alter(s/'rules.py', [("'cap': 2", "'cap': 4")])
    alter(s/'evidence.py', [("len(read(p/'jobs.json'))<=2", "len(read(p/'jobs.json'))==4")])
    alter(s/'hot.py', [
        ("return dict(game=game, slot=slot", "return dict(domain="+repr(domain)+", game=game, slot=slot"),
        ("need(raw(a) == b", "need(a['domain']==job['stream']['domain']=="+repr(domain)+" and raw(a) == b"),
        ("head.unit('sample', counter)", "head.unit("+repr(domain)+", counter)")])
    alter(s/'learner.py', [("f'sample/110/", "f'"+domain+"/110/"), ("b'sample/110/", "b'"+domain+"/110/")])
    replay_reader(s)
    for f in s.glob('*.py'):
        compile(f.read_text(), str(f), 'exec')


def replay_reader(s):
    pool = (ROOT/'scheduler/pool.py').read_text()
    pool = 'from controller import require\n\n'+pool[pool.index('class Wave:'):pool.index('def training_wave(')]
    (s/'pool.py').write_text(once(pool, '1 <= len(assignments) <= 2 and cap in (1, 2)',
                                'len(assignments) == 2 and cap == 4'))
    a = (ROOT/'hotcheck/review.py').read_text()
    a = a[:a.index('ROOT =')] + """sys.path.insert(0,str(Path(__file__).resolve().parent))
import lease, measure
""" + a[a.index('from controller import'):]
    a = a[:a.index('ORIGINAL =')] + a[a.index('def expected('):]
    a = a[:a.index('def _scope')] + a[a.index('def check_cold_join'):]
    a = a[:a.index("    if request['schema']")] + """    check_cold_join(t)
    for i in range(4):
        check_clear_join(t,i)
""" + a[a.index('    return result, journal.rows'):]
    a = a[:a.index('    official = _scope')] + """    lease.validate(t, v, pin)
    cap = batches = 4
    scope = lease.SCOPE
""" + a[a.index('    for f, sha in v'): ]
    a = a[:a.index('    for f in [ROOT/')] + a[a.index('    engine, rows ='):]
    a = a[:a.index('            first_ends.append')] + """            for i in range(1,cap):
                first_ends[i-1].append(ends[i-1]['mono'])
                second_starts[i-1].append(binds[i]['mono'])
                switches.append(dict(worker=name, pid=result['pid'], index=i,
                                     gap=binds[i]['mono']-ends[i-1]['mono']))
""" + a[a.index('            for i,d in enumerate(result'): ]
    a = a[:a.index('    if official:')] + """    receipt['measurements'] = measure.verify(t,v,pin,approval,rows,state,folder)
    receipt.update(approvedForTraining=False, privateUpdates=4, approval=approval, study=v['study'])
    return receipt


if __name__ == '__main__':
    sys.stdout.buffer.write(encode(review(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3])))
"""
    for old,new in [
        ('def review(t, pin):','def review(t, pin, approval):'),
        ('def check_clear_join(t):', 'def check_clear_join(t,i):'),
        ("read(p/'jobs.json')[0]", "read(p/'jobs.json')[i]"),
        ("p/'clear-join.json'", "p/f'clear-join{i}.json'"),
        ("if e['kind']=='retention':", "if e['kind']=='retention' and e['data']['index']==i:"),
        ("offer['data']['index']==0", "offer['data']['index']==i"),
        (" and (official or signed['overlap'] > 0)", ""),
        ('first_ends, second_starts = [], []', 'first_ends, second_starts = [[[] for _ in range(cap-1)] for _ in range(2)]'),
        ("(cap==1 or ends[0]['mono'] < acks[0]['mono'] <= binds[1]['mono'])",
         "all(ends[i]['mono'] < acks[i]['mono'] <= binds[i+1]['mono'] for i in range(cap-1))"),
        ('cap==1 or max(first_ends) < min(second_starts)', 'all(max(a)<min(b) for a,b in zip(first_ends,second_starts))'),
        ('n = 2*w+i', 'n = cap*w+i'),
        ("len(all_games)==2*batches and\n          (official or all(k['differentScores'] > 0 for k in checks))",
         'len(all_games)==2*batches and cp["step"]==223'),
        ("'PASS_RESIDENT_TRAINING' if official else 'PASS_VALIDATION_ONLY'", "'PASS_PRIVATE_LONG_WAVE'")]:
        a = once(a,old,new)
    (s/'review_long.py').write_text(a)
