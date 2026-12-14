"""Two streaming jobs, one immutable snapshot. Only synthetic/125-V is accepted."""
import json, math, os, select, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'policy113'))
import whole
from whole import h, need, digest, read, encode, sha, keys, same
import client

NS = 'synthetic/125-V/striped-2/v1'
DOMAIN = 'synthetic-only/126'
PARENT = dict(state='bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9',
              model='5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01')
PINS = {'inputs.json':'802db1be3519a23a3bb55685fac15849d6e21d788dfd25fe706a5417f3a8133a',
        'state-11.json':PARENT['state'], 'model-11.json':PARENT['model'],
        '125-receipt.json':'b7b77224552a68e9bf29d312d6510755543dd2cffdff061adf4f0a7dd3e8fac2',
        '120-receipt.json':'2144de58486c69fa686d48286649ef036d81af31a20af22b6f4bebdc74f3f74c'}


def load(root):
    for name,pin in PINS.items():
        need(sha((root/'input'/name).read_bytes())==pin, 'source '+name)
    cp = read(root/'input/state-11.json')
    whole.Anchor(PARENT['state'],PARENT['model'],229).restore(cp)
    tape = read(root/'input/inputs.json')
    need(cp['step']==11 and tape['schema']==NS and digest(tape)==PINS['inputs.json'], 'source schema')
    return cp,tape


def persist(path,obj,mode='xb'):
    with path.open(mode) as f:
        f.write(encode(obj))
        f.flush()
        os.fsync(f.fileno())


def atomic(path,obj):
    # Publish only with a no-clobber hard link, on the same volume.
    part = path.with_suffix('.partial')
    persist(part,obj)
    os.link(part,path)
    part.unlink()


def hashes(root):
    return {str(p.relative_to(root)):sha(p.read_bytes()) for p in sorted(root.rglob('*')) if p.is_file()}


class Port:
    def __init__(self,work,model,pin):
        self.work,self.model,self.pin = work,model,pin
        self.count = 0

    def __enter__(self):
        self.process = subprocess.Popen([client.DOTNET,self.work/'Striped.dll'],cwd=self.work,
            env=client.environment(self.work),stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
        try:
            self.boot = self.ask(dict(model=self.model,digest=self.pin,scope=DOMAIN))
            need(self.boot==dict(pid=self.process.pid,policy=self.pin),'C# boot')
            return self
        except BaseException:
            self.__exit__(True,None,None)
            raise

    def ask(self,wire):
        p = self.process
        need(p.stdin.write(encode(wire))==len(encode(wire)), 'short write')
        need(select.select([p.stdout],[],[],10)[0],'C# timeout')
        return json.loads(p.stdout.readline(),object_pairs_hook=h.strict)

    def choose(self,start,slot,k,rows,mask):
        response = self.ask(dict(start=start,slot=slot,k=k,rows=rows,mask=mask))
        self.count += 1
        keys(response,'counter draw evaluation number')
        c = start+2*k+slot
        need(same(response['counter'],c) and response['draw']==h.unit('sample',c)
             and response['number']==self.count,'C# stripe')
        ev = response['evaluation']
        keys(ev,'scores probabilities greedy index probability')
        a = ev['index']
        need(type(a) is int and (0<=a<len(rows) and mask[a] if rows else a==-1),'C# illegal')
        return response

    def __exit__(self,exc,*args):
        p = self.process
        try:
            p.stdin.close()
            status = p.wait(timeout=5)
            if not exc:
                need(status==0 and not p.stdout.read(), 'C# exit')
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=5)
            p.stdout.close()


def integer(x):
    return type(x) is int and 0<=x<2**63


def binding(header,slot,event):
    return digest([header,slot,{k:v for k,v in event.items() if k not in ('issued','ticket','consumed')}])


