"""Checked projection of the single four-lane collection. Neither a launcher nor a signer."""
import hashlib
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
OLD = '6e837e799404788f3d470df9e3739c45ca7482614bec008cdc16a321d6c20888'
HOST = '985ae78f8dd6422fc79dc735163c8d8ba0cf67d64bbdda1ee16b0e3a767a0dc3'
HOST_C = 'c4fee2aceb1103590707dec28562f28cf2d1a99520089b5e40082705a7e63a92'
BINDING = 'de45a691f6c6d723a7a39c8c941b6d2ff68b1835c4a8610aa5561ae952d6cb3f'
SOURCES = {
    'sync4/cohort.py':'18d6514fb8c60138f3c6a8c0ca20fb4285085ebf5cb43d65cb0713f643ca0d51',
    'prefix_delta/delta.py':'3955b651f1a64ed51917bfcba5c1d3e47f313cf1162a581e5672047b9b316518',
    'prefix_delta/project_delta.py':'326fc776839f748e5f4cec2c500480a769393459cbfe440f46b49a42672f4819'}
SCOPE = (("v['mode']=='pair'", "v['mode']=='quad'"), ("v['cap']==2", "v['cap']==25"),
         ("[['a','b']]", "[['a','b','c','d']]"))


def need(ok, why):
    if not ok:
        raise ValueError(why)


def edits(text, *changes):
    for a,b,*count in changes:
        need(text.count(a)==(count or [1])[0], 'unexpected projection '+repr(a)+' count '+str(text.count(a)))
        text=text.replace(a,b)
    return text


def amend(path,*changes):
    path.write_text(edits(path.read_text(),*changes))


def pinned(name):
    data=(Path.cwd()/name).read_bytes()
    need(hashlib.sha256(data).hexdigest()==SOURCES[name],name)
    return data.decode()


def host_source(raw):
    need(hashlib.sha256(raw).hexdigest()=='c3b0716fa784520cbcf7c012977b0af359d56715a16829065b7e936da83acd3e','watchdog basis')
    new=edits(raw.decode(),('hard>now()+590','hard>now()+5390')).encode()
    need(hashlib.sha256(new).hexdigest()==HOST_C,'watchdog source')
    return new


def watchdog(work,pin):
    import runpy
    out=work/'watchdog'
    out.mkdir(mode=0o700)
    with runpy.run_path('probe135/prepare135.py')['archive'](0) as z:
        (out/'host.c').write_bytes(z.read('evidence/source/host.c'))
        (out/'host115.c').write_bytes(host_source(z.read('evidence/source/host115.c')))
    need(pin(out/'host.c')=='3f599ae14f3375a08d61f00246f24208f54f4e478b2ca27bb31064c32b6f7b1a','host basis')
    subprocess.run(['/usr/bin/clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',
                    '-arch','x86_64','-I',out,out/'host115.c','-o',out/'Probe'],timeout=60,check=True)
    need(pin(out/'Probe')==HOST,'apphost bytes')


