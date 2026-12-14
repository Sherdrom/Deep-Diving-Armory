"""Prepare once, claim once, launch the single bound worker, then reload and verify."""
from pathlib import Path
import sys, math, subprocess, time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import encode, key, sha, require, parse, PARENT, PINS, match, EPS
from native import SOURCE, FIXED, ZIP, HOLES, RECORD, read_native, Capture
from regress import regression
from review import direct
from protocol import (HERE, ROOT, ORIGIN, GRAD, GOLD, read, write, manifest, guard, gate_tests,
                      validate_design, CODE)


def child(name,*args):
    t=time.perf_counter_ns()
    r=subprocess.run([sys.executable,'-I','-B',str(HERE/(name+'.py')),*args],
                     stdin=subprocess.DEVNULL,capture_output=True,timeout=90)
    require(r.returncode==0 and not r.stderr,'worker',name,r.stderr.decode()[-450:])
    return parse(r.stdout),time.perf_counter_ns()-t


def inspect():
    vec=regression()
    require(key(vec)==GOLD,'126')
    cp,a,p=read_native()
    neg=gate_tests(cp,a,p)
    total=vec['count']+neg['extraCount']
    require(total<=64,'test budget')
    other=direct(cp,a,p)
    require(other['maximum']<=EPS and other['candidates']==1263 and other['tickets']==37,'independent')
    check=match(other['gradient'],p['full']['gradient'])
    return cp,a,p,other,dict(vectors=vec,gate=neg,groups=total,gradientError=check)


def prepare():
    require(ROOT==ORIGIN and not any(x.is_file() for x in ROOT.iterdir()),'fresh fixed directory')
    for name in CODE:
        raw=(HERE/name).read_bytes()
        require(raw.endswith(b'\n') and not raw.endswith(b'\n\n'),'source final newline',name)
    begin=time.perf_counter_ns()
    cp,a,p,other,tests=inspect()
    write('regression',tests)
    write('independent',a)
    write('optimizer-proof',p)
    write('design',manifest())
    # Locked expected arithmetic only. No optimizer call, no proposed model on disk.
    expected=dict(direct=other,feedback=GRAD)
    write('expected',expected)
    velocity=[old/2+g for old,g in zip(cp['velocity'],p['full']['gradient'])]
    theta=[w+.24*v for w,v in zip(cp['model']['theta'],velocity)]
    model=dict(cp['model'],theta=theta,step=12,parent=PARENT['model'])
    digest=key(dict(cp,step=12,previous=PARENT['state'],model=model,
                    policy=key(model),velocity=velocity,cursor=279))
    match([v-.5*o for v,o in zip(velocity,cp['velocity'])],other['gradient'])
    lock=dict(design=validate_design(),expected=key(expected),proof=key(p),audit=key(a),gradient=GRAD,
              theta=key(theta),velocity=key(velocity),model=key(model),checkpoint=digest)
    write('intent',lock)
    write('preflight',dict(verify128='313 checks and both receipt and capacity matched, external preflight',
          development=['scenario template build replaced by pinned build.json dda before checking deployment',
                       'entrantVitalityLoss observed as string, checked both finite numeric values',
                       'pinned 119 provenance in parent receipt without an extra archive dependency'],
          preparationNs=time.perf_counter_ns()-begin,updates=0,stopped129=True))
    return lock


