"""Offline R86 controller, source adapter and immutable prediction boundary."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

from harness import crew_gru as net, wing_increment as w, wing_increment_audit as original
from harness.room_proxy_audit import station
from harness.crew_gru import check,dump,pin,fields

ROOT = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
OLD = ROOT/'wing-increment-20261214-dZCTdphf.zip'
STOP = ROOT/'wing-structure-20261214-dAtrh0aQ.zip'
OLD_HASH = '87c362658daa82cba693af59c84456239bbc62d252fd6d78eb753a3fa2159f9d'
OLD_SEAL = '688eb1e89aad47fc40882c5dff7a7dadb291930ffd32d9a5b7846ba20e70927b'
OLD_RECEIPT = '03438f6ffa896582c9c4079ad583324da3af509e9fac0bed1216db44d8d567ff'
PARENT = '37219e4a1e5479487daf01f2dd40892e6db7031fd0f7511921c6955251476556'
STOP_HASH = 'd5f9dd5fe1039c68540eccac76c8f913c3965766625af672c5c60c30bf9f9d09'
STOP_EVENT = '96a8bd6bdab1cba7f9bde2937f7a4e8a420354ef7612da606e21506544e3912b'


def read(p):
    return json.loads(p.read_bytes())


def put(p,obj):
    with p.open('xb') as f:
        f.write(dump(obj))
    return pin(obj)


def parent():
    # R85 status only. No R85 code, models, choices or outcomes.
    check(w.digest(STOP.read_bytes())==STOP_HASH,'stop archive')
    with ZipFile(STOP) as z:
        check(w.digest(z.read('STOP.json'))==STOP_EVENT and not {'audit.json','receipt.json'}&set(z.namelist())
              and b'ValueError: mapping' in z.read('execute.log'),'stop boundary')
    check(w.digest(OLD.read_bytes())==OLD_HASH,'parent archive')
    with ZipFile(OLD) as z:
        check(w.digest(z.read('sealed.sha256'))==OLD_SEAL and w.digest(z.read('receipt.json'))==OLD_RECEIPT,'origin')
        for line in z.read('sealed.sha256').decode().splitlines():
            h,name = line.split()
            check(w.digest(z.read(name))==h,'origin seal')
        rec=json.loads(z.read('receipt.json'))
        raw=z.read('native/checkpoint.json')
        cp=json.loads(raw)
        w.validate(cp,PARENT)
        check(rec['seal']==OLD_SEAL and rec['native']==w.digest(raw)==PARENT and
              rec['train']==w.TRAIN and rec['index']==pin(cp['openings']) and cp['line']=='native'
              and cp['generation']==0 and cp['parent']==cp['version']==rec['weights']==w.WEIGHTS
              and z.read('native/weights.json')==w.export(cp['weights']),'parent link')
        return dict(parent=PARENT,tables=cp['weights']['tables'])


class Source(ZipFile):
    def open(self,name,*args,**kwargs):
        check(name in ('train.jsonl','trial.py','wing.py','matches.py','wing.dll'),'source allowlist')
        return super().open(name,*args,**kwargs)


def corpus(fixture):
    if fixture is not None:
        fields(fixture,'rows','compat','split')
        return fixture['rows'],None,fixture['split']
    with Source(original.pb.ARCHIVE) as z:
        raw=z.read('train.jsonl')
        check(w.digest(raw)==w.TRAIN,'development hash')
        wing=original.reference(z)
    groups=w.group(list(map(json.loads,raw.splitlines())))
    check(list(groups)==list(wing.TRAIN) and len(groups)==24,'original order')
    return list(groups.values()),wing,16


def zone(name):
    xml=gzip.decompress((original.maps.ROOT/(name+'.sub')).read_bytes())
    return {int(r.attrib['ID']) for r in ElementTree.fromstring(xml).findall('Hull')}


def prefixes(rows):
    """Only time <= 300 and the identified individual's own hull reach the feature builder."""
    x=[]
    for group in rows:
        check([r['arm'] for r in group]==list(w.ARMS),'arm order')
        for r in group:
            bits=w.observe(r)
            for j in range(2):
                i=str(r['ids'][j])
                frames={t:state[i] for t,state in r['trace'] if t<=300}
                check(0 in frames,'start')
                previous=None
                seq=[]
                for tick in range(0,301,30):
                    if tick in frames:
                        own=frames[tick]['hull']
                        check(own and not frames[tick]['removed'],'unobserved actor')
                    if tick in net.CONFIG['times']:
                        seq.append([j,int(bits[j]),int(r['arm'][j]),int(previous is not None and own!=previous)]+[0]*20)
                        previous=own
                x.append(seq)
    net.validate_batch(x)
    return x


def targets(rows,wing):
    y=[]
    for group in rows:
        for r in group:
            if wing is not None:
                check(wing.verify(r,None)[0]==list(map(int,w.observe(r))),'verified role')
                valid=zone(r['fixture']['layout'])
            else:
                valid={1,2,3}
            tick,won,_,_=station(r,valid)
            check(tick>300,'endpoint before prefix')
            y.extend([int(won)]*2)
    return y


