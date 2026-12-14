"""Offline orchestration for one externally pinned 129 collection and one 132-V transaction."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from zipfile import ZipFile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from sealed_zip import files, bundle, tree
import archive_cases

SOURCES=('series.py','window.json','README.md','batch.sh','verify_bundle.sh','skip.py',
         'sealed_zip.py','archive_cases.py','review.py')
READER = HERE.parent/'validation132'
ENGINE = HERE.parent/'probe129'
LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
SUB = LIB.relative_to(Path.home())
TEMP = Path('/private/tmp')
TOOL = ('native-pair-proof-132V-LxyW8Sib.zip','85a1b66ff53161fca09b48b22557d2ec6d8faaccd3f0c02de0202f46eff7bd91')
BASE = ('native-pair-130V-S062jZVa.zip','5542fe87a1b332307788e0b0a2ad7bb7ef721c6bf0bd34c171ca154804d9bff5')
RAW = ('probe131-pass-20261215-z3hl53ld.zip','6a36fc6bffbd6486d2416053c8214c54db0538cf947aa5a4244a4d533cc7d402')
TOOLS = ('pair_tx.py','read_pair.py','recheck.py','tests.py','continuation.py')
PY = [sys.executable,'-I','-B','-S']
PHASE = 'initial'


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def enc(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def key(o):
    return sha(enc(o))


def pin(p):
    need(p.is_file() and not p.is_symlink(),'missing or linked '+p.name)
    return sha(p.read_bytes())


def doc(p):
    return json.loads(p.read_bytes())


def put(p,obj):
    with p.open('xb') as f:
        f.write(obj if type(obj)==bytes else enc(obj))
        f.flush()
        os.fsync(f.fileno())


def checked(p,expected):
    need(pin(p)==expected,'digest '+p.name)
    return p


def call(cmd,cwd,home=None,stdin=None):
    env = dict(os.environ)
    if home:
        env['HOME'] = str(home)
    t = time.perf_counter()
    p = subprocess.run(list(map(str,cmd)),input=stdin,capture_output=True,cwd=cwd,env=env,timeout=180)
    if p.returncode:
        message = p.stderr.decode(errors='replace').replace(str(Path.home()),'<HOME>')
        raise RuntimeError(str(cmd[1:4]),p.returncode,message[-1100:])
    return p.stdout,time.perf_counter()-t


def copy_sources(dest):
    for f in SOURCES:
        shutil.copyfile(HERE/f,dest/f)


def unpack_compare(path, digest, dest, kind, reference):
    output,seconds=call(PY+[HERE/'sealed_zip.py',path,digest,dest,kind],dest.parent)
    expected=files(reference) if kind=='tree' else reference
    actual=files(dest/'evidence' if kind=='tree' else dest)
    need(int(output)==len(expected) and set(expected)==set(actual)
         and all(pin(p)==pin(actual[name]) for name,p in expected.items()),'detached bytes')
    return dict(members=int(output),seconds=seconds)


def approved(pin_value):
    c = doc(checked(HERE/'window.json',pin_value))
    need(c['schema']=='training-window/1' and c['limit']==1 and c['seed']==110 and
         c['update']=='both-accepted-clean-sealed-and-recomputed-only' and c['algorithm']=='132-V','approval scope')
    q = checked(LIB/'probe129-reviews'/(c['review']+'.json'),c['review'])
    r = doc(q)
    a = doc(checked(LIB/'probe129-approvals'/q.name,c['approval']))
    need(c['plan']==r['plan']==a['plan'] and c['permit']==r['permit']==a['permit'] and
         a['review']==c['review'] and c['code']==a['code']==key(r['code']) and a['engineStarts']==2 and
         a['training'] is False and not a['retries'] and a['scope']=='native','capture gate')
    need(r['request']['scope']=='native' and r['request']['batch']==c['batch'] and
         r['request']['episodes']==c['games'] and len(set(c['games']))==2,'batch keys')
    need(sorted(r['code'])==['bridge.py','resume.py','runtime.py','stripe.cs'],'129 files')
    for k,v in r['code'].items():
        checked(ENGINE/k,v)
    last = r['hops'][-1]['update']
    need((last['policy'],last['state'],last['step'],last['seed'],last['next'],last['updates'])==
         (c['model'],c['state'],c['step'],110,c['start'],1),'parent edge')
    with ZipFile(checked(LIB/TOOL[0],TOOL[1])) as z:
        for k in TOOLS+('verify.sh',):
            name='evidence/'+('code/' if k.endswith('.py') else '')+k
            need((READER/k).read_bytes()==z.read(name),'132 source '+k)
    return c,r,q


def parent(r):
    u = r['request']['pairs'][-1]['update']
    ref = dict(name=u['file'],root=str(Path(u['paths']['state']).parent),zip=u['sha256'],
               **r['hops'][-1]['memberHashes'])
    need(ref['root']!='.' and Path(ref['name']).name==ref['name'],'parent archive path')
    with ZipFile(checked(LIB/ref['name'],ref['zip'])) as z:
        for k,f in u['paths'].items():
            need(sha(z.read(f))==ref[k],'parent member '+k)
    return ref


def local_library(home,refs):
    # Only read-only admission processes use this view. Engine and capture approval use the real store.
    folder = home/SUB
    folder.mkdir(parents=True)
    for path,checksum in refs:
        p = folder/path.name
        if not p.exists():
            shutil.copyfile(checked(path,checksum),p)
        checked(p,checksum)
    return folder


def report_scope(e,c,r):
    p = doc(e/'native/plan.json')
    pins = {k:pin(e/'native'/(k+'.json')) for k in
            ('approval','plan','permit','freeze','bindings','signed','receipt')}
    need(all(c[k]==pins[k] for k in ('approval','plan','permit')) and
         p['step']==c['step'] and p['state']==c['state'] and p['model']==c['model'] and
         p['batch']==c['batch'] and c['review']==pin(e/'source/review.json'),'source plan')
    return dict(schema='pair-intake-spec/1',batch=c['batch'],step=c['step'],start=c['start'],
                games=c['games'],parent=parent(r),review=c['review'],pins=pins,
                records=[pin(e/'native'/k/'episode.json') for k in ('P1','P2')])


def lock_checks(c,p,taken):
    paths = [TEMP/('dda-striped-'+kind+'-'+key(v)) for kind,v in
             [('parent',c['state']),('batch',c['batch'])]+[('slot',g) for g in c['games']]]
    paths.append(TEMP/('dda-pair-spent-'+c['permit']))
    if not taken:
        need(not any(os.path.lexists(f) for f in paths),'spent capture')
        return {}
    claim = dict(plan=c['plan'],batch=c['batch'],state=c['state'],jobs=list(map(key,p['jobs'])))
    need(all(pin(f)==key(claim) for f in paths[:-1]) and doc(paths[-1])['plan']==c['plan'],
         'five capture locks')
    return {x.name:pin(x) for x in paths}


def update_lock(c):
    return TEMP/('dda-pair-update-'+c['state'])


def ready(out,c,r,e):
    need(pin(e/'source/review.json')==c['review'] and pin(e/'chain/state.json')==c['state']
         and pin(e/'chain/model.json')==c['model'],'parent installed')
    p = doc(checked(e/'native/plan.json',c['plan']))
    need(p['cursor']==c['start'] and p['seed']==110 and p['step']==c['step'] and p['delayMs']==4000
         and p['scope']=='native' and p['development'] and p['training']==[] and p['batch']==c['batch']
         and p['lineage']==r['lineage']==pin(e/'chain/lineage.json'),'dispatch')
    need([job['episode'] for job in p['jobs']]==c['games'] and all(
        job['stream']==dict(seed=110,slot=i,start=c['start'],stride=2) and job['arm']=='L'
        and job['opening']=='dda-duty-27255' for i,job in enumerate(p['jobs'])),'stripe')
    need(not os.path.lexists(update_lock(c)),'parent update occupied')
    return p


def clean(e,w):
    root = None
    result = []
    for i in ('P1','P2'):
        d = e/'native'/i
        u,f,m = [doc(d/(k+'.json')) for k in ('receipt','finish','watch')]
        if root is None:
            root = f['baseline']
        need(f['baseline']==root and root['trust']==m['trust'] and f['absent']['procErrno']==3
             and m['gone'] is m['deleted'] is f['deleted'] is u['activeTablesEmpty'] is True
             and m['exit']==0 and not m['fault'] and m['pid']==m['waitPid']==f['pid']==u['pid']
             and u['episodes'][0]['clearedTables'] and not os.path.lexists(w/i),'cleanup '+i)
        result.append(dict(slot=i,pid=m['pid'],exited=m['exit'],absent=True,deleted=True,baseline=key(root),
                           finish=pin(d/'finish.json'),watch=pin(d/'watch.json')))
    need(result[0]['pid']!=result[1]['pid'],'shared process')
    return result


def original(e):
    for args,f in [(['dry'],'dry/receipt.json'),(['native','P1'],'native/P1/receipt.json'),
                   (['native','P2'],'native/P2/receipt.json'),(['native'],'native/receipt.json')]:
        payload,_ = call(PY+[e/'source/check128.py',*args],e)
        need(payload==(e/f).read_bytes(),'original '+f)


def reader_files(e):
    with ZipFile(checked(LIB/RAW[0],RAW[1])) as z:
        for name in ('audit/records.py','verify.sh'):
            put(e/name,z.read('evidence/'+name))


def request(scope,path,expected,gradient=None):
    s = scope
    if gradient is not None:
        expected=dict(expected,gradient=gradient)
    cts = expected['counts']
    grant = dict(kind='one-update/'+s['batch'],limit=1,batch=s['batch'],step=s['step']+1,
                 start=s['start'],end=s['start']+2*max(cts),binding=s['pins']['bindings'])
    return dict(schema='verified-pair-request/1',domain='native',scope=s,grant=grant,
                capture=[path.name,pin(path)],expected=expected)


def facts(a):
    return dict(counts=a['counts'],multi=[x['multi'] for x in a['slots']],
                candidates=[x['candidates'] for x in a['slots']],ticks=[x['ticks'] for x in a['slots']],
                rewards=[x['reward'] for x in a['slots']],censored=[v['counter'] for x in a['slots']
                for v in x['terms'] if v['outcome']=='censored'])


def stage_tx(t):
    (t/'code').mkdir(parents=True)
    for k in TOOLS:
        shutil.copyfile(READER/k,t/'code'/k)


def four(t,name):
    rc = doc(t/'receipt.json')
    need(rc['updates']==1 and rc['status']=='PASS' and rc['reentryUpdates']==0,'no edge')
    paths = dict(model='model-'+str(rc['step'])+'.json',state='state-'+str(rc['step'])+'.json',
                 receipt='receipt.json',proof='optimizer-proof.json')
    z = t/(name+'.zip')
    need(not (t/name).exists() and not z.exists(),'archive collision')
    (t/name).mkdir()
    members = {}
    for k,f in paths.items():
        dst = t/name/f
        shutil.copyfile(t/f,dst)
        members[name+'/'+f] = dst
    result = bundle(z,members)
    return dict(file=z.name,sha256=result,paths={k:name+'/'+f for k,f in paths.items()})


def readback(t,home,req):
    put(t/'request.json',req)
    data,_ = call(PY+['code/read_pair.py','request.json'],t,home)
    prediction,_ = call(PY+['code/recheck.py','preflight'],t,home,data)
    return json.loads(data),json.loads(prediction)


def fixtures(out,c,r):
    # Run the original synthetic CLI regressions with throwaway locks and a contrast
    # against the previous signed pair in read-only mode, never a native update.
    import tempfile
    with tempfile.TemporaryDirectory(dir=out) as temp:
        tmp = Path(temp)
        home = tmp/'home'
        local_library(home,[(LIB/f,h) for f,h in (BASE,RAW)])
        t=tmp/'input'
        stage_tx(t)
        cases,_ = call(PY+['code/tests.py'],t,home)
        need(json.loads(cases)['passed'],'transaction fixtures')
        ref = tmp/'reference'
        with ZipFile(checked(LIB/RAW[0],RAW[1])) as z:
            for m in z.namelist():
                need('..' not in Path(m).parts and not Path(m).is_absolute(),'member')
            z.extractall(ref)
        e = ref/'evidence'
        original(e)
        clean(e,ref)
        a = doc(e/'audit/result.json')
        s = doc(e/'audit/scope.json')
        sample = dict(s,state=s['parent']['state'],model=s['parent']['model'])
        sample.update(s['pins'])
        scope = report_scope(e,sample,doc(e/'source/review.json'))
        need(scope==s,'scope template')
        audit,_ = call(PY+['audit/records.py','.','audit/scope.json'],e,home)
        need(audit==enc(a),'isolated audit')
        data,expected = readback(t,home,request(s,LIB/RAW[0],facts(a)))
        need(data['independent']['audit']==key(a) and expected['gradient']==
             '091db5e909745f2efaf47e2200891b6fc6eb3ba32b58206f01639f199b24c0a8'
             and expected['step']==13 and expected['next']==359,'preflight arithmetic')
        # Verify the new bundle writer with existing final bytes. No optimizer.
        with ZipFile(checked(LIB/TOOL[0],TOOL[1])) as z:
            for f in ['receipt','model-13','state-13','optimizer-proof']:
                put(tmp/(f+'.json'),z.read('evidence/'+f+'.json'))
        edge=four(tmp,'private-packaging-check')
        need(len(edge['paths'])==4,'member layout')
        put(out/'fixtures.json',cases)
        put(out/'compatibility.json',dict(oldReadOnly=RAW[1],gradient=expected['gradient'],
            mixedLength=True,oldUpdates=0,packaging=True,cases=len(json.loads(cases)['cases']),
            futureParent=parent(r),currentPlan=c['plan']))


def write_capture(out,c,r,w,tag):
    global PHASE
    e=w/'evidence'
    PHASE='signed-readback'
    p=ready(out,c,r,e)
    locks=lock_checks(c,p,True)
    need(pin(e/'native/spent.json')==locks['dda-pair-spent-'+c['permit']],'spend')
    cleanup=clean(e,w)
    original(e)
    scope = report_scope(e,c,r)
    cap = out/'evidence'
    shutil.copytree(e,cap,symlinks=True)
    need(not any(f.is_symlink() for f in cap.rglob('*')),'capture links')
    (cap/'audit').mkdir()
    reader_files(cap)
    put(cap/'audit/scope.json',scope)
    put(cap/'audit/locks.json',locks)
    put(cap/'audit/cleanup.json',cleanup)
    put(cap/'audit/window.json',c)
    put(cap/'receipt.json',(cap/'native/receipt.json').read_bytes())
    PHASE='independent-streams'
    result,cost=call(PY+['audit/records.py','.','audit/scope.json'],cap)
    put(cap/'audit/result.json',result)
    put(cap/'audit/seconds.json',cost)
    name = out/('probe'+str(c['round'])+'-pass-'+tag+'.zip')
    PHASE='capture-freeze'
    at=time.perf_counter()
    seal=tree(name,cap)
    pack_seconds=time.perf_counter()-at
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        dest=Path(tmp)/'capture'
        extraction=unpack_compare(name,seal,dest,'tree',cap)
        receipt,seconds=call(['sh','verify.sh'],dest/'evidence')
    need(sha(receipt)==scope['pins']['receipt'],'original vs packaged')
    put(out/'sealed-capture.json',dict(name=name.name,sha256=pin(name),scope=scope,
            cleanup=cleanup,locks=locks,streamSeconds=cost,verifySeconds=seconds,
            packaging=pack_seconds,extraction=extraction))
    return scope,name,json.loads(result)


def fit(out,c,r,scope,capture,a,tag):
    global PHASE
    PHASE='sealed-pair-recheck'
    parent_ref=scope['parent']
    inputs=[(LIB/f,h) for f,h in (BASE,RAW,(parent_ref['name'],parent_ref['zip']))]
    home=out/'admission-home'
    local_library(home,inputs+[(capture,pin(capture))])
    pre=out/'preflight'
    stage_tx(pre)
    req=request(scope,capture,facts(a))
    data,pred=readback(pre,home,req)
    need(data['independent']['audit']==key(a) and pred['next']==a['next']
         and pred['gradient']==key(data['proof']['full']['gradient']),'precommit')
    need(scope['pins']['plan']==c['plan'] and c['step']==scope['step'] and c['state']==key(data['parent'])
         and c['batch']==scope['batch'] and c['games']==scope['games'] and
         c['start']==req['grant']['start'] and c['limit']==1,'conditional grant')
    req=request(scope,capture,facts(a),pred['gradient'])
    tx=out/'transaction'
    stage_tx(tx)
    put(tx/'request.json',req)
    put(tx/'fixtures.json',(out/'fixtures.json').read_bytes())
    PHASE='policy-seal'
    need(not os.path.lexists(update_lock(c)),'parent occupied')
    seal,_=call(PY+['code/pair_tx.py','seal',key(req)],tx,home)
    digest=json.loads(seal)['design']
    need(pin(tx/'design.json')==digest,'transaction identity')
    locks=doc(out/'sealed-capture.json')['locks']
    need(all(pin(TEMP/k)==v for k,v in locks.items()) and
         pin(capture)==doc(out/'sealed-capture.json')['sha256'],'capture drift')
    put(out/'admission.json',dict(window=key(c),record=pin(out/'sealed-capture.json'),scope=key(scope),
            request=key(req),preflight=pred,gradient=pred['gradient'],design=digest,raw=scope['pins'],
            lockNames=locks,prior=parent_ref,episodes=scope['records'],updatesAtMost=1))
    PHASE='single-update'
    answer,elapsed=call(PY+['code/pair_tx.py','run',digest],tx,home)
    rc=doc(tx/'receipt.json')
    need(json.loads(answer)['receipt']==key(rc) and pin(tx/'expected.json')==pred['expected']
         and rc['grant']==scope['pins']['bindings'] and rc['gradient']==pred['gradient']
         and rc['source']==pin(capture) and rc['reentryUpdates']==0 and rc['cursor']==a['next']
         and rc['updates']==int(any(u['multi'] for u in a['slots'])),'step output')
    need(pin(update_lock(c))==pin(tx/'claim.json') and all(pin(TEMP/k)==v for k,v in locks.items()),'locks')
    put(out/'consumed.json',dict(claim=pin(tx/'claim.json'),receipt=key(rc),stepWall=elapsed,
                                 counters=a['used'],retired=a['skipped'],remainingAuthorization=0))
    return tx,home,rc


def export(out,c,r,tx,home,rc,tag):
    global PHASE
    PHASE='resumption-edge'
    name='native-pair-'+str(c['round'])+'V-'+tag
    e=out/'evidence'
    for k in ('source/bridge.py','policy110/head.py','probe109/policy.json'):
        dst=tx/'deps'/k
        dst.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(e/k,dst)
    if rc['updates']==1:
        desc=four(tx,name)
        shutil.copyfile(tx/desc['file'],out/desc['file'])
        checked(out/desc['file'],desc['sha256'])
        cap=doc(out/'sealed-capture.json')
        pair=dict(capture=dict(file=cap['name'],sha256=cap['sha256'],path='evidence/native'),update=desc)
        put(tx/'pair.json',pair)
        put(tx/'pairs.json',r['request']['pairs']+[pair])
        edge,_=call(PY+['code/continuation.py'],tx,home)
        put(tx/'hop.json',edge)
        need(json.loads(edge)['update']['state']==rc['checkpoint'],'edge')
        shutil.copyfile(READER/'verify.sh',tx/'verify.sh')
    else:
        need(rc['status']=='SKIP' and rc['step']==c['step'],'not a skipped batch')
        desc=None
    PHASE='evidence'
    return desc


def prep(out,w,c,r,q):
    global PHASE
    start=time.time()
    put(out/'begin.json',dict(start=start,work=str(w),pin=key(c),script=pin(HERE/'series.py')))
    PHASE='inspect'
    need(not os.path.lexists(update_lock(c)),'update lock')
    lock_checks(c,None,False)
    exe=PY+[ENGINE/'resume.py']
    plan,check=call(exe+['inspect',LIB,q,c['review']],out)
    need(sha(plan)==c['plan'],'inspection')
    PHASE='prepare'
    prepared,stage=call(exe+['prepare',LIB,q,c['review'],w],out)
    e=w/'evidence'
    need(prepared.decode().strip()==c['plan'] and (e/'native/plan.json').read_bytes()==plan,'plan bytes')
    ready(out,c,r,e)
    PHASE='offline'
    answer,duration=call(PY+[e/'source/offline.py'],out)
    put(e/'offline.json',answer)
    need(json.loads(answer)['passed'] and json.loads(answer)['cases']==23,'offline')
    put(out/'preparation.json',dict(inspect=check,prepare=stage,offline=duration,end=time.time()))


def authorise(out,c,r):
    lock_checks(c,None,False)
    need(not os.path.lexists(update_lock(c)),'occupied update')
    start=time.perf_counter()
    archive=archive_cases.exercise(sys.modules[__name__])
    fixtures(out,c,r)
    put(out/'gate.json',dict(window=key(c),sources={f:pin(HERE/f) for f in SOURCES},
        packingTests=archive,fixtureSeconds=time.perf_counter()-start,
        fixtures=pin(out/'fixtures.json'),native=0,review=c['review'],compatibility=pin(out/'compatibility.json')))


def check_gate(out,c):
    g=doc(out/'gate.json')
    need(g['window']==key(c) and g['review']==c['review'] and g['native']==0
         and g['fixtures']==pin(out/'fixtures.json') and g['compatibility']==pin(out/'compatibility.json')
         and g['packingTests']['outerTrial'] and set(g['sources'])==set(SOURCES) and len(g['packingTests']['passed'])==11
         and all(pin(HERE/name)==v for name,v in g['sources'].items()),'preflight evidence')


def prove(out,c,r,tx,home,rc,desc,tag,start,poststart):
    global PHASE
    PHASE='archive and replay'
    for f in ('begin','preparation','gate','compatibility','sealed-capture','admission','consumed'):
        shutil.copyfile(out/(f+'.json'),tx/(f+'.json'))
    copy_sources(tx)
    need(all(pin(tx/name)==h for name,h in doc(tx/'gate.json')['sources'].items()),'sealed code')
    if not desc:
        put(tx/'verify.sh',b'#!/bin/sh\nset -eu\nshasum -a 256 -c SHA256SUMS >/dev/null\npython3 -I -B -S code/read_pair.py request.json | python3 -I -B -S skip.py\n')
    intake=doc(out/'evidence/audit/result.json')
    engine=doc(out/'evidence/native/receipt.json')
    timing=rc['timings']
    n=sum(x['multi'] for x in intake['slots'])
    frames=sum(x['ticks'] for x in intake['slots'])
    signed = doc(out/'sealed-capture.json')
    wall=time.time()-start
    meter=dict(approved=2, multi=n, frames=frames, engineStarts=engine['starts'],
               capture=intake['collection'],preparation=doc(out/'preparation.json'),
               stages=doc(out/'native-times.json'),originalAndArchive=poststart,
               streamCheck=signed['streamSeconds'],captureVerification=signed['verifySeconds'],
               transaction=timing,secondsToVerifiedChild=wall,fullGamesHour=7200/wall,
               fullMultiHour=n*3600/wall,fullFramesSec=frames/wall,attempts=1,
               scope='from inspect through post-update edge; excludes fixture setup and final proof packing')
    put(tx/'metrics.json',meter)
    result=out/('proof-'+str(c['round'])+'V-'+tag+'.zip')
    checkpoint=time.perf_counter()
    zpin=tree(result,tx)
    pack=time.perf_counter()-checkpoint
    commit=dict(status=rc['status'],batch=c['batch'],collection=signed['name'],capture=signed['sha256'],
                update=desc,proof=result.name,proofSHA=zpin,receipt=key(rc),checkpoint=rc['checkpoint'],
                model=rc['model'],next=rc['cursor'],captureReceipt=signed['scope']['pins']['receipt'],
                fixedInputs=[BASE,RAW,(signed['scope']['parent']['name'],signed['scope']['parent']['zip'])],
                outerPacking=pack,throughSigned=(out/'evidence/native/signed.json').stat().st_mtime-start)
    proof_input=out/'review-input.json'
    put(proof_input,commit)
    PHASE='independent extraction'
    payload,replay=call(PY+[HERE/'review.py',proof_input,pin(proof_input)],out)
    check=json.loads(payload)
    need(check['receipt']==key(rc) and check['updatesInReview']==0 and check['verified']==c['batch'],
         'independent receipts')
    need(pin(update_lock(c))==pin(tx/'claim.json') and all(pin(TEMP/k)==v for k,v in signed['locks'].items()),
         'final lock bytes')
    commit.update(readOnly=replay,externalReadback=check,reviewInput=pin(proof_input),
                  wallThroughProof=time.time()-start)
    put(out/'finished.json',commit)
    return commit


def process(out,w,mode,pin_value):
    global PHASE
    PHASE=mode
    need(not (out/'STOP.json').exists() and not (out/'finished.json').exists(),'already closed')
    c,r,q=approved(pin_value)
    if mode=='test':
        authorise(out,c,r)
        return doc(out/'gate.json')
    check_gate(out,c)
    need(w.resolve()==w and w.parent==TEMP and w.name.startswith('dda-probe129.')
         and w.stat().st_uid==os.getuid() and not w.stat().st_mode&0o077,'private work')
    if mode=='prepare':
        need(not any(w.iterdir()),'new private root')
        prep(out,w,c,r,q)
        return doc(out/'preparation.json')
    begin=doc(out/'begin.json')
    need(str(w)==begin['work'] and begin['pin']==key(c) and begin['script']==pin(HERE/'series.py'),'work identity')
    if mode=='finish':
        need(not (out/'finish-start.json').exists(),'finish attempted')
        put(out/'finish-start.json',dict(begin=time.time(),plan=c['plan']))
        before=time.perf_counter()
        tag=out.name.split('.')[-1]
        scope,name,a=write_capture(out,c,r,w,tag)
        cost=time.perf_counter()-before
        tx,home,rc=fit(out,c,r,scope,name,a,tag)
        desc=export(out,c,r,tx,home,rc,tag)
        return prove(out,c,r,tx,home,rc,desc,tag,begin['start'],cost)
    raise ValueError('unexpected mode')


if __name__=='__main__':
    mode,folder,tmp,window=sys.argv[1:]
    out=Path(folder)
    need(out==out.resolve() and out.parent==TEMP and out.is_dir() and out.stat().st_uid==os.getuid()
         and not out.stat().st_mode & 0o077,'output')
    try:
        print(enc(process(out,Path(tmp),mode,window)).decode().strip())
    except Exception as exc:
        if not (out/'STOP.json').exists() and not (out/'finished.json').exists():
            put(out/'STOP.json',dict(phase=PHASE,type=type(exc).__name__,
                reason=str(exc).replace(str(Path.home()),'<HOME>')[:1400]))
        raise
