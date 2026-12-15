"""One non-resumable six-phase measurement. Only execute can launch the four engines."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/'quad'),str(HERE.parent/'prefix_delta')]
from limits import check, encode, pin, private, read, sha, write
from phase_time import PHASES, mark, totals

PY = [sys.executable,'-I','-B','-S']
BUILD = HERE/'prepare_sync4.py'


def command(*args,timeout=600):
    return subprocess.check_output([*PY,BUILD,*args],timeout=timeout).decode().strip()


def location(root):
    spec=read(root/'location.json')
    work=Path(spec['work'])
    check(work.parent==Path('/private/tmp') and re.fullmatch(r'dda-resident\.[a-zA-Z0-9]{8}',work.name)
          and re.fullmatch('sf[0-9a-f]{12}',spec['tag']), 'private location')
    private(work,True)
    return work/spec['tag']


def timestamp(path,stage,edge):
    with path.open('ab') as stream:
        stream.write(encode(mark(stage,edge)))
        stream.flush()
        os.fsync(stream.fileno())


def unpack(root,t,req,approval,dest):
    info=read(root/'pack.json')
    check(dest.name==info['file'] and pin(dest)==info['sha256'],'archive')
    with tempfile.TemporaryDirectory(dir=root) as folder:
        with ZipFile(dest) as z:
            names=z.namelist()
            check(len(set(names))==len(names) and all(n.startswith('evidence/') and
                  '..' not in Path(n).parts for n in names),'archive paths')
            z.extractall(folder)
        p=Path(folder)/'evidence'
        check(pin(p/'receipt.json')==info['receipt'] and pin(p/'run/pending/request.json')==req and
              pin(p/'verify.py')==read(t/'pending/request.json',req)['files']['source/verify.py'],
              'verification source')
        replay=subprocess.check_output([*PY,'verify.py','run',req,approval],cwd=p,timeout=900)
        check(replay==(p/'receipt.json').read_bytes(),'independent raw readback')
        r=json.loads(replay)
        check(r['status']=='PASS_PRIVATE_SYNC4' and r['approvedForTraining'] is False and
              r['officialUpdates']==0 and r['distinctGames']==20 and r['slotsSwitched']==16 and
              r['privateUpdates']==5 and r['training']['parent']['step']==224 and
              r['privateHead']==r['training']['parent']['state'] and
              r['measurements']['overlap']>0,'trial criteria')
        return dict(info,head=r['privateHead'],updates=5,games=20,switches=16)


def run(root,t,stage,pins):
    plan=root/'study.json'
    if stage=='draft':
        check(command('draft',t.name,plan)==pin(plan),'draft seal')
        return dict(study=pin(plan),tag=t.name)
    if stage=='prepare':
        message=command('prepare',t.parent,plan,read(root/'draft.json')['study'])
        return dict(request=pin(t/'pending/request.json'),console=sha(message.encode()))
    req=read(root/'prepare.json')['request']
    if stage=='inspect':
        message=command('inspect',t,req)
        value=json.loads(message)
        check(encode(value).decode().strip()==message and value['request']==req and
              value['study']==pin(plan) and value['code']==command('pin') and
              value['root']==str(t) and value['authorized'] is False,'inspection')
        return value
    review=read(root/'inspect.json')
    check(review['root']==str(t) and req==review['request'] and
          review['code']==command('pin') and pin(plan)==review['study'],'reviewed inputs')
    if stage=='execute':
        expected,approval=pins
        check(req==expected==pin(t/'pending/request.json') and
              re.fullmatch('[0-9a-f]{64}',approval),'explicit pins')
        runner=t/'pending/source/run.py'
        check(review['runner']==pin(runner),'runner identity')
        # The native controller owns its own monotonic deadlines, cancellation and reaping.
        subprocess.run([*PY,runner,req,approval],check=True)
        done=read(t/'complete.json')
        claim=read(t/'claim.json',done['claim'])
        check((claim['request'],claim['approval'])==(req,approval) and
              not list(t.glob('unit-*')) and not (t/'failed.json').exists(),'completion')
        return dict(request=req,approval=approval,complete=pin(t/'complete.json'))
    result=read(root/'execute.json')
    check(result['request']==req and pin(t/'complete.json')==result['complete'],'run binding')
    approval=result['approval']
    dest=root/('resident-sync4-'+t.name+'.zip')
    if stage=='pack':
        msg=command('pack',t,req,approval,dest,timeout=1400).split()
        check(len(msg)==4 and msg[0]=='archive' and msg[2]=='receipt' and msg[1]==pin(dest),'packing')
        return dict(file=dest.name,sha256=msg[1],receipt=msg[3])
    return unpack(root,t,req,approval,dest)


def phase(root,stage,*pins):
    private(root,True)
    check(len(pins)==(2 if stage=='execute' else 0),'arguments')
    stamps=root/'marks.jsonl'
    history=[json.loads(s) for s in stamps.read_bytes().splitlines()] if stamps.exists() else []
    check([(r['phase'],r['edge']) for r in history]==
          [(p,e) for p in PHASES[:PHASES.index(stage)] for e in ('begin','end')],'phase order')
    t=location(root)
    write(root/(stage+'.lock'),dict(phase=stage))
    timestamp(stamps,stage,'begin')
    record=run(root,t,stage,pins)
    write(root/(stage+'.json'),record)
    timestamp(stamps,stage,'end')
    if stage=='unpack':
        clock=totals(stamps)
        write(root/'clock.json',clock)
        print(clock['wall'])
    print(stage,{k:v for k,v in record.items() if k not in ('table','hostProof')},flush=True)


if __name__=='__main__':
    os.umask(0o077)
    phase(Path(sys.argv[1]),*sys.argv[2:])
