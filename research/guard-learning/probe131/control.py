"""One serial attempt, one private tree per PID. External authority is checked before the process exists."""
import shutil,subprocess,signal,time,resource
from xml.etree import ElementTree as ET
from evidence import *
from watch import now,append
import supervise,verify115,spec122,judge107


def lock(p,data):
    with p.open('xb') as f:
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())


def baseline():
    # Same 122 fingerprint, pruning research and indexes before descending.
    g=Path.home()/'Library/Application Support/Steam/steamapps/common/Barotrauma/Barotrauma.app/Contents/MacOS'
    def manifest(root):
        files=[]
        for folder,dirs,names in os.walk(root):
            dirs[:]=[k for k in dirs if k not in ('.git','.codegraph','research')]
            for n in names:
                p=Path(folder)/n
                if p.is_file():files.append(p)
        return key([(str(p.relative_to(root)),st.st_size,st.st_mtime_ns) for p in sorted(files) for st in [p.stat()]])
    plugins={}
    for node in ET.parse(g/'config_player.xml').getroot().iter('package'):
        p=(g/node.get('path')).resolve().parent
        name=ET.parse(p/'filelist.xml').getroot().get('name')
        plugins[name]=manifest(p)
    data=Path.home()/'Library/Application Support/Daedalic Entertainment GmbH/Barotrauma'
    return dict(config=key([pin(g/n) for n in ('config_player.xml','serversettings.xml')]),
           data=manifest(g/'Data'),saves=key([(p.stat().st_size,p.stat().st_mtime_ns) for p in sorted(data.rglob('*.save'))]),
           server=pin(g/'DedicatedServer'),plugins=plugins,trust=pin(g/'Data/approvedassemblies.xml'),
           original=pin(g/DDAFILE))


def inventory(g):
    result={}
    for p in sorted(g.rglob('*')):
        need(not p.is_symlink(),'symlink')
        if p.is_dir():continue
        need(p.is_file() and p.stat().st_nlink==1,'non-private file')
        k=str(p.relative_to(g))
        a=hashlib.sha256()
        with p.open('rb') as f:
            for part in iter(lambda:f.read(2**20),b''):a.update(part)
        result[k]=a.hexdigest()
    return result


def check_tree(g,e,additional=None):
    a=ET.parse(g/'serversettings.xml').getroot().attrib
    for k in ('ispublic','requireauthentication','enableupnp','autorestart','allowmoddownloads','allowfiletransfers'):
        need([v.lower() for j,v in a.items() if j.lower()==k]==['false'],'private settings')
    need(not (g/'LocalMods/BarotraumaMCP').exists() and not any((g/x).exists() for x in
         ('DedicatedServer','Barotrauma','Flow','Flow.dll','WorldTypes.cs','script.json','model.json',
          'policy.json','original.json','state.json','guard.ready','exit.ready')),'extra entry')
    r=inventory(g)
    need(all(r.get(k)==v for k,v in e.items()),'pinned engine')
    for name,digest in (additional or {}).items():need(r.pop(name)==digest,'deployment')
    return dict(files=len(r),digest=key(r))


def mirror(w,p):
    cap=p/'capture'
    cap.mkdir(exist_ok=True)
    keys={j['episode']+'.registration' for j in read(p/'jobs.json')}
    for file in (w/'capture').iterdir():
        need(file.is_file() and file.stat().st_nlink==1 and not file.is_symlink() and
             (file.name in keys or file.suffix=='.jsonl' and file.stem in ['runtime','events',*judge107.CHANNELS]),'unexpected capture')
        dst=cap/file.name
        if dst.exists():
            with file.open('rb') as f:need(sha(f.read(dst.stat().st_size))==pin(dst),'prefix rewrite')
        shutil.copyfile(file,dst)
        need(pin(file)==pin(dst),'capture copy')