def assemble(files,once):
    for name in ('scale.py','streaming.py','pack.py'):
        files[name]=(HERE/name).read_text()
    for n in SOURCES:
        pinned(n)
    files['GateHost.cs']=edits(files['GateHost.cs'],
        ('Trust.Cap==2 && index is 0 or 1','Trust.Cap==25 && index is >=0 and <25'),
        ('''        bool a=game.EndsWith("-a-"+index+"-L",StringComparison.Ordinal);
        Need(a || game.EndsWith("-b-"+index+"-L",StringComparison.Ordinal),"unknown graph worker");''',
         '''        Need("abcd".Any(l=>game.EndsWith("-"+l+"-"+index+"-L",StringComparison.Ordinal)),"unknown graph worker");'''))
    files['intent_spec.py']=edits(files['intent_spec.py'],
        ("for k in 'ab'","for k in 'abcd'",2),('auditSeconds=180, windowSeconds=600,','auditSeconds=420, windowSeconds=6000,'),
        ('67186362ea3af54816ba08db51031a8d756724e1f4c9a1189e621f3f71d76e90', BINDING),
        ('    return {**engine, DDA:LIVE}',f"""    need(engine['Probe']=={OLD!r},'host origin')
    return {{**engine,DDA:LIVE,'Probe':{HOST!r}}}"""))
    files['verify_gate.py']=edits(files['verify_gate.py'],
        ('len(_verified)<4,','len(_verified)<100,'),
        ('    image=spec.load(root/',f"""    need(spec.load(root/'build.json')['host']==spec.load(root/'engine.json')['Probe']=={HOST!r}
         and manifest['readers']['host115.c']=={HOST_C!r},'watchdog identity')
    image=spec.load(root/"""))
    w=files['window.py']
    files['window.py']=edits(w,
        ('import host_patch\n','import host_patch, scale\n'),
        ('    pins.update(host_patch.collect(need))',"""    pins.update(host_patch.collect(need))
    for n in ('scale.py','streaming.py','pack.py'):
        need(pins['g3_host/'+n]==base.pin(HERE/n),'kit delta '+n)"""),
        ("[('live-image/image.json',gate.IMAGE)", "[('watchdog/Probe',scale.HOST),('watchdog/host115.c',scale.HOST_C),('live-image/image.json',gate.IMAGE)"),
        ("    module = t/'tree'/gate.DDA","""    binary=t/'tree/Probe'
    need(binary.resolve()==binary and binary.stat().st_nlink==1 and base.pin(binary)==scale.OLD,'watchdog template')
    staged=binary.with_suffix('.g3-watchdog')
    with staged.open('xb') as fp:fp.write((run/'watchdog/Probe').read_bytes())
    staged.chmod(0o700)
    staged.replace(binary)
    need(base.pin(binary)==scale.HOST,'deployed watchdog')
    module = t/'tree'/gate.DDA"""),
        ('    gate.check_image(template_build, original=True)',"""    gate.check_image(template_build, original=True)
    need(template_build['host']==scale.OLD,'old host')
    template_build['host']=scale.HOST"""),
        ('    files[gate.DDA]=gate.BASELINE',"""    need(files['Probe']==scale.HOST,'apphost')
    files['Probe']=scale.OLD
    files[gate.DDA]=gate.BASELINE"""),
        ('self.rename(collect.publication_reader())','scale.diagnostic(self.rename(collect.publication_reader()))'),
        ('    def contract(self):','    def contract(self):return scale.contract(self._contract())\n\n    def _contract(self):'),
        ("for k in 'ab'", "for k in 'abcd'",2),
        ('    def verifier(self):','    def verifier(self):return scale.verifier(self._verifier())\n\n    def _verifier(self):'),
        ('        host_patch.managed(src,out,self.run,pr.alter,need)','        host_patch.managed(src,out,self.run,pr.alter,need)\n        scale.managed(src)'),
        ('    def release(self, t, d, table, cap, begin):','        scale.readers(root)\n\n    def release(self, t, d, table, cap, begin):'),
        ('need(cap==2 and','need(cap==25 and'),
        ("func(t,d,'pair',[['a','b']],2,table,begin)","func(t,d,'quad',[list('abcd')],25,table,begin)"),
        ('check=True,timeout=600)','check=True,timeout=5400)'),
        (w[w.index('        make = transform(archive_eval.make'):w.index('        make(t,pin,approval,dest)')+len('        make(t,pin,approval,dest)')],
         '        import pack\n        pack.make(root,t,pin,approval,dest)'))


def contract(a):
    return edits(a,("LANES = ('a','b')","LANES = ('a','b','c','d')"),
                 ("a,b = [e['lanes']","a,b,c,d = [e['lanes']"),('need(a==b and key(','need(a==b==c==d and key('),
                 SCOPE[2],("('duo' if req['cap']==1 else 'pair')","'quad'"))


