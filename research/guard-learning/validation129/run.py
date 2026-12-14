"""Batch preparation and one isolated, hash-pinned synthetic canary. No native update path."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from frozen import EPS, PARENT, PINS, PLAN, Refused, encode, key, match, parse, readonly, require, sha, sources
from pair import frozen_streams, merge, prepare_step
from intake import review_zip

ROOT=HERE.parent
FILES=('README.md','checks.py','frozen.py','independent.py','intake.py','pair.py','run.py','verify.sh')
CANARY='ff31623843b3bc95807b963bae5ab95fd0f701e7f94f906311048a4e83abd97f'


def put(p,x):
    with p.open('xb') as f:
        f.write(encode(x))
        f.flush()
        os.fsync(f.fileno())


def read(p):
    return parse(p.read_bytes())


def prepare(root,binding):
    """Only a new owner may proceed. An interrupted claim is never reclaimed."""
    try:
        put(root/'claim.json',binding)
    except FileExistsError:
        require(read(root/'claim.json')==binding,'other binding')
        return committed(root,binding)
    return None


def committed(root,binding):
    require((root/'complete.json').is_file() and not (root/'STOP.json').exists(),'locked')
    c=read(root/'complete.json')
    require(read(root/'claim.json')==binding and c['claim']==key(binding)
            and c['result']==sha((root/'vectors.json').read_bytes()),'corrupt completion')
    return dict(claim=c['claim'],result=c['result'],child=c['child'],newUpdates=0,newRequests=0)


def contract():
    return dict(schema='paired-readiness/129',baseline='be34e292',target=PLAN,inputs=PINS,
                files={n:sha((HERE/n).read_bytes()) for n in FILES},tolerance=EPS,
                objective='mean of two single signed sums including all consumed multi',
                attempts=dict(primary=1,independent=1,fixtures=32,native=0),canary=CANARY,
                serial='229 + 2*k + slot, retire through 229 + 2*max(counts) exclusive',
                scope='synthetic readback only, no publication, no native optimizer')


def seal():
    from checks import suite
    cp,t,_,runs,_,_=sources()
    report=suite(cp,t,runs)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        require(prepare(p,{'synthetic':True}) is None,'claim')
        try:
            prepare(p,{'synthetic':True})
        except Refused as e:
            require(e.args==('locked',),'interrupted claim')
        else:
            raise Refused('claim reused')
    require(len(report['rejected'])==19,'fixture budget')
    report.update(interrupted='locked',development=['initial toy clock failed at sample 0, corrected motion due flag',
                  'checked the test reader on the intermediate report before the lock result was present, then used the full report'])
    put(ROOT/'checks.json',report)
    put(ROOT/'design.json',dict(contract(),tests=key(report)))
    return key(read(ROOT/'design.json'))


def design():
    expected=dict(contract(),tests=key(read(ROOT/'checks.json')))
    require(encode(expected)==(ROOT/'design.json').read_bytes(),'seal')
    return key(expected)


def synthetic_child(cp,b):
    # Fixed 126 fingerprint, one canary, never write any model.
    require(key(cp)==PARENT['state'] and key(b)==CANARY and b['status']=='SIGNAL'
            and b['denominator']==2 and cp['cursor']==b['start'],'canary only')
    opt=cp['optimizer']
    v=[opt['momentum']*old+g for old,g in zip(cp['velocity'],b['gradient'])]
    m=dict(cp['model'],step=12,parent=cp['policy'],
           theta=[w+opt['rate']*d for w,d in zip(cp['model']['theta'],v)])
    return dict(cp,previous=key(cp),step=12,cursor=b['next'],model=m,policy=key(m),velocity=v)


def child(name,args=(),data=b''):
    r=subprocess.run([sys.executable,'-I','-B',str(HERE/name),*args],input=data,capture_output=True,timeout=60)
    require(not r.returncode and not r.stderr,'child check',name,r.stderr.decode()[-500:])
    return parse(r.stdout)


def once():
    frozen=design()
    cp,tape,oracle,runs,env,_=sources()
    claim=dict(scope='synthetic/129',design=frozen,header=tape['trials'][0]['header'],
               input=key(tape),journal=key(runs['0A'][0]),expected=CANARY)
    cached=prepare(ROOT,claim)
    if cached is not None:
        return cached
    stage='start'
    try:
        begin=time.perf_counter_ns()
        vectors=[]
        orders={}
        prepared=[]
        err=0.
        for n,trial in enumerate(tape['trials']):
            h=trial['header']
            require(h['start']==(vectors[-1]['next'] if vectors else cp['cursor']),'next range')
            for tag in sorted(k for k in runs if k.startswith(str(n))):
                stage='merge '+tag
                journal,ref=runs[tag]
                jobs=frozen_streams(trial,journal)
                b=merge(cp,h,jobs)
                err=max(err,match(b,oracle[n],tag+' vector'),match(b,ref,tag+' batch'))
                if tag.endswith('A'):
                    vectors.append(b)
                    prepared.append(prepare_step(cp,h,b,[key(stream) for stream in trial['streams']]))
                require(encode(vectors[n])==encode(b),'order drift',tag)
                require(b['status']!='SKIP' or not any(b['gradient']),'ghost gradient')
                orders[tag]=dict(finish=[x['slot'] for x in jobs],result=key(b),journal=key(journal))
        require(len(orders)==9 and len(vectors)==4,'coverage')
        put(ROOT/'vectors.json',dict(batches=vectors,orders=orders,maxError=err,prepared=prepared))
        stage='synthetic-only'
        start=time.perf_counter_ns()
        cp12=synthetic_child(cp,vectors[0])
        elapsed=time.perf_counter_ns()
        require(encode(cp12)==encode(env['checkpoint']) and env['batch']==CANARY
                and env['scope']=='synthetic-only/126' and not any(env[x] for x in ('native','evaluation','authorized')),
                'reload reference')
        put(ROOT/'complete.json',dict(claim=key(claim),result=key(read(ROOT/'vectors.json')),
                                      child=key(cp12),newUpdates=1,published=False))
        stage='reentry'
        replay=child('run.py',['reenter'])
        require(replay==committed(ROOT,claim),'reentry')
        put(ROOT/'reentry.json',replay)
        put(ROOT/'timing.json',dict(mergeAndCompareNs=start-begin,syntheticMathNs=elapsed-start))
        stage='independent readback'
        observed=child('independent.py',data=encode(cp12))
        receipt=observed['receipt']
        put(ROOT/'readback.json',dict(readbackNs=observed['readbackNs'],receipt=key(receipt)))
        require(receipt['status']=='SYNTHETIC_MATCH' and receipt['child']==key(cp12),'independent')
        put(ROOT/'receipt.json',receipt)
        return receipt
    except BaseException as e:
        put(ROOT/'STOP.json',dict(stage=stage,kind=type(e).__name__,first=str(e)[:700],retry=False))
        raise


def cli(argv):
    if len(argv)==4 and argv[0]=='review':
        sys.addaudithook(readonly)
        return review_zip(Path(argv[1]).read_bytes(),Path(argv[2]).read_bytes(),argv[3])
    require(HERE.name=='code','use a new external root with code/ for synthetic verification')
    if argv==['reenter']:
        sys.addaudithook(readonly)
        c=read(ROOT/'claim.json')
        require(c['design']==design() and c['expected']==CANARY,'reentry binding')
        return committed(ROOT,c)
    if argv==['seal']:
        return dict(sealed=seal())
    require(argv==['once'],'arguments')
    return once()


if __name__=='__main__':
    sys.stdout.buffer.write(encode(cli(sys.argv[1:])))
