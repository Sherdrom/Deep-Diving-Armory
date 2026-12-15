"""Bounded replay of the original ordered records. No native imports or live IPC."""
import hashlib
import json
from contextlib import ExitStack

from contract import encode, key, need, pin, read, strict
from delta import Progress, TAPES, CHANNELS, _append, _file


def sides(n):
    need(type(n) is int and 0<=n<=25,'capture count')
    return {stem+str(i)+'.jsonl' for stem in ('reach','intent','spatial','graph','modules','joint') for i in range(n)}


def numbered(p,stem):
    files=[p/f'{stem}{i}.json' for i in range(25)]
    need(set(files)==set(p.glob(stem+'*.json')),stem+' windows')
    return files


def mirror(w,p):
    dst=p/'capture'
    dst.mkdir(exist_ok=True)
    src=w/'capture'
    need(not src.is_symlink() and not dst.is_symlink(),'capture link')
    names={j['episode']+'.registration' for j in read(p/'jobs.json')}|sides(25)|{n+'.jsonl' for n in TAPES}
    need({f.name for f in dst.iterdir()}<={f.name for f in src.iterdir()}<=names,'unexpected capture')
    for f in src.iterdir():
        d=dst/f.name
        old=(_file(d)[2],pin(d)) if d.exists() else None
        _append(f,d,old)


def failure(path,build):
    from evidence import classify
    count=starts=total=0
    ok=True
    part=[]
    for line in path.open('rb'):
        total+=1
        if not ok or not line.endswith(b'\n'):
            ok=False
            continue
        try:
            e=json.loads(line,object_pairs_hook=strict)
        except ValueError:
            ok=False
            continue
        if not isinstance(e,dict) or type(e.get('kind')) is not str:
            ok=False
            continue
        count+=1
        if e['kind']=='retention_start':
            starts+=1
        if e['kind']=='clear' or e['kind'].startswith('retention'):
            part.append((count,e))
    record=dict(whole=pin(path),completeLines=count,totalLines=total,starts=starts)
    try:
        for i,(n,e) in enumerate(part):
            if e['kind']=='retention':
                need(i>=2 and part[i-2][0]==n-2,'nonadjacent diagnostic')
        result=classify([x for _,x in part],build,False)
        for row in result:
            for k in ('start','line'):
                if k in row:row[k]=part[row[k]-1][0]
            if 'diagnostic' in row:row['diagnostic']['line']=row['line']
        record['diagnosis']=result
    except Exception as exc:
        record.update(diagnosticError=type(exc).__name__,detail=str(exc)[:96])
    return record


def ledger(f,prefix):
    digest=hashlib.sha256()
    with (f/'resources.jsonl').open('rb') as stream:
        left=prefix['size'] if prefix else None
        need(left is None or type(left) is int and left>0,'ledger extent')
        while left!=0:
            line=stream.readline()
            if not line:break
            need(line.endswith(b'\n') and (left is None or len(line)<=left),'torn ledger')
            if left is not None:left-=len(line)
            digest.update(line)
            yield json.loads(line,object_pairs_hook=strict)
        need(prefix is None or left==0 and digest.hexdigest()==prefix['digest'],'signed prefix')


def compact(x):
    # These fields have already been checked against the previous digest, guard and four identities.
    site=x['site']
    for k in ('keys','thresholds','previous','scope','phase'):
        del x[k]
    if site=='host.account':
        x['basis']={str(x['ordinal']):x['basis'][str(x['ordinal'])]}
    else:
        del x['basis']


def chunk(stream,field,kind):
    body=bytearray()
    for line in stream:
        need(line.endswith(b'\n'),'torn record')
        body.extend(line)
        if json.loads(line,object_pairs_hook=strict)[field]==kind:
            return bytes(body)
    raise ValueError('missing '+kind)


def replay(p,manifest,build):
    """Rebuild prefix hashes from the actual round/position boundaries, not offsets supplied by the host."""
    import boundary
    from delta import parse
    q=Progress(p,p)
    q.replay=True
    d=q.dst
    names={f.name for f in d.iterdir()}
    required={j['episode']+'.registration' for j in q.jobs}|sides(25)|{'events.jsonl','runtime.jsonl'}
    need(len(q.jobs)==25 and required<=names<=required|{k+'.jsonl' for k in CHANNELS},'stream inventory')
    for f in d.iterdir():_file(f)
    decisions=[]
    diagnoses=[]
    clock=[]
    with ExitStack() as stack:
        streams={k:stack.enter_context((d/(k+'.jsonl')).open('rb')) for k in TAPES if k+'.jsonl' in names}
        hashes={k:hashlib.sha256() for k in streams}
        for i in range(26):
            tail=i==25
            data={'events':b''.join(streams['events'].readline() for _ in range(4)) if tail else chunk(streams['events'],'kind','round_end'),
                  'runtime':b'' if tail else chunk(streams['runtime'],'channel','positions')}
            for row in parse(data['runtime']):
                k=row['channel']
                if k in CHANNELS:
                    need(k in streams,'missing channel '+k)
                    data.setdefault(k,bytearray()).extend(streams[k].readline())
            for k,f in streams.items():
                body=data.get(k,b'')
                hashes[k].update(body)
                q.files[k+'.jsonl']=f.tell(),hashes[k].hexdigest()
            q.pending=data
            if not tail:
                expect=dict(**q.prefix(),index=i,offer=pin(p/f'gate{i}.ready'),pid=manifest['pid'],
                            freeze=pin(p/'freeze.json'),beforeAck=True)
                need(encode(expect)==(p/f'prefix{i}.json').read_bytes(),'unsealed prefix')
            decisions,ev=boundary.review(p,manifest,min(25,i+1),tail,False,delta=q,prior=decisions)
            diagnoses.extend(q.diagnosis(ev,build,i))
            q.commit(decisions)
            if not i:clock.extend(q.pre)
            for e in ev:
                if e['kind'] in ('stage','load','loaded','binding','round_end'):clock.append(e)
            if i:
                ack=json.loads(data['events'].split(b'\n',1)[0])
                need(ack['kind']=='ack','missing release')
                clock.append(ack)
            del data,ev
        need(all(not f.read(1) for f in streams.values()),'unconsumed channel')
    summary=q.tail(d,q.jobs[0]['episode'],manifest['pid'],False)
    return decisions,diagnoses,clock,summary
