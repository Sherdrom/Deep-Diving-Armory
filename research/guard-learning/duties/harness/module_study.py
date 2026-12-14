"""R87 controller. Only imports the sealed model, never historical observations."""
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from harness import crew_gru as v1,crew_modules as core,crew_example as ex
from harness.crew_gru import check,fields,dump,pin
from hashlib import sha256

OLD=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-memory-20261214-pTdwdL6m.zip'
ARCHIVE='e830ce5c5487b27f06d1d0366f018567a10d5c9372613104de5c84e0e4df4ea0'
SEAL='0eff33005111f474058eed7a85cd559b443dbd58e46cd9d0db8b7ee6f9bc4556'
RECEIPT='b51e76f4f3e28988beb4d9d67b73e1a317422a1c416b862efb1fc2b6f841687c'


def digest(data):
    return sha256(data).hexdigest()


def source(fixture):
    if fixture:
        return core.trial_parent()
    check(digest(OLD.read_bytes())==ARCHIVE,'parent zip')
    with ZipFile(OLD) as z:
        seal=z.read('sealed.sha256')
        rec=z.read('receipt.json')
        check(digest(seal)==SEAL and digest(rec)==RECEIPT,'parent receipt')
        for line in seal.decode().splitlines():
            h,name=line.split()
            check(digest(z.read(name))==h,'sealed parent code')
        receipt=json.loads(rec)
        raw=z.read('model.json')
        obj=json.loads(raw)
        check(receipt['engineering'] is True and not receipt['fixture'] and receipt['seal']==SEAL
              and digest(raw)==receipt['model']==pin(obj)==core.PARENT and
              Path(v1.__file__).read_bytes()==z.read('crew_gru.py'),'v1 identity')
        return obj


def write(path,obj):
    with path.open('xb') as f:
        f.write(dump(obj))
    return pin(obj)


def read(path):
    return json.loads(path.read_bytes())


def child(module,**request):
    p=subprocess.run([sys.executable,'-B','-m','harness.'+module],input=dump(request),capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode())
    return json.loads(p.stdout)


def train_branch(state,objective,selection,count):
    from harness.crew_train import update
    state.select(objective,selection)
    samples=ex.batch(objective)
    log=[]
    for _ in range(count):
        entry=update(state,samples)
        log.append(dict(entry,after=pin(state.state)))
    return dict(objective=objective,selected=sorted(selection),dataset=pin(samples),steps=log)


def resume(*,directory,identity,fixture):
    dest=Path(directory)
    model=core.Model.load(dest/'value.json',identity,ex.plugins(reverse=True),fixture=fixture)
    log=train_branch(model,ex.HEAD,[ex.HEAD],1)
    return dict(model=model.save(dest/'resumed.json'),ledger=write(dest/'resumed-steps.json',log))


def experiment(dest,fixture):
    dest.mkdir()
    outputs={}
    def store(key,instance,ledger=None):
        outputs[key]=instance.save(dest/(key+'.json'))
        if ledger is not None:
            outputs[key+'-steps']=write(dest/(key+'-steps.json'),ledger)
    model=core.Model.import_v1(source(fixture),fixture=fixture)
    store('imported',model)
    model=model.adapt(ex.plugins())
    store('attached',model)
    model.enable(ex.FEATURE).enable(ex.HEAD)
    store('active',model)
    def branch(key,loss,selection,count):
        ledger=train_branch(model,loss,selection,count)
        store(key,model,ledger)
    branch('project','head.value',[ex.FEATURE],4)
    model=model.widen(96)
    store('wide',model)
    branch('aux',ex.HEAD,[ex.HEAD],6)
    branch('value','head.value',['head.value'],5)
    branch('continuous',ex.HEAD,[ex.HEAD],1)
    independent=child('module_study',directory=str(dest),identity=outputs['value'],fixture=fixture)
    outputs['resumed']=independent['model']
    outputs['resumed-steps']=independent['ledger']
    check(outputs['resumed']==outputs['continuous'] and
          outputs['resumed-steps']==outputs['continuous-steps'],'resumption')
    # Four separate probes; each unfreezes exactly one shared block.
    base=core.Model.load(dest/'continuous.json',outputs['continuous'],ex.plugins(),fixture=fixture)
    for shared in core.BASE:
        model=core.Model(base.state,base.registry,fixture)
        branch(shared,'head.value',[shared],1)
    base.select().enable(ex.FEATURE,False).enable(ex.HEAD,False)
    store('disabled',base)
    store('removed',base.adapt(core.Registry()))
    return write(dest/'index.json',outputs)


def check_seal(root,seal):
    check(__debug__ and digest((root/'sealed.sha256').read_bytes())==seal,'seal')
    for file,folder in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
        for line in (root/file).read_text().splitlines():
            h,name=line.split(maxsplit=1)
            check(digest((folder/name).read_bytes())==h,'source '+name)


def signed(root,fixture,seal,commit):
    evidence=child('module_audit',directory=str(root/'models'),fixture=fixture,commit=commit)
    fields(evidence,'registry','training','compatibility','negative','passed','commit','updates')
    check(evidence['commit']==commit and evidence['passed'] is True and evidence['updates']==21,'incomplete')
    return dict(seal=seal,fixture=fixture,parent=core.origin(fixture),models=commit,audit=pin(evidence),
                updates=evidence['updates'],accepted=True,new_games=0,deployment=False),evidence


def controller(root,mode,seal):
    check(mode in ('run','verify','fixture','fixture-verify'),'mode')
    fixture=mode.startswith('fixture')
    if mode.endswith('verify'):
        if not fixture:
            check_seal(root,seal)
        rec=read(root/'receipt.json')
        expected,audit=signed(root,fixture,seal,rec['models'])
        check(rec==expected and audit==read(root/'audit.json') and not (root/'STOP.json').exists(),'re-entry')
        return pin(rec)
    write(root/'started.json',dict(seal=seal,fixture=fixture))
    try:
        if not fixture:
            check_seal(root,seal)
        index=experiment(root/'models',fixture)
        rec,audit=signed(root,fixture,seal,index)
        write(root/'audit.json',audit)
        return write(root/'receipt.json',rec)
    except Exception as e:
        write(root/'STOP.json',dict(error=str(e),seal=seal))
        raise


def restrict(readonly):
    if readonly:
        def block(frame,event,arg):
            if event=='call' and frame.f_code in (v1.train.__code__,v1.gradient.__code__):
                raise RuntimeError('verification has no training')
        # No optimizer is imported in either review process.
        sys.setprofile(block)
    def offline(event,args):
        if readonly and event=='open' and not isinstance(args[0],int) and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_APPEND|os.O_TRUNC):
            raise RuntimeError('verification is read-only')
        if event.startswith('socket.') or event=='os.system':
            raise RuntimeError('offline')
        if event=='subprocess.Popen':
            check(args[1]==[sys.executable,'-B','-m','harness.module_audit'] or
                  (not readonly and args[1]==[sys.executable,'-B','-m','harness.module_study']),'child')
        if event=='import' and (args[0]=='harness.native' or (readonly and args[0]=='harness.crew_train')):
            raise RuntimeError('disabled')
    sys.addaudithook(offline)


if __name__=='__main__':
    if len(sys.argv)==1:
        restrict(False)
        job=json.load(sys.stdin)
        fields(job,'directory','identity','fixture')
        sys.stdout.buffer.write(dump(resume(**job)))
    else:
        root,mode,seal=sys.argv[1:]
        restrict(mode.endswith('verify'))
        print(controller(Path(root),mode,seal))
