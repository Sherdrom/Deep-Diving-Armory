"""Anchored edits to the verified 125 distribution, materialized outside the repository."""
def once(text, old, new):
    if text.count(old)!=1:
        raise ValueError('source anchor '+repr(old[:80]))
    return text.replace(old,new)


def replace_section(text, begin, end, new):
    a=text.index(begin)
    b=text.index(end,a)
    return once(text,text[a:b],new)


def meter(text):
    text=text.replace('spec125','spec127')
    text=once(text,'import threading','import threading,json\nfrom macos_pressure import PressureGuard,blocks_pressure')
    text=once(text,'def violations(raw,errors,site,rss,total):','def violations(raw,errors,site,rss,total,decision):')
    text=once(text,"if k in errors or raw[k] is None or (raw[k]!=LIMITS[k] if k=='pressure' else raw[k]<LIMITS[k]):bad.append(k)",
"""if k=='pressure':
            if blocks_pressure(decision):bad.append(k)
        elif k in errors or type(raw[k]) is not int or raw[k]<LIMITS[k]:bad.append(k)""")
    text=once(text,'scope,jobs,fault):','scope,jobs,fault,front=None):')
    text=once(text,'self.lock=threading.RLock()',"""self.lock=front.lock if front else threading.RLock()
        self.monitor=front.monitor if front else PressureGuard()""")
    text=replace_section(text,'            simulated=None','            amount=total=None',
"""            at=now()
            decision=self.monitor.observe(raw['pressure'],at,site)
            simulated=None
""")
    text=once(text,'bad=violations(raw,errors,site,amount,total)',"""bad=violations(raw,errors,site,amount,total,decision)
            if inject:
                need(self.scope in ('pre','early') and site=='host.before_sample','fixture only')
                # Inject a separate failure, never a counterfeit kernel reading.
                if not bad:
                    simulated='fixture-cancel'
                    bad.append(simulated)""")
    text=once(text,'begin=started,at=now(),raw=raw','begin=started,at=at,decision=decision,raw=raw')
    text=once(text,'def audit(f,scope,jobs):','def audit(f,scope,jobs,prefix=None,monitor=None):')
    text=once(text,"    for seq,line in enumerate(rows(f/'resources.jsonl'),1):",
"""    if monitor is None:monitor=PressureGuard()
    if (f/'before').is_dir():
        first=audit(f/'before',scope,jobs,monitor=monitor)
        need(len(first)==1 and first[0]['site']=='preseal' and not first[0]['hit'],'preseal stream')
        end=first[0]['at']
    if prefix is None:
        lines=rows(f/'resources.jsonl')
    else:
        with (f/'resources.jsonl').open('rb') as stream:
            buf=stream.read(prefix['size'])
        need(len(buf)==prefix['size'] and buf.endswith(b'\\n') and sha(buf)==prefix['digest'],'signed prefix')
        lines=[json.loads(b,object_pairs_hook=strict) for b in buf.splitlines()]
    for seq,line in enumerate(lines,1):""")
    text=once(text,"        need(basis==x['basis'] and total==x['combined'] and\n             violations(x['raw'],x['errors'],site,x['one'],total)==x['hit'],'resource evidence')",
"""        decision=monitor.observe(x['raw']['pressure'],x['at'],site)
        need(x['decision']==decision,'pressure decision')
        expected=violations(x['raw'],x['errors'],site,x['one'],total,decision)
        if x['injected'] is not None:
            need(not expected and scope in ('pre','early') and site=='host.before_sample'
                 and x['injected']=='fixture-cancel','fixture only')
            expected.append('fixture-cancel')
        need(basis==x['basis'] and total==x['combined'] and expected==x['hit'],'resource evidence')""")
    text=once(text,"    ledger=read(f/'ledger.json')",
"""    if prefix is not None:
        need(len(out)==prefix['count'] and digest==prefix['last'] and out[-1]['site']=='sign.primary'
             and not any(x['hit'] or x['errors'] or x['injected'] for x in out),'unit prefix')
        return out
    ledger=read(f/'ledger.json')""")
    text=once(text,"and x['raw']=={k:s[k] for k in FIELDS}","and x['decision']==s['decision'] and x['raw']=={k:s[k] for k in FIELDS}")
    return text