def managed(src):
    amend(src/'Reach.cs',('Trust.Cap == 2 && Trust.Job.Length == 2','Trust.Cap == 25 && Trust.Job.Length == 25'))
    amend(src/'Cycle.cs',('jobs.Length>=1 && jobs.Length<=Trust.Cap','jobs.Length==25 && jobs.Length==Trust.Cap'))
    amend(src/'Entry.cs',('Math.Min(555,Now+177)','Math.Min(5355,Now+177)'),
          ('deadline=dev?180:555;','deadline=dev?180:Math.Min(5355,before+555);'))
    amend(src/'Resident.cs',('sw.Elapsed.TotalSeconds<181,','sw.Elapsed.TotalSeconds<421,'),('string Digest(string name)=>Hash(File.ReadAllBytes(Path.Combine(folder,name+".jsonl")));',
          'string Digest(string name) { using var f=File.OpenRead(Path.Combine(folder,name+".jsonl"));return Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant(); }'))
    need(hashlib.sha256((src/'Resident.cs').read_bytes()).hexdigest()==BINDING,'prefix digest')


def diagnostic(a):
    return edits(a,*SCOPE,("for lane in ('a', 'b'):","for lane in 'abcd':"),
                 ('engineStarts=2,','engineStarts=4,'),('games=4,','games=100,'),
                 ("base['host']==build['host']",f"base['host']=={OLD!r} and build['host']=={HOST!r}"))


def verifier(a):
    return edits(a,*SCOPE,("0<=duration<180 and stage","0<=duration<420 and release['begin']<=release['acquired']<=release['reviewed']<=release['sent'] and release['reviewed']-release['acquired']<180 and stage"),('engineStarts=2, games=4' ,'engineStarts=4, games=100'),
          ("set(v['table'])=={'a','b'},'two workers'","set(v['table'])==set('abcd'),'four workers'"),
          ("len(e['seeds'])==2","len(e['seeds'])==25"),("result['jobs']==4","result['jobs']==100"),
          ("len(set(result['workers']))==2","len(set(result['workers']))==4"),
          ('len(decisions)==2','len(decisions)==25'),("inventory(p/'capture',2)","inventory(p/'capture',25)"),
          ('def inventory(root):',"""def digest_file(f):
    need(f.resolve()==f and f.stat().st_nlink==1,'linked evidence')
    value=hashlib.sha256()
    with f.open('rb') as stream:
        for buf in iter(lambda:stream.read(1<<20),b''):value.update(buf)
    return value.hexdigest()


def inventory(root):"""),('sha(f.read_bytes()) for f in sorted','digest_file(f) for f in sorted'))