class Host:
    def __init__(self,t,p,name,test,front):
        self.t,self.p,self.name,self.test=t,p,name,test
        self.d=t/'pending'
        self.w=t/('unit-'+name)
        self.z=read(p/'freeze.json')
        self.jobs=read(p/'jobs.json')
        self.game=self.jobs[0]['episode']
        self.exe=self.z['exe']
        self.pid=None
        self.first=None
        self.admitted=[]
        self.meter=meter.Meter(t,p,name,self.jobs,self.fault,front)
        need(pin(t/'bin/observe.dylib')==read(self.d/'build.json')['observer'],'observer')
        self.inspect_fn=supervise.inspector(t/'bin/observe.dylib')
        self.poll=None
        self.n=0
        self.birth=None
        self.begin=now()
        self.cut=self.begin+600

    def fault(self,i,reason):
        if self.first is None:
            self.first=dict(at=now(),pid=self.pid,game=self.game,admitted=len(self.admitted),
                            reason=reason.replace(str(Path.home()),'$HOME')[:400])
            try:lock(self.p/'first.json',self.first)
            except OSError:append(self.t/'storage.jsonl','first',self.first)

    def fail(self,reason):self.fault(None,reason)
    def check(self,site):
        need(self.first is None,'batch stopped')
        poll=site=='host.before_sample'
        if poll:self.n+=1
        r=self.meter.take(site,0,self.pid,phase=self.name,number=self.n if poll else None)
        if poll:self.poll=r['seq']
        return r
    def inspect(self,fn,pid):
        need(self.pid==pid,'foreign pid')
        return fn(pid)
    def create(self,cmd,**opts):
        need(cmd[3]==self.exe and cmd[0]=='/usr/bin/sandbox-exec' and
             pin(Path(cmd[2]))==self.z['sandbox']['original'] and pin(Path(self.exe))==self.z['host'],'launch identity')
        if self.test:
            need(self.name not in LABELS or self.game.startswith('fixture-'),'fixture keys')
            need(Path(self.exe).name=='Flow' and self.z['test'] and self.w.parent==self.t,'fixture binary')
        else:
            spec122.check(self.p,False,prelaunch=True)
            need(read(self.t/'spent.json')['request']==pin(self.d/'request.json') and
                 read(self.p/'claim.json')['freeze']==key(self.z),'missing consumption')
        self.check('dispatch')
        return subprocess.Popen(cmd,**opts)
    def spawned(self,pid,status):self.pid=pid
    def measure(self,s,w):
        r=self.meter.take('host.account',0,self.pid,sample=s,number=len(w['samples']),phase=self.name)
        s.update(r['raw'],poll=self.poll,guard=r['seq'],decision=r['decision'],combined=r['combined'],rssAt=r['at'])
        self.poll=None
        self.measured=r
    def account(self,s,w):
        need(self.measured['hit']==[] and self.measured['one']==s['rss'] and self.first is None,'account')
        if self.birth is None:
            self.birth=w['birth']
            self.meta=dict(pid=self.pid,nonce=w['nonce'],parent=w['owner'],birth=self.birth,
                           **{k:self.z[k] for k in ('entry','image','exe','plan')})
            lock(self.p/'manifest.json',self.meta)
    def peak(self,high):
        self.meter.take('wait4.peak',0,self.pid,peak=high,phase='reap')
    def closing(self):
        need(self.ended and len(self.admitted)==len(self.jobs),'missing final check')
        self.check('host.before_release')
    def stage(self):
        f=self.w/'capture/events.jsonl'
        return f.exists() and b'"kind":"stage"' in f.read_bytes()
    def snapshot_failure(self):
        # Independent of the decision reader. Always preserve a valid prefix of a torn final line.
        file=self.p/'capture/events.jsonl'
        if not self.first or not file.is_file():return
        lines=file.read_bytes().splitlines(keepends=True)
        prefix=[]
        for line in lines:
            if not line.endswith(b'\n'):break
            try:prefix.append(json.loads(line,object_pairs_hook=strict))
            except ValueError:break
        record=dict(whole=pin(file),completeLines=len(prefix),totalLines=len(lines),
                    starts=sum(e['kind']=='retention_start' for e in prefix))
        try:record['diagnosis']=classify(prefix,read(self.d/'build.json'),self.test)
        except Exception as exc:record.update(diagnosticError=type(exc).__name__,detail=str(exc)[:96])
        lock(self.p/'stopped-prefix.json',record)
    def verify(self,status,sample,complete):
        i=len(self.admitted)
        def live():
            s=sample()
            verify115.live(s,status,self.exe)
            r=self.check('gate.send')
            self.guard=r
            return dict(pid=self.pid,identity=dict(s,exe=sha(s['exe'].encode())),level=r['raw']['pressure'],
                physical=r['raw']['physical'],disk=r['raw']['disk'],rss=s['rss'],site=r['site'],hits=r['hit'])
        def observe(records,events):
            need(records[:i]==self.admitted,'changed decision')
            if not complete:lock(self.p/f'decision{i}.json',records[-1])
            diagnosis=classify(events,read(self.d/'build.json'),self.test)
            if not complete:
                lock(self.p/f'trace{i}.json',diagnosis[-1])
                need(not records[-1]['guard']['fault'],records[-1]['guard']['fault'])
        if self.test:
            records,events=boundary.review(self.p,self.meta,i+int(not complete),complete,True)
            observe(records,events)
            need(not records[-1]['guard']['fault'],records[-1]['guard']['fault'])
            live()
        else:
            records,_=spec122.checkpoint(self.p,self.admitted,complete,live,observe)
        return records
    def checkpoint(self,cwd,p,status,fixture,sample):
        i=len(self.admitted)
        need(self.test==fixture and i<=len(self.jobs),'phase')
        if i==1 and len(self.jobs)==2 and 'secondStaged' not in status:
            need(now()-self.sent<177,'second cold deadline')
            if (self.w/'capture/events.jsonl').read_bytes().count(b'"kind":"stage"')==2:status['secondStaged']=now()
        request=cwd/f'gate{i}.ready'
        if not request.exists():return
        start=now()
        ack=cwd/f'gate{i}.ack'
        need(i<len(self.jobs) and not request.is_symlink() and request.stat().st_nlink==1 and not ack.exists(),'unrequested gate')
        shutil.copyfile(request,p/request.name)
        mirror(self.w,p)
        records=self.verify(status,sample,False)
        r=records[-1]
        self.sent=now()
        need(self.sent<status['hard'] and self.sent-start<24 and r['offer']==pin(request),'late or replaced')
        lock(p/f'release{i}.json',dict(record=key(r),offer=r['offer'],begin=start,sent=self.sent,
             sample=len(status['samples']),guard=self.guard['seq']))
        tmp=cwd/f'gate{i}.accept'
        with tmp.open('x') as stream:
            stream.write(r['offer'])
            stream.flush()
            os.fsync(stream.fileno())
        need(now()<min(start+24,status['hard']),'release cutoff')
        os.link(tmp,ack)
        tmp.unlink()
        self.admitted=records
    def complete(self,cwd,status,sample):
        need(len(self.admitted)==len(self.jobs),'premature exit')
        mirror(self.w,self.p)
        self.verify(status,sample,True)
        self.ended=True

    def execute(self,restore):
        t,w,p,z=self.t,self.w,self.p,self.z
        g=w/'game'
        status=None
        self.ended=False
        def timeout(*_):raise TimeoutError('absolute process window')
        signal.signal(signal.SIGALRM,timeout)
        need(now()<self.cut-20,'insufficient recovery budget')
        signal.setitimer(signal.ITIMER_REAL,min(580,self.cut-now()-15))
        try:
            self.check('batch.before')
            self.check('private.start')
            w.mkdir(mode=0o700)
            for folder in ('home','tmp','capture'):(w/folder).mkdir()
            subprocess.run(['/bin/cp','-cR',t/('bcl' if self.test else 'tree'),g],check=True,timeout=35)
            for name in ('jobs','permit','plan'):
                file=name+'.json'
                shutil.copyfile(p/file,g/file)
                need(pin(g/file)==z[name],'deployment')
            shutil.copyfile(p/'jobs.json',w/'jobs.json')
            sb=w/'policy.sb'
            sb.write_text(profile(t,self.name,self.test).replace('$HOME',str(Path.home())))
            need(pin(sb)==z['sandbox']['original'] and pin(g/Path(self.exe).with_suffix('.dll').name)==z['entry'],'copied build')
            if self.test:
                need(not any('Probe' in k or 'DedicatedServer' in k or 'Barotrauma' in k for k in inventory(g)),'engine in test')
            else:
                need(str(g/'Probe')==self.exe and check_tree(g,read(self.d/'engine.json'),
                    {k+'.json':z[k] for k in ('jobs','permit','plan')})==z['inventory'] and baseline()==z['base'],'drift')
            self.check('private.ready')
            home=str(w/'home')
            env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
                N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',CFFIXED_USER_HOME=home,
                DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,
                MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
            if self.test:env.update(CASE=self.name,DOTNET_PROCESSOR_COUNT='1')
            self.check('intent')
            lock(p/'intent.json',dict(job=read(p/'plan.json')['jobs'][0],fixture=self.test,exe=self.exe,
                 entry=z['entry'],freeze=key(z),began=self.begin,profile=pin(sb)))
            cmd=['/usr/bin/sandbox-exec','-f',str(sb),self.exe,'formal']
            status=supervise.supervise(cmd,env,g,p,self.inspect_fn,min(self.begin+(34 if self.test else 565),self.cut-20),self.stage,
                                       control=self,test='normal' if self.test else None)
            status['began']=self.begin
            if status['fault']:self.fail(status['fault'])
            lock(p/'observed.json',status)
            need(status['gone'] and status['waitPid']==self.pid,'unknown child')
        except BaseException as exc:
            self.fail(type(exc).__name__+' '+str(exc))
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
            can=self.pid is None or status and status.get('gone') and status.get('waitPid')==self.pid
            if can:
                trust=None
                try:
                    if (w/'capture').exists():mirror(w,p)
                    trust=z['base']['trust'] if self.test else pin(g/'Data/approvedassemblies.xml')
                    self.snapshot_failure()
                except BaseException as exc:self.fail('preservation '+str(exc))
                finally:
                    if w.exists():shutil.rmtree(w)
                    absent=self.inspect_fn(self.pid) if self.pid else None
                    base=baseline()
                    lock(p/'finish.json',dict(pid=self.pid,absent=absent,deleted=not w.exists(),base=base,
                         trust=trust,at=now(),first=self.first))
                    need(not w.exists() and base==z['base'] and trust==base['trust'] and now()<min(self.begin+600,self.cut)
                         and (self.pid is None or absent['code']==1),'recovery')
        self.meter.take('sign.primary',0,self.pid,phase='review')
        self.meter.take('batch.after',0,self.pid,phase='review')
        self.meter.seal()
        result=outcome(p,read(self.d/'build.json'),self.test,restore)
        lock(p/'result.json',result)
        need((self.first is None)==(result['status']=='PASS'),'first error')
        return result