def reader(text):
    text=text.replace('spec125','spec127').replace('staggered-check/125','staggered-check/127')
    text=once(text,"s['pressure']==1","not meter.blocks_pressure(s['decision'])")
    text=once(text,"'plan124.json','receipt124.json','freeze124.json'","'plan125.json','receipt125.json','freeze125.json','freeze124.json','line541.json'")
    text=once(text,"c['cases']<=48 and c['children']<=12","c['cases']<=60 and c['children']<=14 and c['offline']==pin(p/'offline.json')")
    text=once(text,'    for sample in w[\'samples\']:',"""    prefix=read(d/'prefix.json')
    trace=meter.audit(f,f.name,check(p,test)[0]['jobs'],prefix=prefix)
    need(trace[-1]['ordinal']==i and trace[-1]['pid']==w['pid'],'prefix owner')
    meter.confirm(trace,w,i)
    rec['resourcePrefix']=key(prefix)
    for sample in w['samples']:""")
    text=once(text,"row['hit']==['pressure'] and row['injected']==dict(field='pressure',actual=1)",
              "row['hit']==['fixture-cancel'] and row['injected']=='fixture-cancel'")
    text=once(text,"'host.before_sample pressure'","'host.before_sample fixture-cancel'")
    text=once(text,'return dict(count=len(trace),seconds=',"""return dict(count=len(trace),decisions={d:sum(r['decision']==d for r in trace)
                for d in sorted(set(r['decision'] for r in trace))},seconds=""")
    return text


def controller(text):
    text=text.replace('spec125','spec127').replace('check125','check127').replace('dda-p125-spent-','dda-p127-spent-')
    text=once(text,'from build125 import prior','from __main__ import prior,ROOT')
    text=once(text,"HERE.parent/'probe108'","ROOT.parent/'probe108'")
    text=once(text,'def __init__(self,t,f,z,cut,mode):','def __init__(self,t,f,z,cut,mode,front=None):')
    text=once(text,'self.lock=threading.RLock()','self.lock=front.lock if front else threading.RLock()')
    text=once(text,"[0]['jobs'],self.fail)","[0]['jobs'],self.fail,front)")
    text=once(text,'def pair(t,f,z,cut,mode):\n    wave=Wave(t,f,z,cut,mode)',
              'def pair(t,f,z,cut,mode,front=None):\n    wave=Wave(t,f,z,cut,mode,front)')
    text=once(text,'        pair(t,f,z,cut,mode)\n','        pair(t,f,z,cut,mode,front)\n')
    text=once(text,"s.update(r['raw'],guard=","s.update(r['raw'],decision=r['decision'],guard=")
    text=once(text,"        self.check('sign.primary')",
"""        with self.wave.lock:
            self.check('sign.primary')
            journal=self.wave.f/'resources.jsonl'
            lock(d/'prefix.json',dict(size=journal.stat().st_size,digest=pin(journal),
                 count=self.wave.meter.seq,last=self.wave.meter.prev))""")
    text=once(text,'equal={k:LIMITS[k] for k in meter.FIELDS}',"equal=dict(physical=LIMITS['physical'],disk=LIMITS['disk'],pressure=1)")
    text=once(text,"('pressure',{'pressure':2},1,1,['pressure'])","('warning',{'pressure':2},1,1,[])")
    text=once(text,"'physical':0,'pressure':4","'physical':0,'pressure':3")
    text=once(text,"        got=meter.violations(dict(equal,**changes),{},'host.account',one,total)",
"""        raw=dict(equal,**changes)
        d=meter.PressureGuard().observe(raw['pressure'],0,'host.account')
        got=meter.violations(raw,{},'host.account',one,total,d)""")
    text=once(text,"meter.violations(raw,errors,'private.start',None,None)",
              "meter.violations(raw,errors,'private.start',None,None,meter.PressureGuard().observe(raw['pressure'],0,'private.start'))")
    text=once(text,'total=len(checks)+count+5',"total=len(checks)+count+5+read(p/'offline.json')['cases']")
    text=once(text,'count<=12 and total<=48','count<=14 and total<=60')
    text=once(text,'dict(passed=True,children=count','dict(passed=True,offline=pin(p/\'offline.json\'),children=count')
    return text