def readers(s):
    """Only projected copies are changed. All upstream fragments have pinned byte origins."""
    (s/'diagnostic.py').write_text(diagnostic((s/'diagnostic.py').read_text()))
    host=s/'host115.c'
    host.write_bytes(host_source(host.read_bytes()))
    r=(s/'run.py').read_text()
    amend(s/'run.py',(r[r.index('    if mode=='):r.index('    raise ValueError')],"""    if mode=='quad':return [list('abcd')],25
"""),*SCOPE,('1<=len(wave)<=2','len(wave)==4'),
        ("'spent.json','revoked'", "'wave-a-b-c-d','unit-a','unit-b','unit-c','unit-d','spent.json','revoked'"),
        ("sha(t/'bin/observe.dylib')==v['helper']",f"sha(t/'bin/observe.dylib')==v['helper'] and sha(t/'tree/Probe')=={HOST!r}"))
    amend(s/'rules.py',("'cap': 2,", "'cap': 25,"),("'gate': 180,", "'gate': 420,"),
          ("'process': 600,", "'process': 5400,"),("'total': 600,", "'total': 6000,"),("'watch': 565","'watch': 5365"))
    amend(s/'boundary.py',('cap=2,load=177,gate=180,watch=565,process=600','cap=25,load=177,gate=420,watch=5365,process=5400'),
          ('totalRSS=2560*2**20','totalRSS=4096*2**20'),
          ("0<len(keys)==o['cap']<=LIMITS['cap']","len(keys)==o['cap']==LIMITS['cap']"),
          ("out[i]['cohorts'][:len(out[0]['cohorts'])]==out[0]['cohorts']",
           "out[i]['cohorts'][:len(out[i-1]['cohorts'])]==out[i-1]['cohorts']"))
    amend(s/'reconcile.py',('i in (0, 1)','i in range(25)'))
    amend(s/'control.py',('self.begin+600','self.begin+5400',2),('if self.test else 565','if self.test else 5365'),
          ('self.sent-start<180','self.sent-start<420'),('min(start+180,','min(start+420,'),
          ('begin=start,sent=self.sent,','begin=start,sent=self.sent,acquired=self.acquired,reviewed=self.reviewed,'))
    amend(s/'supervise.py',('hard<start+590','hard<start+5390'),
          ("        w['samples'].append(s)","        require(len(w['samples'])<43432,'sample cap')\n        w['samples'].append(s)"))
    amend(s/'verify115.py',("w['hard']<w['began']+600","len(w['samples'])<=43432 and w['cold']<w['hard']<min(w['started']+5390,w['began']+5365)"),
          ("0<w['staged']<180","0<w['staged']<177"),("w['started']+180","w['started']+177"))
    amend(s/'audit122.py',("ack['data']['seconds']<181","ack['data']['seconds']<421"))
    amend(s/'wavecheck.py',('    created=[]',"""    need(sum(x['site']=='host.account' for x in log)<=9744,'wave samples')
    created=[]"""),
          ("v['mode'] in ('pair','duo')","v['mode']=='quad'"),("v['cap'] in (1,2)","v['cap']==25"),
          ("z['heaps'][1]-z['heaps'][0] for z in workers if len(z['heaps'])==2",
           "b-a for z in workers for a,b in zip(z['heaps'],z['heaps'][1:])"))
    code=pinned('sync4/cohort.py')
    shared=code[code.index("    amend(s/'rules.py'",code.index('def workers(s):')):]
    env=dict(amend=amend,edits=edits)
    exec('def resources(s):\n'+shared,env)
    env['resources'](s)
    amend(s/'wavecheck.py',('<=19488,','<=173728,'),
          ('all(len(x)==5','all(len(x)==25'),
          ('''    return sum(max(0.,min(end for _,end in cohort)-max(begin for begin,_ in cohort))
               for cohort in zip(*streams))''','''    edges=sorted((t,sign) for xs in streams for a,b in xs for t,sign in ((a,1),(b,-1)))
    count,area,last=0,0.,edges[0][0]
    for t,sign in edges:
        if count==4:area+=t-last
        count+=sign
        last=t
    return area'''))
    queues(s)
    streams(s)
    checks(s)


