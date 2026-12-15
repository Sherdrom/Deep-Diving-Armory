"""Projection of one fixed, four-episode optimizer transaction. No public scheduler writes."""
from projection import amend, edits, need


def optimizer(s):
    # Both gradient implementations are inherited from the checked native learner.
    # Change the batch dimension only. The factor of 1/2 in the velocity is momentum.
    amend(s/'learner.py',
          ('pair of L episodes', 'batch of four L episodes'),
          ("len(episodes) == 2, 'two episodes'", "len(episodes) == 4, 'four episodes'"),
          ("e['slot'] in (0, 1)", "e['slot'] in range(4)"),
          ("slots[0]['game'] != slots[1]['game']", "len({e['game'] for e in episodes}) == 4"),
          ('range(2)', 'range(4)', 2),
          ('start + 2*max(counts)', 'start + 4*max(counts)'),
          ('start + 2*k + i', 'start + 4*k + i'),
          ("v*e['reward']/2", "v*e['reward']/4"),
          ('check = [2*math.fsum', 'check = [4*math.fsum'),
          ('math.fsum(values)/2', 'math.fsum(values)/4'),
          ('''    used = [n for n in range(start, end) if (n-start)//2 < counts[(n-start)%2]]
    shorter = counts.index(min(counts))
    skipped = list(range(start + 2*min(counts) + shorter, end, 2))''',
           '''    used, skipped = [], []
    for n in range(start, end):
        local_index, slot = divmod(n-start, 4)
        (used if local_index < counts[slot] else skipped).append(n)'''),
          ('denominator=2', 'denominator=4'))
    amend(s/'hot.py',
          ("a['slot']+2*i", "a['slot']+4*i"),
          ("len(packets) == 2 and len(set(order)) == 2", "len(packets) == 4 and len(set(order)) == 4"))
    amend(s/'pool.py', ('len(assignments) == 2', 'len(assignments) == 4'))
    amend(s/'controller.py', ('accepted=2*batches', 'accepted=4*batches'))
    amend(s/'broker.py',
          ('both slots', 'all four slots'), ('both children', 'all four children'),
          ('the other slot and', 'the other slots and'),
          ("'endurance/1'", "'sync-four/1'", 2),
          ("'isolated-endurance'", "'isolated-sync-four'"),
          ("[['a','b']]*5", "[['a','b','c','d']]*5"),
          ("==2, 'boot PID reuse'", "==4, 'boot PID reuse'"),
          ("==2, 'peer PID reuse'", "==4, 'peer PID reuse'"))


def replay(s):
    # Keep the earlier, independent 110 implementation for a full post-run proof.
    amend(s/'review_long.py',
          ('v*.5+(a+b)/2 for v, a, b', 'v*.5+math.fsum(gs)/4 for v, *gs'),
          ("cp['cursor']+2*max", "cp['cursor']+4*max"),
          ('[records[0], records[0]]', '[*records[:3], records[0]]'),
          ('retained=1), records[1]]', 'retained=1), *records[1:]]'),
          ('the two ready', 'all four ready'), ('both pre-offer', 'all four pre-offer'),
          ("for name in ('a', 'b'):", "for name in lease.GROUPS[0]:"),
          ("for name in ('a','b'):", "for name in lease.GROUPS[0]:"),
          ("workers['a']['pid']!=workers['b']['pid']", "len({x['pid'] for x in workers.values()})==4", 2),
          ("start, last = sorted(d['ready'] for d in workers.values())",
           "start, *_, last = sorted(d['ready'] for d in workers.values())"),
          ("phases={'a':[],'b':[]}", "phases={k:[] for k in lease.GROUPS[0]}"),
          ("== 2*batches", "== 4*batches"),
          ("== 2*len(v['groups'])", "== 4*len(v['groups'])"),
          ("perHour=7200*cap/", "perHour=14400*cap/"),
          ("engine['workers'][2*w+", "engine['workers'][4*w+"),
          ('len(wave.collect())==2*cap', 'len(wave.collect())==4*cap'),
          ('len(switches)==2*(cap-1)', 'len(switches)==4*(cap-1)'),
          ('len(all_games)==2*batches', 'len(all_games)==4*batches'),
          ('PASS_PRIVATE_ENDURANCE', 'PASS_PRIVATE_SYNC4'))
    amend(s/'measure.py',
          ('endurance-approval/1', 'sync-four-approval/1'),
          ('engineStarts=2, cap=5, games=10', 'engineStarts=4, cap=5, games=20'),
          ("for name in ('a','b'):", "for name in lease.GROUPS[0]:"),
          ("a,b = [x['games'][i]", "spans = [x['games'][i]"),
          ("min(a['life_endpoint'],b['life_endpoint'])-max(a['stage'],b['stage'])",
           "min(a['life_endpoint'] for a in spans)-max(a['stage'] for a in spans)"),
          ('wave-a-b/signed.json','wave-a-b-c-d/signed.json'),
          ('combinedSampleLimit=9744', 'combinedSampleLimit=19488'),
          ('=36000/', '=72000/', 2))


