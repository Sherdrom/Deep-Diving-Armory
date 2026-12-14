"""One approved window. Stage byte-identical 134 code and time its unmodified commands."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
GATE = 'de482160061f7ec002d511c7322ae333337ffed5b14fd57f36c7eab334c663fd'
PROOF = 'a63977884f38a23f71190f1cf3a0ed4bbea07aef67b67c6b2bfc5967b44c8b2c'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def record(p, data):
    with p.open('x') as f:
        json.dump(data,f,sort_keys=True,separators=(',',':'),allow_nan=False)
        f.write(chr(10))
        f.flush()
        os.fsync(f.fileno())


def stage(root, pin):
    original = LIB/'proof-134V-ehnoXhHC.zip'
    require(sha(original.read_bytes())==PROOF,'proof')
    with ZipFile(original) as z:
        raw = z.read('evidence/gate.json')
        require(sha(raw)==GATE,'gate')
        files = json.loads(raw)['sources']
        runner = root/'validation134'
        runner.mkdir()
        for name,digest in files.items():
            require(Path(name).name==name,'filename')
            data = (HERE.parent/'validation134'/name).read_bytes()
            require(sha(data)==digest and data==z.read('evidence/'+name),'source '+name)
            if name=='window.json':
                data=(HERE/name).read_bytes()
                require(sha(data)==pin,'parameters')
            (runner/name).write_bytes(data)
    # 129 resolves its physical path for the pinned compiler. Never duplicate its sources.
    for dep in ('probe129','validation132'):
        (root/dep).symlink_to(HERE.parent/dep,target_is_directory=True)
    return runner


def execute(mode, out, work, pin):
    entered=time.time()
    require(mode in ('test','run') and sys.flags.isolated and sys.dont_write_bytecode,'mode')
    for p,mask in ((out,r'batch[0-9]+\.[a-zA-Z0-9]{8}'),(work,r'dda-probe129\.[a-zA-Z0-9]{8}')):
        require(p==p.resolve() and p.parent==Path('/private/tmp') and re.fullmatch(mask,p.name)
                and p.stat().st_uid==os.getuid() and not p.stat().st_mode&0o077,'private root')
    require(not any(work.iterdir()) and not any((out/n).exists() for n in
            ('STOP.json','finished.json','dispatch.json','failure.json')),'closed or occupied')
    source={n:sha((HERE/n).read_bytes()) for n in ('run.py','README.md','window.json')}
    identity=dict(source=source,gate=GATE,proof=PROOF,pin=pin,slot=work.name,out=out.name)
    phase='stage'
    timings=[]
    try:
        if mode=='test':
            require(not any(out.iterdir()),'test directory')
        else:
            test=read(out/'test-clock.json')
            require(test['identity']==identity and test['gate']==sha((out/'gate.json').read_bytes()),'test binding')
            record(out/'dispatch.json',dict(identity=identity,entry=entered,
                   approvalAndToolGap=entered-test['end']))
        with tempfile.TemporaryDirectory(dir=out,prefix='runner-') as tmp:
            runner=stage(Path(tmp),pin)
            for phase in (['test'] if mode=='test' else ['prepare','native-window','finish']):
                start=time.time()
                t=time.monotonic()
                gap=start-timings[-1]['end'] if timings else None
                print(phase, 'start', start, flush=True)
                proc=subprocess.run(['sh',runner/'batch.sh',phase,out,work,pin],cwd=runner)
                timings.append(dict(stage=phase,start=start,end=time.time(),monotonicSeconds=time.monotonic()-t,
                                    gapBefore=gap,code=proc.returncode))
                record(out/('clock-'+phase+'.json'),timings[-1])
                require(proc.returncode==0,phase)
        if mode=='test':
            record(out/'test-clock.json',dict(identity=identity,gate=sha((out/'gate.json').read_bytes()),
                    start=entered,stages=timings,end=time.time()))
            return
        phase='timing'
        final=read(out/'finished.json')
        metrics=read(out/'transaction/metrics.json')
        native=metrics['stages']
        prep=metrics['preparation']
        started=read(out/'begin.json')['start']
        signed=final['throughSigned']
        record(out/'clock.json',dict(identity=identity,stages=timings,entry=entered,
               finishedSHA=sha((out/'finished.json').read_bytes()),end=time.time(),
               approvalAndToolGap=entered-test['end'],fixtureWithSetup=test['end']-test['start'],
               beforeInspect=started-entered,offlineToBuild=native['begin']-prep['end'],
               nativeToFinish=read(out/'finish-start.json')['begin']-native['end'],
               inspectToSigned=signed,inspectToReview=final['wallThroughProof'],
               inspectToSignedGamesPerHour=7200/signed,inspectToReviewGamesPerHour=7200/final['wallThroughProof']))
    except BaseException as exc:
        if not (out/'failure.json').exists():
            record(out/'failure.json',dict(phase=phase,error=type(exc).__name__,at=time.time(),
                   stages=timings,original=read(out/'STOP.json') if (out/'STOP.json').exists() else None))
        raise


if __name__=='__main__':
    os.umask(0o077)
    execute(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
