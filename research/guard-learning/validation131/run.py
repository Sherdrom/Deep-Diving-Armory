"""This coordinator admits one externally pinned pair; it has no engine or collection interface."""
from pathlib import Path
import math
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from paircheck import (ROOT, HERE, sha, key, parse, encode, read, need, sealed, inspect_pair, expected,
                       intent, checked_output, load_child)
from step import write


def call(module,*args):
    start = time.perf_counter()
    p = subprocess.run([sys.executable,'-I','-B',str(HERE/module),*args],cwd=ROOT,capture_output=True,
                       timeout=120,check=False)
    if p.returncode:
        raise RuntimeError(module,p.returncode,p.stderr.decode(errors='replace').splitlines()[-1][:250])
    return parse(p.stdout),time.perf_counter()-start


def launch(pin):
    global stage
    design = sealed()
    need(key(design)==pin and str(ROOT)==design['origin'] and sys.flags.isolated and sys.dont_write_bytecode,
         'external seal')
    start = time.perf_counter()
    cp, ind, proof, ref = inspect_pair(design)
    need(key(proof)==design['proof'] and key(ind)==design['audit'] and
         key(proof['full']['gradient'])==design['gradient'],'preflight mismatch')
    exp = expected(cp,proof['full'])
    write('independent',ind)
    write('optimizer-proof',proof)
    write('expected',exp)
    write('intent',intent(design,ind,proof,exp))
    verify_seconds = time.perf_counter()-start
    stage = 'single-step'
    spent, step_seconds = call('step.py',pin)
    need(spent==read('spent') and spent['updates']==int(proof['full']['feedback']=='SIGNAL'),'signoff')
    stage = 'fresh-load'
    result, load_seconds = call('paircheck.py','reload')
    need(result==load_child(cp,proof['full'],exp,ref),'independent child')
    write('reload',result)
    stage = 'reentry'
    signatures = {f:sha(f.read_bytes()) for f in ROOT.glob('*.json')}
    replay,reentry_seconds = call('step.py',pin)
    need(replay==dict(cached=key(spent),updates=0,consumed=0,forwards=0)
         and signatures=={f:sha(f.read_bytes()) for f in ROOT.glob('*.json')}, 'reentry wrote')
    write('reentry',replay)
    stage = 'receipt'
    spec = read('code/scope')
    train = time.perf_counter()-start
    intake = ind['collection']
    actual = time.time()-design['preparedAt']
    total = math.fsum([intake['stage'],intake['build'],intake['throughReview'],
                       design['auditSeconds'], design['readbackSeconds'],train])
    timing = dict(stage=intake['stage'],build=intake['build'],collection=intake['seconds'],
                  throughReview=intake['throughReview'],audit=design['auditSeconds'],
                  archiveReadback=design['readbackSeconds'],lockAndCheck=verify_seconds,
                  updateProcess=step_seconds,optimizerNs=spent['optimizerNs'],reloadProcess=load_seconds,
                  reentryProcess=reentry_seconds,updatePipeline=train,measuredSum=total,
                  measuredGamesHour=7200/total,windowGamesHour=7200/intake['seconds'],
                  multiHour=sum(x['multi'] for x in ind['stats'])*3600/intake['seconds'],
                  framesSecond=sum(x['ticks'] for x in ind['stats'])/intake['seconds'],
                  elapsedIncludingPreparationAndDevelopment=actual,elapsedGamesHour=7200/actual)
    ret = ind['retirement']
    receipt = dict(schema='native-pair-update/1',scope='development',status='PASS' if spent['updates'] else 'SKIP',
                   batch=spec['batch'],games=spec['games'],episode=spec['records'],records=ind['ordered'],
                   signed=spec['pins']['signed'],freeze=spec['pins']['freeze'],design=pin,source=design['zip'],
                   sourceReceipt=spec['pins']['receipt'],priorReceipt=spec['parent']['receipt'],
                   plan=spec['pins']['plan'],grant=spec['pins']['bindings'],parent=cp['policy'],previous=key(cp),
                   seed=cp['seed'],step=exp['step'],denominator=2,rewards=[e['reward'] for e in ind['stats']],
                   stats=ind['stats'],draws=len(ret['used']),retired=ret['skipped'],cursor=exp['cursor'],
                   model=spent['model'],checkpoint=spent['checkpoint'],gradient=design['gradient'],proof=key(proof),
                   activeAuthorization=False,updates=spent['updates'],reentryUpdates=0,promotion=False,starts=0,
                   timing=timing,capacity=intake,reload=result,
                   files={f.name:sha(f.read_bytes()) for f in sorted(ROOT.glob('*.json'))})
    write('receipt',receipt)
    checked_output(design,result)
    print(key(receipt))


if __name__ == '__main__':
    stage = 'independent'
    need(len(sys.argv)==2 and not any((ROOT/(k+'.json')).exists() for k in
         ('receipt','STOP','claim','intent','independent')), 'fresh transaction only')
    try:
        launch(sys.argv[1])
    except Exception as ex:
        write('STOP',dict(stage=stage,error=type(ex).__name__,detail=str(ex)[:350],
                          claimed=(ROOT/'claim.json').exists(),spent=(ROOT/'spent.json').exists()))
        raise