def queues(s):
    """Do not put exit replay ahead of another slot's time-bounded acknowledgement."""
    w=(s/'waves.py').read_text()
    amend(s/'waves.py',('stop=start+600','stop=start+6000'),('wave.begin+580','wave.begin+5380'),
          ('wave.begin+599','wave.begin+5399'),('else self.audit_start)+180','else self.audit_start)+420'),
          ('                        result.append(verify(status,fresh,complete))',"""                        self.acquired=now()
                        result.append(verify(status,fresh,complete))
                        self.reviewed=now()
                        need(self.reviewed-self.acquired<180,'single audit deadline')"""),
          ("                    need(now()<end,'review cutoff')","""                    need(now()<end and (not getattr(self,'acquired',None) or now()<self.acquired+180),'review cutoff')"""),
          ("""                need(done.wait(max(0,end-now())) and now()<end,'late audit')
                if errors:raise errors[0]""","""                completed=done.wait(max(0,end-now()))
                if errors:raise errors[0]
                need(completed and now()<end,'late audit')"""),
          ('            done,ask,answer,abort=', '            self.acquired=None\n            done,ask,answer,abort='),
          ("""            self.meter.sign(self)
            with wave.review:
                wave.active()
                return c.outcome(self.p,read(self.d/'build.json'),False,None)""",
           """            wave.active()
            self.meter.sign(self)
            need(self.first is None and self.ended and now()<self.cut,'incomplete cleanup')
            return self.pid"""),
          (w[w.index('            need(h.execute'):w.index('        except BaseException as ex:',w.index('            need(h.execute'))],
           """            recovered=h.execute(None)
            need(recovered==h.pid and now()<h.cut,'recovery deadline')
            with wave.lock:
                wave.active()
                wave.results[i]=recovered
"""),
          (w[w.index('    result=wavecheck.review'):w.index('    return result',w.index('    result=wavecheck.review'))],
           """    end=now()
    need(end<stop and end-wave.begin<5400,'wave budget')
    import evalguard,signal
    def timeout(*_):
        raise TimeoutError('post-exit audit')
    signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,5400)
    members=[]
    for i,name in enumerate(names):
        evalguard.current(t)
        p=t/'output'/name
        unit=audit.worker(p,t/'pending',seal=True)
        need(unit['pid']==wave.results[i],'post-exit identity')
        members.append(unit)
    result=wavecheck.review(t,names,members)
    result.update(begin=wave.begin,end=end)
    c.lock(wave.folder/'signed.json',result)
"""),
          ("need(now()<stop and c.baseline()==root,'final fingerprints')","""import signal,evalguard
        evalguard.current(t)
        need(r['end']<stop and c.baseline()==root,'final fingerprints')"""),
          ("        c.lock(t/'window.json',dict(begin=start,end=now(),request=pin_,summary=key(result)))",
           """        reviewed=now()
        need(0<=reviewed-r['end']<5400,'post-exit budget')
        c.lock(t/'window.json',dict(begin=start,end=r['end'],reviewed=reviewed,request=pin_,summary=key(result)))
        signal.setitimer(signal.ITIMER_REAL,0)"""))
    amend(s/'control.py',("""        result=self.sign()
        lock(p/'result.json',result)
        need((self.first is None)==(result['status']=='PASS'),'first error')
        return result""","""        need(self.first is None,'worker stopped')
        return self.sign()"""))
    amend(s/'audit.py',('def worker(p,d):','def worker(p,d,*,seal=False):'),
          ("    need(r==read(p/'result.json')","""    if seal:
        need(sys.argv and Path(sys.argv[0]).resolve()==HERE/'run.py' and r['status']=='PASS','cold verifier cannot seal')
        import control
        control.lock(p/'result.json',r)
    need(r==read(p/'result.json')"""))
    amend(s/'wavecheck.py',("clock['request']==key(v),'outer clock'",
                           "clock['request']==key(v) and 0<=clock['reviewed']-clock['end']<5400,'outer clock'"),
          ("prior<=row['begin']<row['end']<=min(clock['end'],row['begin']+LIMITS['process'])",
           "prior<=row['begin']<row['end']==clock['end']<row['begin']+LIMITS['process']"))


