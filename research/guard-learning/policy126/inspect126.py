"""Read-only comparison. No runner, engine, model library or optimizer imports."""
import hashlib, json, math, os, sys
from pathlib import Path

ORDER = ['0A','0B','0S','1A','1B','2A','2B','3A','3B']
SOURCE = '802db1be3519a23a3bb55685fac15849d6e21d788dfd25fe706a5417f3a8133a'
ANSWER = '6210bfa32d77a4afd0ea8f3ae5c583a5441bd254584c08bb933ac0386e1fae8c'
R120 = '2144de58486c69fa686d48286649ef036d81af31a20af22b6f4bebdc74f3f74c'
R125 = 'b7b77224552a68e9bf29d312d6510755543dd2cffdff061adf4f0a7dd3e8fac2'
LIMIT = 2e-12
DOMAIN = 'synthetic-only/126'


def readonly(event,args):
    if event=='open':
        if args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
            raise PermissionError('write')
    if event.startswith(('socket.','subprocess.','ctypes.','os.exec','os.spawn','os.posix_spawn')) or event in (
        'os.system','os.fork','os.remove','os.mkdir','os.rename','os.rmdir','os.link','os.symlink','os.chmod'):
        raise PermissionError(event)


def require(ok,message):
    if not ok:
        raise ValueError(message)