def compatibility(origin,weights):
    # The policy never sees the assignment it is meant to choose.
    values=[]
    for a in range(2):
        for b in range(2):
            for j,bit in enumerate((a,b)):
                table=origin['tables'][j]
                expected=int(w.choose(table,bit))
                plain=net.duty(table,j,bit)
                extra=net.duty(table,j,bit,extended=True,weights=weights)
                check(expected==extra==plain,'legacy drift')
                values.append([a,b,j,expected,plain,extra])
    return dict(origin=origin,exhaustive=values)


def invoke(operation,**payload):
    task=dict(operation=operation,payload=payload)
    proc=subprocess.run([sys.executable,'-I','-B','-S',net.__file__],input=dump(task),capture_output=True)
    if proc.returncode:
        raise ValueError(proc.stderr.decode().strip().splitlines()[-1])
    return json.loads(proc.stdout)


def audit(root,fixture,lock):
    req=dict(root=str(root),fixture=fixture,lock=lock)
    proc=subprocess.run([sys.executable,'-B','-m','harness.sequence_audit'],input=dump(req),capture_output=True)
    if proc.returncode:
        raise ValueError(proc.stderr.decode().strip())
    return json.loads(proc.stdout)


def sealed(root,seal):
    check(__debug__ and w.digest((root/'sealed.sha256').read_bytes())==seal,'seal')
    for f,base in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
        for line in (root/f).read_text().splitlines():
            h,name=line.split(maxsplit=1)
            check(w.digest((base/name).read_bytes())==h,'source '+name)


def receipt(root,seal,lock,fixture):
    evidence=audit(root,fixture,lock)
    fields(evidence,'compatibility','data','parameters','temporal','engineering','screen','commitment')
    check(evidence['commitment']==lock and evidence['engineering'],'engineering')
    return dict(seal=seal,fixture=fixture is not None,freeze=lock,audit=pin(evidence),
                model=pin(read(root/'model.json')),engineering=True,screen=evidence['screen'],
                new_games=0,promotions=0),evidence


def run(root,seal,fixture):
    check(not any((root/name).exists() for name in ('started.json','STOP.json','receipt.json')),'already started')
    put(root/'started.json',dict(seal=seal,fixture=fixture is not None))
    try:
        if fixture is None:
            sealed(root,seal)
        origin=parent() if fixture is None else fixture['compat']
        before=compatibility(origin,invoke('initial'))
        put(root/'before.json',before)
        rows,wing,split=corpus(fixture)
        x=prefixes(rows[:split])
        y=targets(rows[:split],wing)
        check(len(x)==len(y)==8*split,'fit count')
        # Only anonymous individual tensors and binary outcomes enter either fit process.
        for name in ('primary','replica'):
            trained=invoke('fit',x=x,y=y)
            put(root/(name+'.json'),trained)
        check((root/'primary.json').read_bytes()==(root/'replica.json').read_bytes(),'replica')
        training=read(root/'primary.json')
        model_id=put(root/'model.json',training['model'])
        fitted=read(root/'model.json')
        check(model_id==training['identity'],'model')
        after=compatibility(origin,fitted['weights'])
        check(after==before,'old behavior')
        put(root/'after.json',after)
        # A separate interpreter receives just the frozen model and anonymous features.
        held=prefixes(rows[split:])
        inferred=invoke('infer',model=fitted,identity=model_id,x=held)
        check(inferred['probe']==training['probe'] and inferred['identity']==model_id,'reload')
        pen=put(root/'predictions.json',inferred)
        lock=put(root/'frozen.json',dict(training=pin(training),model=model_id,features=pin(held),
                predictions=pen,before=pin(before),after=pin(after),train_data=pin(dict(x=x,y=y))))
        # Only the scoring process decodes held outcomes, after both forecasts are bound.
        rec,evidence=receipt(root,seal,lock,fixture)
        put(root/'audit.json',evidence)
        return put(root/'receipt.json',rec)
    except Exception as error:
        put(root/'STOP.json',dict(error=str(error),seal=seal))
        raise


def verify(root,seal,fixture):
    if fixture is None:
        sealed(root,seal)
    rec=read(root/'receipt.json')
    expected,ev=receipt(root,seal,rec['freeze'],fixture)
    check(rec==expected and ev==read(root/'audit.json') and not (root/'STOP.json').exists(),'receipt')
    return pin(rec)


def guard(readonly):
    banned={f.__code__ for f in (original.native.start,original.native.native_states,original.native.episode,
               original.handoff.episode,original.handoff.encounter,original.route_native.episode,net.train,net.gradient)}
    if readonly:
        banned.update((invoke.__code__,run.__code__,put.__code__))
    def deny(frame,event,arg):
        if event=='call' and frame.f_code in banned:
            raise RuntimeError('offline only')
    def restricted(event,args):
        if event.startswith('socket.') or event=='os.system':
            raise RuntimeError('offline')
    sys.setprofile(deny)
    sys.addaudithook(restricted)


if __name__=='__main__':
    root,mode,seal=sys.argv[1:]
    check(mode in ('run','verify','fixture','fixture-verify'),'mode')
    guard(mode.endswith('verify'))
    fixture=json.load(sys.stdin) if mode.startswith('fixture') else None
    check((fixture is not None)==mode.startswith('fixture'),'fixture boundary')
    print((verify if mode.endswith('verify') else run)(Path(root),seal,fixture))