def streams(s):
    code=pinned('prefix_delta/project_delta.py')
    # Import only the live prefix adapter. No training broker or optimizer is part of this kit.
    code=code[code.index('def edit('):code.index('def install(')]+code[code.index('def live('):code.index('def replay(')]
    code=code[:code.index("    edit(root,'broker.py'")]+code[code.index("    edit(root,'run.py'"):]
    ns={}
    exec(code,ns)
    ns['live'](s)
    (s/'delta.py').write_text(edits(pinned('prefix_delta/delta.py'),
         ("ack['data']['seconds'] < 25","ack['data']['seconds'] < 421"),
         ('        registrations =',"""        from streaming import sides
        observed=sides(min(i+1,len(self.jobs)))
        registrations ="""),
         ('*registrations} <= names','*registrations,*observed} <= names'),
         ('names <= registrations |','names <= registrations | observed |'),
         ("            if name.endswith('.jsonl'):", """            if name in observed:
                need(not old or not data,'modified sealed sidecar')
            elif name.endswith('.jsonl'):""")))
    (s/'streaming.py').write_bytes((HERE/'streaming.py').read_bytes())
    amend(s/'boundary.py',('reconcile.inventory(d,count)','reconcile.inventory(d,len(keys) if getattr(delta,"replay",False) else count)'),
          ('core.tapes(p,d,test,manifest,manifest,count,complete,summary)','core.tapes(p,d,test,manifest,manifest,count,complete)'))
    amend(s/'contract.py',('def pin(p):return sha(p.read_bytes())',"""def pin(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):h.update(block)
    return h.hexdigest()"""))
    a=(s/'control.py').read_text()
    amend(s/'control.py', (a[a.index('def mirror('):a.index('class Host:')],'from streaming import mirror\n\n\n'),
          (a[a.index('        lines=file.read_bytes()'):a.index("        lock(self.p/'stopped-prefix")],
           """        from streaming import failure
        record=failure(file,read(self.d/'build.json'))
"""))
    amend(s/'evidence.py',("    ev=rows(p/'capture/events.jsonl')","    import streaming"),
          ("    diagnosis=classify(ev,build,test)\n    guards=resources(p,w,pressure)","    logged={}\n    guards=resources(p,w,pressure,logged)"),
          ("releases=sorted(p.glob('release*.json'))","releases=streaming.numbered(p,'release')"),
          ("1<=present<=len(read(p/'jobs.json'))<=2","present==len(read(p/'jobs.json'))==25"),
          ("    recs,events=boundary.review(p,m,present,complete,test)","""    need(complete and not test,'incomplete batch')
    recs,diagnosis,ev,summary=streaming.replay(p,m,build)
    need(all(x['diagnostic']['blocked'] is False for x in diagnosis),'retention or incomplete')"""),
          ("0<=row['sent']-row['begin']<180", """row['begin']<=row['acquired']<=row['reviewed']<=row['sent'] and
                 row['reviewed']-row['acquired']<180 and 0<=row['sent']-row['begin']<420"""),
          ("gate=wavecheck.gate(p,row['guard'])","gate=logged[row['guard']]"),
          ("        summary=v.tail(p/'capture',recs[0]['job'],m['pid'],test)\n",""))
    amend(s/'meter.py',((s/'meter.py').read_text().split("    if prefix is None:\n",1)[1].split('    for seq,line',1)[0],
                         "        lines=streaming.ledger(f,None)\n    else:\n        lines=streaming.ledger(f,prefix)\n"),
          ('    if prefix is None:\n','    import streaming\n    if prefix is None:\n'),
          ("        digest,end=key(x),x['at']","""        digest,end=key(x),x['at']
        streaming.compact(x)"""))
    amend(s/'wavecheck.py',('def resources(p,w,_):','def resources(p,w,_,logged):'),
          ('    meter.confirm(q,w,i)','    meter.confirm(q,w,i)\n    logged.update({x["seq"]:x for x in mine if x["site"]=="gate.send"})'),
          ("        members=[]","        del log\n        members=[]"))


def checks(s):
    # Prefix copying belongs to the supervised interval. Revalidate it before ACK.
    amend(s/'control.py',("        self.delta.snapshot(self.admitted)\n","",2),
          ("        os.link(tmp,ack)", """        import evalguard
        evalguard.current(self.t)
        need(now()<min(start+420,status['hard']),'withdrawn gate')
        os.link(tmp,ack)"""))
    amend(s/'run.py',('            if not complete:\n                index=len(self.admitted)',
          '            self.delta.snapshot(self.admitted)\n            if not complete:\n                index=len(self.admitted)'),
          ("c.pin(f)==c.read(p/f'prefix{index}.json')['events']", "c.pin(f)==c.read(p/f'prefix{index}.json')['events'] and c.pin(p/'capture/runtime.jsonl')==c.read(p/f'prefix{index}.json')['runtime']"))
    amend(s/'evidence.py',('    for i,r in enumerate(recs):\n        need(key(r)',"""    need(len(logged)==26,'25 releases plus final check')
    ordered=iter(sorted(logged))
    for i,r in enumerate(recs):
        need(key(r)"""),
          ("            sample=w['samples'][row['sample']-1]", """            need(row['guard']==next(ordered) and type(row['sample']) is int and
                 0<row['sample']<=len(w['samples']),'release order')
            sample=w['samples'][row['sample']-1]"""),
          ("sample['at']<=gate['at']<=row['sent']","row['acquired']<=sample['at']<=gate['at']<=row['reviewed']"))
    # Retain only identities from prior worker observations, not four large sample lists.
    amend(s/'wavecheck.py',("    watches=[read(t/'output'/name/'observed.json') for name in names]",
                            """    def identity(name):
        watch=read(t/'output'/name/'observed.json')
        return {k:watch[k] for k in ('pid','nonce','birth','owner','reapedAt')}
    watches=[identity(name) for name in names]"""))
    amend(s/'protocol.py',("0 < endpoint['mono']-stage['mono'] and",
                            "0 < endpoint['mono']-stage['mono'] and endpoint['mono']-ev[0]['mono']<555 and"))