def workers(s):
    amend(s/'boundary.py',
          ("j['stream']['slot'] in (0,1)", "j['stream']['slot'] in range(4)"),
          ('totalRSS=2560*2**20', 'totalRSS=4096*2**20'))
    amend(s/'protocol.py',
          ("('a','b')", "('a','b','c','d')", 2),
          ("'isolated-endurance'", "'isolated-sync-four'"),
          ('endurance-worker/1','sync-four-worker/1'))
    amend(s/'run.py',
          ("'endurance/1'", "'sync-four/1'"),
          ("'wave-a-b','unit-a','unit-b'", "'wave-a-b-c-d','unit-a','unit-b','unit-c','unit-d'"),
          ("return [['a', 'b']],5", "return [['a', 'b', 'c', 'd']],5"),
          ('1<=len(wave)<=2', 'len(wave)==4'))
    need("LABELS=('a', 'b', 'c', 'd')" in (s/'rules.py').read_text(), 'slot projection')
    amend(s/'rules.py',
          ("'rss': 2684354560", "'rss': 4294967296, 'pairRSS': 2684354560"))
    amend(s/'meter.py',
          ('def violations(raw,errors,site,rss,total,decision):', 'def violations(raw,errors,site,rss,total,decision,basis):'),
          ("bad.append('rss')", """bad.append('rss')
        for a,b in ((0,1),(2,3)):
            pair = [row['bytes'] for k,row in basis.items() if int(k) in (a,b)]
            if len(pair)==2 and all(type(v) is int for v in pair) and sum(pair)>LIMITS['pairRSS']:
                bad.append('pairRSS')"""),
          ('site,amount,total,decision)', 'site,amount,total,decision,basis)'),
          ("site,x['one'],total,decision)", "site,x['one'],total,decision,basis)"))
    amend(s/'waves.py',
          ('at most two Probes', 'four Probes'),
          ('both slot owners', 'all four slot owners'),
          ('a=self.spawns.get(0)', 'a=self.spawns.get(i-1)'),
          ('def peer(self,h):', 'def peer(self,h,i):'),
          ('left=self.owners[0]', 'left=self.owners[i-1]'),
          ('born=self.spawns[0]', 'born=self.spawns[i-1]'),
          ("'peer.account',0,left.pid","'peer.account',i-1,left.pid"),
          ("self.folder/'peer.json'", "self.folder/f'peer{i}.json'"),
          ('if idx:wave.peer(self)', 'if idx:wave.peer(self,idx)'))

    f = s/'wavecheck.py'
    source = f.read_text()
    # Reconstruct the intersection from signed intervals rather than summing pair overlaps.
    start = source.index('def cross(')
    end = source.index('def review(', start)
    source = source[:start] + '''def cross(*streams):
    need(len(streams)==4 and all(len(x)==5 for x in streams), 'four-way advance')
    return sum(max(0.,min(end for _,end in cohort)-max(begin for begin,_ in cohort))
               for cohort in zip(*streams))


''' + source[end:]
    source = edits(source, ('<=9744,', '<=19488,'),
        ('''    delay=overlap=None
    if len(names)==2:
        left,right=created
        delay=right['at']-left['at']
        check=read(f/'peer.json')
        a,b=[read(t/'output'/name/'observed.json') for name in names]
        verify115.live(check['sample'],a,read(t/'output'/names[0]/'freeze.json')['exe'])
        s=check['sample']
        x,=peers
        dispatch,=[r for r in log if r['ordinal']==1 and r['site']=='dispatch']''',
         '''    delay=[]
    need(names==['a','b','c','d'] and len(created)==4,'four slots')
    watches=[read(t/'output'/name/'observed.json') for name in names]
    need(len({w['pid'] for w in watches})==len({w['nonce'] for w in watches})==4,'reused identity')
    for i,(left,right) in enumerate(zip(created,created[1:]),1):
        delay.append(right['at']-left['at'])
        check=read(f/f'peer{i}.json')
        a,b=watches[i-1:i+1]
        verify115.live(check['sample'],a,read(t/'output'/names[i-1]/'freeze.json')['exe'])
        s=check['sample']
        x=peers[i-1]
        need(x['ordinal']==i-1 and x['game']==left['job'],'adjacent peer')
        dispatch,=[r for r in log if r['ordinal']==i and r['site']=='dispatch']'''),
        ('        overlap=cross(*', '    overlap=cross(*'))
    f.write_text(source)