class Stream:
    def __init__(self,header,slot):
        self.header,self.slot = header,slot
        self.job = header['jobs'][slot]
        self.frame,self.end = 0,None
        self.samples,self.links,self.terms = [],[],[]
        self.seq,self.calls = (dict.fromkeys(whole.SEATS,1) for _ in range(2))
        self.targets,self.seen = {},set()

    def feed(self,e,port,record):
        need(not self.end,'after end')
        need(same(e['slot'],self.slot) and e['job']==self.job,'slot/job')
        need(integer(e['frame']) and e['frame']>=max(1,self.frame),'frame')
        self.frame = e['frame']
        kind = e['kind']
        if kind=='end':
            keys(e,'kind slot job count frame reward complete')
            need(e['complete'] is True and same(e['count'],len(self.samples))
                 and type(e['reward']) is int and abs(e['reward'])==1,'terminal')
            self.end = e
            record('end',e)
            return
        s,t = e['seat'],e['ticket']
        need(s in self.seq and (kind,t) not in self.seen,'duplicate or seat')
        self.seen.add((kind,t))
        if kind in ('cache','delivery'):
            keys(e,'kind job slot frame ticket seat sourceSeq executionSeq')
            need(t in self.targets and same(self.targets[t][:2],(s,e['sourceSeq'])),'link')
            need(same(e['executionSeq'],self.seq[s] if kind=='cache' else None),'link sequence')
            self.seq[s] += int(kind=='cache')
            self.links.append(dict(e,target=self.targets[t][2]))
            record(kind,e)
            return
        keys(e,'kind job slot frame ticket seat k seq call counter consumed rows mask legal issued')
        need(kind=='new' and e['consumed'] is True,'consumption')
        b,i,k = self.header['start'],self.slot,len(self.samples)
        need(integer(b+2*(k+1)),'overflow')
        c = b+2*k+i
        need(same([e['k'],e['counter']],[k,c]),'striped index')
        need(same([e['call'],e['seq']],[self.calls[s],self.seq[s]]),'seat sequence')
        rows,mask,legal = e['rows'],e['mask'],e['legal']
        h.validate_input(rows,mask)
        need(len(legal)==len(rows)==len(set(legal)) and all(integer(v) and v for v in legal),'legal')
        need(t==binding(self.header,i,e),'ticket')
        need(type(e['issued']) is bool if rows else e['issued'] is None,'issue')
        record('reserved',dict(slot=i,counter=c,k=k,ticket=t))
        r = port.choose(b,i,k,rows,mask)
        record('consumed',dict(slot=i,ticket=t,response=r))
        ev = r['evaluation']
        a = ev['index']
        target = legal[a] if rows else 0
        self.samples.append(dict(k=k,counter=c,ticket=t,draw=r['draw'],target=target,
                                 **{key:v for key,v in ev.items() if key!='scores'}))
        self.calls[s] += 1
        if rows:
            self.targets[t] = (s,self.seq[s],target)
            self.seq[s] += 1
        if sum(mask)>1:
            self.terms.append(h.log_gradient(port.model,rows,mask,a))

    def report(self):
        need(self.end is not None,'missing terminal')
        signed = [self.end['reward']*math.fsum(t[i] for t in self.terms) for i in range(64)]
        return dict(job=self.job,slot=self.slot,samples=self.samples,links=self.links,terminal=self.end,signed=signed)


def schedule(trial,order):
    streams = [iter(s) for s in trial['streams']]
    need(len(streams)==2,'pair')
    if order is None:  # exhaust slot 0 before even fetching slot 1
        for i,events in enumerate(streams):
            for e in events:
                yield i,e
    else:
        for i in order:
            need(integer(i) and i<2,'order')
            e = next(streams[i],None)
            need(e is not None,'truncated stream')
            yield i,e
        need(all(next(s,None) is None for s in streams),'unread suffix')


def collect(folder,header,start,events,port):
    folder.mkdir()
    journal = folder/'journal.jsonl'
    def record(kind,data):
        persist(journal,dict(kind=kind,data=data),'ab')
    record('begin',header)
    try:
        keys(header,'namespace parent batch start jobs')
        need(header['namespace']==NS and header['parent']==PARENT and port.pin==PARENT['model']
             and digest(port.model)==port.pin,'parent/domain')
        need(integer(header['start']) and header['start']==start,'retired range')
        need(len(header['jobs'])==len(set(header['jobs']))==2,'jobs')
        slots = [Stream(header,i) for i in range(2)]
        for i,e in events:
            need(integer(i) and i<2,'slot')
            slots[i].feed(e,port,record)
            if e['kind']=='end':
                need(digest(port.model)==port.pin,'parent changed')
        episodes = [s.report() for s in slots]
        counts = [len(s.samples) for s in slots]
        boundary = start+2*max(counts)
        used = sorted(q['counter'] for s in slots for q in s.samples)
        skipped = sorted(set(range(start,boundary))-set(used))
        info = whole.aggregate([dict(signed=ep['signed'],multi=len(s.terms),start=start,next=boundary)
                                for ep,s in zip(episodes,slots)])
        result = dict(batch=header['batch'],start=start,next=boundary,used=used,skipped=skipped,
                      episodes=episodes,counts=counts,gradient=info['gradient'],denominator=info['denominator'],
                      status='SIGNAL' if info['feedback']=='SIGNAL' else 'SKIP')
        atomic(folder/'batch.json',result)
        return result
    except BaseException as error:
        record('locked',dict(error=type(error).__name__,reason=str(error)[:150]))
        raise


def child(cp,batch):
    # Both episodes must be closed. No sequential optimizer or intermediate parent.
    whole.Anchor(PARENT['state'],PARENT['model'],229).restore(cp)
    need(batch['start']==cp['cursor'] and batch['status']=='SIGNAL' and batch['denominator']==2
         and len(batch['episodes'])==2 and all(x['terminal']['complete'] for x in batch['episodes']),'update')
    opt = cp['optimizer']
    need(cp['step']>=opt['outputOnly'] and len(batch['gradient'])==64,'optimizer')
    v = [opt['momentum']*old+g for old,g in zip(cp['velocity'],batch['gradient'])]
    m = dict(cp['model'],step=cp['step']+1,parent=cp['policy'],
             theta=[w+opt['rate']*d for w,d in zip(cp['model']['theta'],v)])
    nxt = dict(cp,previous=digest(cp),step=m['step'],cursor=batch['next'],model=m,policy=digest(m),velocity=v)
    h.restore(nxt,digest(nxt))
    return dict(scope=DOMAIN,native=False,evaluation=False,authorized=False,batch=digest(batch),checkpoint=nxt)