def encode(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(o):
    return sha(encode(o))


def decode(b):
    value = json.loads(b)
    require(encode(value)==b,'non-canonical JSON')
    return value


def read(path,pin=None):
    b = path.read_bytes()
    require(pin is None or sha(b)==pin,'pin '+path.name)
    return decode(b)


def hashes(folder):
    return {str(p.relative_to(folder)):sha(p.read_bytes()) for p in sorted(folder.rglob('*')) if p.is_file()}


def draw(c):
    bits = hashlib.sha256(('sample/110/'+str(c)).encode()).digest()
    return ((int.from_bytes(bits[:7],'big')>>4)+.5)*2**-52


def exact(a,b,path):
    require(encode(a)==encode(b),path+' actual='+str(a)[:140]+' expected='+str(b)[:140])


def compare(a,b,errors,path,field=''):
    if type(b) is dict:
        require(type(a) is dict and set(a)==set(b),path+' keys')
        for k,v in b.items():
            compare(a[k],v,errors,path+'.'+k,k)
    elif type(b) is list:
        require(type(a) is list and len(a)==len(b),path+' length')
        for i,v in enumerate(b):
            compare(a[i],v,errors,path+'['+str(i)+']',field)
    elif field in ('probabilities','probability','signed','gradient','velocity','theta','scores'):
        require(type(a) in (float,int) and math.isfinite(a),path+' not finite')
        delta = abs(a-b)
        require(delta<=LIMIT,f'{path} actual={a} expected={b} diff={delta}')
        errors[field] = max(errors.get(field,0),delta)
    else:
        exact(a,b,path)


def sequence(trial,order):
    streams = trial['streams']
    pos = [0,0]
    for slot in order:
        yield streams[slot][pos[slot]]
        pos[slot] += 1
    require(pos==list(map(len,streams)),'incomplete order')


def check_batch(folder,trial,order,reference,offset):
    """Resolve every journal entry against one immutable ordered tape and the external vector."""
    actual = read(folder/'batch.json')
    errors = {}
    compare(actual,reference,errors,folder.name)
    log = iter(decode(b) for b in (folder/'journal.jsonl').read_bytes().splitlines(keepends=True))
    header = trial['header']
    exact(next(log),dict(kind='begin',data=header),'opening')
    calls,counts,ends,arrival,unissued = 0,[0,0],[],[],[]
    for e in sequence(trial,order):
        kind,i = e['kind'],e['slot']
        if kind!='new':
            exact(next(log),dict(kind=kind,data=e),'no draw '+kind)
            if kind=='end':
                ends.append(i)
            continue
        k = counts[i]
        c = header['start']+2*k+i
        t = digest([header,i,{n:v for n,v in e.items() if n not in ['issued','ticket','consumed']}])
        exact([e['k'],e['counter'],e['ticket'],e['consumed']],[k,c,t,True],'binding')
        exact(next(log),dict(kind='reserved',data=dict(slot=i,k=k,counter=c,ticket=t)),'reserve')
        row = next(log)
        response = row['data']['response']
        exact(row,dict(kind='consumed',data=dict(slot=i,ticket=t,response=response)),'response binding')
        ev = response['evaluation']
        calls += 1
        exact([response['counter'],response['draw'],response['number']],[c,draw(c),offset+calls],'C# ordinal')
        sample = actual['episodes'][i]['samples'][k]
        exact({z:ev[z] for z in ('greedy','index','probabilities','probability')},
              {z:sample[z] for z in ('greedy','index','probabilities','probability')},'actual C# choice')
        exact(sample['draw'],draw(c),'sample draw')
        a = ev['index']
        require((a==-1 if not e['rows'] else 0<=a<len(e['mask']) and e['mask'][a])
                and sample['target']==(0 if a<0 else e['legal'][a]),'legal action')
        if sum(e['mask'])>1 and e['issued'] is False:
            unissued.append(c)
        counts[i] += 1
        arrival.append(c)
    require(next(log,None) is None and sorted(ends)==[0,1],'journal suffix')
    b = header['start']
    boundary = b+2*max(counts)
    exact([actual['counts'],actual['next'],actual['used'],actual['skipped']],
          [counts,boundary,sorted(arrival),sorted(set(range(b,boundary))-set(arrival))],'retirement')
    return dict(calls=calls,endOrder=ends,arrival=arrival,unissuedMulti=unissued,
                errors=errors,canonical=digest(actual))


def check_child(folder,cp,reference):
    envelope = read(folder/'synthetic.json')
    n = envelope['checkpoint']
    actual = read(folder/'batch.json')
    exact(read(folder/'update-intent.json'),dict(parent=digest(cp),batch=digest(actual)),'optimizer binding')
    exact(envelope,dict(scope=DOMAIN,native=False,evaluation=False,authorized=False,
                        batch=digest(actual),checkpoint=n),'quarantine')
    # Verify each scalar identity against the external gradient, without running an update.
    g = reference['gradient']
    v = [math.fsum([a/2,b]) for a,b in zip(cp['velocity'],g)]
    w = [math.fsum([a,b*6/25]) for a,b in zip(cp['model']['theta'],v)]
    errors = {}
    expected_model = dict(cp['model'],theta=w,parent=cp['policy'],step=12)
    expected = dict(cp,model=expected_model,step=12,velocity=v,previous=digest(cp),cursor=247,
                    policy=digest(n['model']))
    compare(n,expected,errors,folder.name+'.checkpoint')
    require(len(v)==len(w)==64 and any(g) and any(cp['velocity']),'optimizer signal')
    return dict(checkpoint=digest(n),policy=n['policy'],envelope=digest(envelope),errors=errors)


def check_reload(raw,example):
    row = read(raw/'reload.json')
    nxt = read(raw/'0S/synthetic.json')['checkpoint']
    require(row['boot']['pid']!=read(raw/'parent.json')['pid'] and row['boot']['policy']==nxt['policy']
            and row['checkpoint']==digest(nxt) and row['domain']==DOMAIN and row['continuationOnly'] is True,
            'new process')
    w = nxt['model']['theta']
    def dot(u,v):
        return math.fsum(a*b for a,b in zip(u,v))
    def score(x):
        hidden = [math.tanh(dot(w[j:j+7],x+[1])) for j in range(0,56,7)]
        return dot(x,nxt['model']['base'])+dot(hidden,w[56:])
    scores = [score(x) for x in example['rows']]
    ids = [i for i,b in enumerate(example['mask']) if b]
    greedy = max(ids,key=scores.__getitem__)
    mass = [math.exp(x-scores[greedy]) if i in ids else 0. for i,x in enumerate(scores)]
    p = [x/math.fsum(mass) for x in mass]
    u = draw(247)
    index = next((i for i in ids if math.fsum(p[:i+1])>u),ids[-1])
    ev = dict(greedy=greedy,index=index,scores=scores,probabilities=p,probability=p[index])
    errors = {}
    compare(row['response'],dict(counter=247,draw=u,evaluation=ev,number=1),errors,'successor')
    return dict(pid=row['boot']['pid'],counter=247,index=index,probability=p[index],errors=errors)


def check(root,live):
    raw = root/'ledger/runs'
    source = root/'input'
    freeze = read(root/'freeze.json')
    a = read(source/'125-receipt.json',R125)
    p = read(source/'120-receipt.json',R120)
    cp = read(source/'state-11.json',p['checkpoint'])
    exact(read(source/'model-11.json',p['model']),cp['model'],'nested model')
    exact(a['parent'],dict(state=digest(cp),model=cp['policy']),'parent')
    exact([cp['seed'],cp['step'],cp['cursor'],cp['optimizer']],[110,11,229,
          dict(name='momentum-ascent/1',momentum=.5,rate=.24,outputOnly=2)],'frozen optimizer')
    tape = read(source/'inputs.json',SOURCE)
    exact(freeze['programs'],hashes(root/'code'),'source manifest')
    exact(freeze['inputs'],hashes(source),'inputs')
    exact(freeze['order'],ORDER,'order')
    exact(freeze['updateOnly'],ORDER[:3],'update whitelist')
    exact(read(root/'ledger/claim.json'),dict(freeze=digest(freeze),scope=DOMAIN,inputs=freeze['inputs']),'claim')
    checks = read(root/'checks.json',freeze['checks'])
    require(checks['lockedReopen'] and checks['cases']==21 and checks['updates']==0,'checks')
    smoke = read(root/'smoke.json',freeze['smoke'])
    require(smoke['pendingRejected'] and len(smoke['firstDifferences'])==3 and smoke['cases']==5,'smoke')
    def await_item(name,phase):
        if live:
            exact(sys.stdin.readline(),name+' '+phase+'\n','gate order')
    def accept():
        if live:
            print('OK',flush=True)
    batches,children,done,counts,canonical = {},{},0,{},{}
    refs = None
    for name in ORDER:
        await_item(name,'batch')
        folder = raw/name
        require((folder/'batch.json').is_file(),name+' not closed')
        if refs is None:
            refs = read(root/'oracle/vectors.json',ANSWER)['batches']
        j = int(name[0])
        trial = tape['trials'][j]
        if name[1]=='S':
            order = [i for i,s in enumerate(trial['streams']) for _ in s]
        else:
            order = tape['orders'][j]['AB'.index(name[1])]
        stats = check_batch(folder,trial,order,refs[j],done)
        done += stats['calls']
        exact(stats['canonical'],canonical.setdefault(j,stats['canonical']),'arrival-dependent result')
        batches[name] = stats
        counts[name] = stats['calls']
        if name not in ORDER[:3]:
            require(not any((folder/f).exists() for f in ('synthetic.json','update-intent.json')),'extra update')
        accept()
        if name in ORDER[:3]:
            await_item(name,'child')
            children[name] = check_child(folder,cp,refs[j])
            exact(children[name]['envelope'],children['0A']['envelope'],'order-dependent child')
            accept()
    await_item('0S','reload')
    reload = check_reload(raw,tape['trials'][0]['streams'][0][0])
    boot = read(raw/'parent.json')
    require(boot['policy']==cp['policy'] and done==51 and len(children)==3,'counts')
    boundaries = [refs[0]['start']]+[item['next'] for item in refs]
    exact(boundaries,[229,247,253,253,257],'boundaries')
    exact([x['start'] for x in refs],boundaries[:-1],'continuity')
    holes = [v for item in refs for v in item['skipped']]
    require(len(set(holes))==9 and not set(holes).intersection(v for item in refs for v in item['used']),'reuse')
    accept()
    if live:
        return
    result = read(root/'result.json')
    exact(result,dict(freeze=digest(freeze),scope=DOMAIN,authorized=False,files=hashes(root/'ledger'),
                      stats=dict(cursors=dict(A=257,B=257,S=247),parentForwards=done,childForwards=1,updates=3)),
          'atomic manifest')
    first,cached = [read(root/name) for name in ('first.json','reentry.json')]
    require(first['pid']!=cached['pid'],'process reentry')
    for entry,reuse in ((first,False),(cached,True)):
        exact(entry,dict(pid=entry['pid'],cached=reuse,result=digest(result),forwards=0 if reuse else 52,
                         updates=0 if reuse else 3),'entry')
    return dict(schema='dual-return/126',status='PASS',scope=DOMAIN,trainingAuthorization=False,
                realUpdates=0,realCursorWrites=0,freeze=digest(freeze),result=digest(result),oracle=ANSWER,
                parent=a['parent'],boundaries=boundaries,holes=holes,perOrder=[dict(counts=x['counts'],
                status=x['status'],used=x['used']) for x in refs],runs=batches,children=children,boot=boot,
                reload=reload,reentry=cached,checks=checks['cases']+smoke['cases'],parentRequests=done,syntheticUpdates=3,
                tolerance=LIMIT)


if __name__=='__main__':
    sys.addaudithook(readonly)
    mode,path = sys.argv[1:]
    require(mode in ('gate','verify'),'mode')
    receipt = check(Path(path).resolve(),mode=='gate')
    if receipt is not None:
        sys.stdout.buffer.write(encode(receipt))