def close(stage):
    t=time.perf_counter_ns()
    intent=read('intent')
    design=validate_design()
    require(intent['design']==design and not (ROOT/'claim.json').exists(),'prior reservation')
    stage[0]='locked worker'
    spent,updateNs=child('step')
    require(spent==read('spent') and spent['updates']==1 and spent['checkpoint']==intent['checkpoint'],
            'optimizer result')
    stage[0]='new process reload'
    restored,reloadNs=child('review','reload')
    require(restored['model']==intent['model'] and restored['checkpoint']==intent['checkpoint']
            and restored['updates']==0 and restored['cursor']==279,'independent reload')
    write('reload',restored)
    stage[0]='same worker reentry'
    replay,reenterNs=child('step')
    require(replay==dict(claim=spent['claim'],model=spent['model'],checkpoint=spent['checkpoint'],cursor=279,
                         obtained='existing',forwards=0,updates=0,consumed=0),'duplicate')
    write('reentry',replay)
    stage[0]='independent arithmetic'
    audit,verifyNs=child('review','check')
    require(audit['checkpoint']==intent['checkpoint'] and audit['updates']==0,'recheck')
    write('recheck',audit)
    stage[0]='receipt'
    a=read('independent')
    stats=a['stats']
    cap=a['capacity']
    meter=Capture().receipt['meters']
    prep=read('preflight')['preparationNs']
    elapsed=time.perf_counter_ns()-t
    times=dict(collectionSeconds=cap['seconds'],buildSeconds=cap['buildSeconds'],
               buildAndCollectionSeconds=cap['buildPlusBatchSeconds'],preparationNs=prep,
               optimizerNs=spent['optimizerNs'],stepWithCheckpointNs=spent['throughWriteNs'],
               updateWorkerNs=updateNs,reloadNs=restored['reloadNs'],reloadWorkerNs=reloadNs,
               reentryWorkerNs=reenterNs,readOnlyWorkerNs=verifyNs,finishPhaseNs=elapsed,
               activeStagesSeconds=cap['buildPlusBatchSeconds']+(prep+elapsed)/1e9,
               gamesPerCollectionHour=cap['gamesHour'],multiPerCollectionHour=cap['multiHour'],
               frames=10800,peakUpper=meter['peakUpper'],samplePeak=meter['samplePeak'])
    write('timing',times)
    lineage=dict(schema='striped-step-lineage/1',source=SOURCE,parentArchive=PINS['120'][1],
                 priorReceipt=PINS['120'][2],entries=a['ordered'],plan=FIXED['plan'],
                 used=a['retirement']['used'],retired=HOLES,start=229,next=279,
                 model=intent['model'],checkpoint=intent['checkpoint'],optimizer=key(read('state-12')['optimizer']),
                 velocity=intent['velocity'],gradient=GRAD,claim=spent['claim'],steps=[11,12])
    write('lineage',lineage)
    files={str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in sorted(ROOT.rglob('*')) if p.is_file()}
    report=dict(schema='native-pair-step/130-V.1',scope='seen-development-only',status='PASS',
                source=ZIP,sourceReceipt=FIXED['receipt'],grant=FIXED['bindings'],signed=FIXED['signed'],
                plan=FIXED['plan'],freeze=FIXED['freeze'],batch=SOURCE['batch'],records=RECORD,
                episode=SOURCE['jobs'],lineage=key(lineage),priorReceipt=PINS['120'][2],
                previous=PARENT['state'],parent=PARENT['model'],model=spent['model'],checkpoint=spent['checkpoint'],
                step=[11,12],seed=110,cursor=[229,279],denominator=2,games=2,starts=0,updates=1,
                activeAuthorization=False,promotion=False,gradient=GRAD,proof=key(read('optimizer-proof')),
                stats=stats,draws=37,retired=HOLES,rewards=[-1,-1],design=design,
                fixtures=read('regression')['groups'],reentryUpdates=0,timing=times,files=files)
    write('receipt',report)
    return dict(status='PASS',receipt=key(report),child=spent['checkpoint'],model=spent['model'],timing=times)


if __name__=='__main__':
    if sys.argv[1:]==['dry']:
        cp,a,p,other,tests=inspect()
        print(key(a),key(p),tests['groups'],tests['gradientError'])
    elif sys.argv[1:]==['prepare']:
        sys.stdout.buffer.write(encode(prepare()))
    elif sys.argv[1:]==['once']:
        require(ROOT==ORIGIN and not any((ROOT/n).exists() for n in ('claim.json','STOP.json','receipt.json')),
                'closed')
        stage=['ready']
        try:
            sys.stdout.buffer.write(encode(close(stage)))
        except BaseException as exc:
            write('STOP',dict(stage=stage[0],reason=str(exc)[-600:],locked=(ROOT/'claim.json').exists(),
                              started=(ROOT/'update-start.json').exists(),committed=(ROOT/'spent.json').exists()))
            raise
    else:
        raise SystemExit('dry / prepare / once')
