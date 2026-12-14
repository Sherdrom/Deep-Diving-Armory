"""One locked update. This process never extends sys.path and imports no archive modules."""
from pathlib import Path
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import traceback

SELF = Path(__file__).resolve()
ROOT = SELF.parents[1]
CODE = SELF.parent
NAMES = ('pair_tx.py','read_pair.py','recheck.py')
OPT = dict(name='momentum-ascent/1',rate=.24,momentum=.5,outputOnly=2)


def need(ok,tag):
    if not ok:
        raise ValueError(tag)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def enc(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def h(x):
    return sha(enc(x))


def read(name):
    p = ROOT/(name+'.json')
    need(p.is_file() and not p.is_symlink(),'missing '+name)
    raw = p.read_bytes()
    x = json.loads(raw)
    need(enc(x)==raw,'canonical '+name)
    return x


def store(p,obj):
    raw = enc(obj)
    with p.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(p.parent,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(name,obj):
    store(ROOT/(name+'.json'),obj)


def fault(stage,exc):
    # Preserve the first error even when the output volume or incident sink fails.
    info = dict(stage=stage,type=type(exc).__name__,errno=getattr(exc,'errno',None),
                message=str(exc).replace(str(ROOT),'<root>')[:320],
                frames=[[Path(fr.filename).name,fr.lineno,fr.name] for fr in traceback.extract_tb(exc.__traceback__)[-5:]])
    try:
        write('STOP',info)
    except Exception as err:
        info['secondary']=type(err).__name__
    sys.stderr.buffer.write(enc(info))


def sources():
    need(CODE.name=='code' and SELF.name=='pair_tx.py' and write.__code__.co_filename==str(SELF)
         and 'step' not in sys.modules and 'protocol' not in sys.modules
         and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode, 'writer origin')
    out = {}
    for f in NAMES:
        p = CODE/f
        need(p.is_file() and not p.is_symlink() and p.resolve().parent==CODE,'source path')
        out['code/'+f]=sha(p.read_bytes())
    return out


def lock_for(req):
    state = req['scope']['parent']['state']
    need(len(state)==64 and all(c in '0123456789abcdef' for c in state),'parent hash')
    if req['domain']=='native':
        return Path('/private/tmp')/('dda-pair-update-'+state)
    need(req['domain']=='fixture' and req['scope']['batch'].startswith('fixture-'),'cross domain')
    return ROOT/('test-lock-'+state)


def check_scope(r):
    s,g = r['scope'],r['grant']
    need(g['limit']==1 and g['binding']==s['pins']['bindings'] and g['batch']==s['batch']
         and g['start']==s['start'] and g['step']==s['step']+1 and s['step']>=2
         and len(s['games'])==2 and len(set(s['games']+[s['batch']]))==3,'scope')
    if r['domain']=='native':
        need(s['schema']=='pair-intake-spec/1' and g['kind'].startswith('one-update/')
             and not s['batch'].startswith('fixture-') and len(set(s['records']))==2,'native only')
    else:
        need(g['kind']=='fixture-only' and 'fixtureData' in r, 'synthetic only')


def job(module,*args):
    t = time.perf_counter_ns()
    need(module in NAMES,'script')
    p = subprocess.run([sys.executable,'-I','-B','-S',str(CODE/module),*args],
                       cwd=ROOT,capture_output=True,timeout=120)
    if p.returncode:
        tail = p.stderr.decode(errors='replace').strip().splitlines()
        raise RuntimeError(module+': '+(tail[-1][-260:] if tail else 'no result'))
    result = json.loads(p.stdout)
    need(enc(result)==p.stdout,'canonical response')
    return result,(time.perf_counter_ns()-t)/1e9


def seal(pin):
    files = sources()
    req = read('request')
    need(h(req)==pin, 'external request pin')
    check_scope(req)
    need(not lock_for(req).exists() and not (ROOT/'STOP.json').exists(),'occupied')
    if req['domain']=='native':
        need(set(x.name for x in ROOT.iterdir())=={'request.json','code','fixtures.json'},'fresh transaction')
        need(read('fixtures')['passed'] and read('fixtures')['files']==files,'fixture source')
        files['fixtures.json']=h(read('fixtures'))
    design = dict(schema='pair-transaction/132',origin=str(ROOT),request=pin,files=files,
                  source='isolated-reader-process',tolerance=2e-12)
    write('design',design)
    return dict(design=h(design))


def verify_seal(pin):
    d = read('design')
    need(h(d)==pin and d['origin']==str(ROOT),'wrong design or output')
    req = read('request')
    need(h(req)==d['request'],'request changed')
    check_scope(req)
    expected = sources()
    if req['domain']=='native':
        expected['fixtures.json']=h(read('fixtures'))
    need(expected==d['files'],'dependency origin')
    need(not (ROOT/'STOP.json').exists(),'stopped')
    return req


def claim_for(req,pin):
    it = read('intent')
    proof = read('optimizer-proof')
    cp,ind,exp = read('parent'),read('independent'),read('expected')
    s,g = req['scope'],req['grant']
    full,b = proof['full'],proof['binding']
    need(h(it)==h(dict(design=pin,request=h(req),audit=h(ind),proof=h(proof),expected=h(exp),
                       gradient=h(full['gradient']),state=h(cp),grant=g['binding'])), 'intent mismatch')
    need(h(cp)==b['anchor']==s['parent']['state'] and h(cp['model'])==cp['policy']==b['policy']==s['parent']['model']
         and cp['optimizer']==OPT and cp['seed']==110 and cp['step']==s['step']
         and cp['cursor']==g['start']==full['start'] and full['denominator']==len(proof['perEpisode'])==2
         and full['next']==g['end']==exp['cursor'] and b['grant']==g['binding']
         and b['independent']==h(ind) and b['games']==s['games'] and b['records']==s['records']
         and b['source']==req['domain'] and b['batch']==g['batch']
         and full['feedback'] in ('SIGNAL','SKIP') and len(full['gradient'])==64
         and all(math.isfinite(x) for x in full['gradient']), 'admission')
    if req['domain']=='native':
        need(req['capture'][1]==b['archive'] and cp['schema']=='six-checkpoint/1'
             and all(b[k]==v for k,v in s['pins'].items()) and ind['eligibility'] is True,'native binding')
    else:
        need(cp['schema']=='fixture-checkpoint/132' and cp['model']['schema']=='fixture-model/132','fixture parent')
    return dict(domain=req['domain'],batch=s['batch'],binding=b,intent=h(it),design=pin)


def replay(req,pin):
    lock = lock_for(req)
    need(lock.is_file() and not lock.is_symlink() and (ROOT/'claim.json').is_file()
         and (ROOT/'spent.json').is_file(), 'partial commitment')
    identity = claim_for(req,pin)
    need(lock.read_bytes()==enc(identity) and read('claim')==identity,'different claim')
    spent = read('spent')
    need(spent['claim']==h(identity) and spent['activeAuthorization'] is False,'spent mismatch')
    for name,hash_ in spent['outputs'].items():
        need(h(read(name))==hash_,'cached output mismatch')
    return dict(cached=h(spent),updates=0,consumed=0,forwards=0)


def worker(req,pin,token):
    # The exact lock is a one-way commit, including an interrupted write.
    lock = lock_for(req)
    claim = claim_for(req,pin)
    need(h(claim)==token,'unbound intent')
    need(not lock.exists() and not (ROOT/'claim.json').exists(),'occupied')
    cp,exp = read('parent'),read('expected')
    proof = read('optimizer-proof')
    full = proof['full']
    n = exp['step']
    need(not any((ROOT/(f+'.json')).exists() for f in ('spent','update-start','receipt',
             'state-'+str(n),'model-'+str(n))), 'existing output')
    store(lock,claim)
    write('claim',claim)
    write('update-start',dict(claim=h(claim),gradient=h(full['gradient']),feedback=full['feedback']))
    begin = time.perf_counter_ns()
    if full['feedback']=='SIGNAL':
        opt = cp['optimizer']
        v = [opt['momentum']*u+x for u,x in zip(cp['velocity'],full['gradient'])]
        theta = [w+opt['rate']*m for w,m in zip(cp['model']['theta'],v)]
        model = dict(cp['model'],theta=theta,parent=cp['policy'],step=cp['step']+1)
        child = dict(cp,step=model['step'],policy=h(model),model=model,velocity=v,previous=h(cp),cursor=full['next'])
        updates = 1
    else:
        need(not any(full['gradient']),'false skip')
        model,child,updates = cp['model'],dict(cp,cursor=full['next']),0
    elapsed = time.perf_counter_ns()-begin
    need(h(model)==exp['model'] and h(child)==exp['state'] and model['step']==n
         and model['theta']==exp['theta'] and child['velocity']==exp['velocity'],'locked arithmetic')
    outputs = {}
    for name,obj in (('model',model),('state',child)):
        tag = name+'-'+str(n)
        write(tag,obj)
        outputs[tag]=h(obj)
    spent = dict(claim=h(claim),domain=req['domain'],model=h(model),checkpoint=h(child),
                 consumed=len(proof['terms']),cursor=child['cursor'],updates=updates,outputs=outputs,
                 activeAuthorization=False,optimizerNs=elapsed,throughWriteNs=time.perf_counter_ns()-begin)
    write('spent',spent)
    return spent


def run(req,pin):
    global stage
    if lock_for(req).exists() or (ROOT/'claim.json').exists():
        stage = 'reentry'
        return replay(req,pin)
    need(not any((ROOT/(k+'.json')).exists() for k in ('parent','intent','spent','receipt','optimizer-proof')),
         'not fresh')
    start = time.perf_counter()
    stage = 'decode'
    if req['domain']=='native':
        data, decode_seconds = job('read_pair.py',str(ROOT/'request.json'))
    else:
        data, decode_seconds = req['fixtureData'],0.
    stage = 'write-independent'
    write('independent',data['independent'])
    write('parent',data['parent'])
    proof = data['proof']
    write('optimizer-proof',proof)
    stage = 'expectation'
    exp, witness_seconds = job('recheck.py','expected')
    write('expected',exp)
    write('intent',dict(design=pin,request=h(req),audit=h(data['independent']),proof=h(proof),expected=h(exp),
                        gradient=h(proof['full']['gradient']),state=h(data['parent']),grant=req['grant']['binding']))
    identity = claim_for(req,pin)
    stage = 'worker'
    spent, worker_seconds = job('pair_tx.py','worker',pin,h(identity))
    need(spent==read('spent') and spent['updates']==int(proof['full']['feedback']=='SIGNAL'),'worker result')
    stage = 'reload'
    reload, reload_seconds = job('recheck.py','reload')
    need(reload['state']==spent['checkpoint'] and reload['model']==spent['model'],'reload mismatch')
    write('reload',reload)
    stage = 'reentry'
    def files():
        return {p.name:sha(p.read_bytes()) for p in ROOT.glob('*.json')}
    before = files()
    rerun, repeat_seconds = job('pair_tx.py','repeat',pin)
    need(rerun==dict(cached=h(spent),updates=0,consumed=0,forwards=0) and files()==before
         and lock_for(req).read_bytes()==enc(identity),'reentry changed state')
    write('reentry',rerun)
    stage = 'receipt'
    s,stats,ind = req['scope'],proof['perEpisode'],data['independent']
    timing = dict(decoder=decode_seconds,witness=witness_seconds,worker=worker_seconds,
                  optimizerNs=spent['optimizerNs'],reload=reload_seconds,reentry=repeat_seconds,
                  transaction=time.perf_counter()-start)
    receipt = dict(schema='striped-update/132',domain=req['domain'],status='PASS' if spent['updates'] else 'SKIP',
                   design=pin,batch=s['batch'],games=s['games'],records=s['records'],grant=req['grant']['binding'],
                   parent=s['parent']['model'],previous=s['parent']['state'],seed=110,step=exp['step'],
                   model=spent['model'],checkpoint=spent['checkpoint'],start=s['start'],cursor=spent['cursor'],
                   draws=spent['consumed'],retired=ind['retirement']['skipped'],denominator=2,
                   proof=h(proof),gradient=exp['gradient'],updates=spent['updates'],reentryUpdates=0,
                   activeAuthorization=False,stats=[{k:v for k,v in u.items() if k!='signed'} for u in stats],
                   timings=timing,reload=reload,files=files(),promotion=False,starts=0)
    if req['domain']=='native':
        receipt.update(source=req['capture'][1],priorReceipt=s['parent']['receipt'],sourceReceipt=s['pins']['receipt'],
                       plan=s['pins']['plan'],freeze=s['pins']['freeze'],signed=s['pins']['signed'])
    write('receipt',receipt)
    return dict(receipt=h(receipt),step=exp['step'],updates=spent['updates'])


if __name__=='__main__':
    action,pin,*args = sys.argv[1:]
    stage = 'check-seal'
    try:
        if action=='seal':
            result = seal(pin)
        else:
            r = verify_seal(pin)
            if action=='run' and not args:
                result = run(r,pin)
            elif action=='worker' and len(args)==1:
                stage = 'worker'
                result = worker(r,pin,args[0])
            elif action=='repeat' and not args:
                result = replay(r,pin)
            else:
                raise ValueError('unknown command')
    except Exception as error:
        if action in ('run','worker') and not (ROOT/'receipt.json').exists() and stage!='reentry':
            fault(stage,error)
        else:
            sys.stderr.buffer.write(enc(dict(stage=stage,type=type(error).__name__,message=str(error)[:240])))
        sys.exit(1)
    sys.stdout.buffer.write(enc(result))
