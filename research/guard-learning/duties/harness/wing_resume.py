"""R84 controller. Workers have no file access. No native launch or evaluation path."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness.wing_increment import (ARMS, TRAIN, WEIGHTS, key, encode, digest, export, need, group, inputs, validate)
from harness import wing_increment as worker

ARCHIVE = Path(__file__).resolve().parents[1]/'archives/crew-opposition-native.zip'
OLD = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/room-proxy-20261214-ElHfw4Pc.zip'
INDEX = '6c2ea6d51d680727b3a745efef705769741ad02f8ba1608d2de877431cf52968'
OLD_HASH = '7ab8025eb6908c69e71d47e3fd3b9a5705176d088c81bf4bfdfe75e0812ed031'
OLD_SEAL = '3451d7d1b9b6a59b89fed9ecef938bf2df066c8f1064dfab2f52f165fa1138ae'


def read(path):
    return json.loads(path.read_bytes())


def write(path,data):
    with path.open('xb') as f:
        f.write(data if isinstance(data,bytes) else encode(data))


def call(mode,**payload):
    response = subprocess.run([sys.executable,'-I','-B','-S',worker.__file__],
        input=encode(dict(mode=mode,**payload)),capture_output=True)
    if response.returncode:
        raise ValueError(response.stderr.decode().strip().splitlines()[-1])
    return json.loads(response.stdout)


def checkpoint(path,pin):
    state = read(path)
    validate(state,pin)
    need(path.read_bytes()==encode(state),'noncanonical parent')
    return state


def update(dest,parent,pin,rows,registry):
    """Publish only a validated new checkpoint. Exact replay doesn't even create a folder."""
    cp = checkpoint(parent,pin) if parent else None
    validate(cp,pin)
    batch = group(rows)
    allowed = {str(s):registry.get(str(s)) for s in batch}
    for s,raw in batch.items():
        if cp and str(s) in cp['openings']:
            need(key(raw)==cp['openings'][str(s)],'committed conflict')
        need(allowed[str(s)]==key(raw),'unapproved opening')
    common = dict(cp=cp,pin=pin)
    replay = cp is not None and set(allowed)<=cp['openings'].keys()
    if replay:
        result = call('append',**common,rows=rows,approved=allowed,sealed=None)
        need(result==dict(added=0,scored=0,head=pin,generations=0),'replay changed state')
        return result
    need(not dest.exists(),'destination exists')
    # Only the two private receipt bits are available at the time of this choice.
    selection = call('preview',**common,bits=inputs(rows))
    with TemporaryDirectory(dir=dest.parent) as temp:
        stage = Path(temp)/'staged'
        stage.mkdir()
        write(stage/'preview.json',selection)
        tag = digest((stage/'preview.json').read_bytes())
        need(tag==key(selection),'selection seal')
        result = call('append',**common,rows=rows,approved=allowed,sealed=read(stage/'preview.json'))
        state = result.pop('state')
        validate(state,result['head'])
        need(state['parent']==pin and state['selection']==tag and result['generations']==1,'append identity')
        write(stage/'delta.json',result)
        write(stage/'weights.json',export(state['weights']))
        write(stage/'checkpoint.json',state)
        stage.rename(dest)
    return result


def sources(root,seal):
    need(__debug__ and digest(OLD.read_bytes())==OLD_HASH,'83 archive')
    with ZipFile(OLD) as z:
        need(digest(z.read('sealed.sha256'))==OLD_SEAL,'83 seal')
        for row in z.read('sealed.sha256').decode().splitlines():
            sig,name = row.split()
            need(digest(z.read(name))==sig,'83 file')
        for name in ('room_proxy.py','room_proxy_audit.py'):
            need(Path('harness',name).read_bytes()==z.read(name),'83 offline interface')
    need(digest((root/'sealed.sha256').read_bytes())==seal,'seal')
    for name,folder in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
        for line in (root/name).read_text().splitlines():
            sig,path = line.split(maxsplit=1)
            need(digest((folder/path).read_bytes())==sig,'file binding')
    registry = read(root/'index.json')
    need(key(registry)==INDEX,'approved development registry')
    with ZipFile(ARCHIVE) as z:
        raw = z.read('train.jsonl')
    need(digest(raw)==TRAIN,'training archive')
    rows = list(map(json.loads,raw.splitlines()))
    batches = group(rows)
    need({str(i):key(v) for i,v in batches.items()}==registry and len(rows)==96,'registered content')
    return registry,batches


def independent(root):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.wing_increment_audit',str(root)]))


def evidence(root,seal,audit):
    history = root/'history'
    official = root/'native'
    state = read(official/'checkpoint.json')
    pin = key(state)
    validate(state,pin)
    need(state['parent']==state['version']==WEIGHTS and state['generation']==0 and state['line']=='native'
         and state['approval']==key(audit['approval']) and state['openings']==read(root/'index.json')
         and state['weights']==read(history/'24/weights.json') and state['anchor']==state['weights']['tables']
         and (official/'weights.json').read_bytes()==(history/'24/weights.json').read_bytes(),'import binding')
    expected = dict(added=0,scored=0,head=pin,generations=0)
    checks = read(official/'idempotent.json')
    need(checks==dict(ordered=expected,reverse=expected,unchanged=pin),'replay proof')
    for n in (8,16,24):
        checkpoint(history/str(n)/'checkpoint.json',audit['reference'][n//8-1]['checkpoint'])
    need(audit==read(root/'audit.json'),'reference drift')
    return dict(seal=seal,prior=OLD_HASH,train=TRAIN,index=INDEX,native=pin,weights=WEIGHTS,origin=OLD_SEAL,
                checks=key(checks),audit=key(audit),head=audit['reference'][-1]['checkpoint'],
                history_scores=sum(read(history/str(n)/'delta.json')['scored'] for n in (8,16,24)),
                new_openings=0,new_games=0,promotions=0)


def run(root,seal):
    reg,b = sources(root,seal)
    parent,pin = None,key(None)
    history = root/'history'
    history.mkdir()
    for n in (8,16,24):
        folder = history/str(n)
        part = [r for s in range(16832+n-8,16832+n) for r in b[s]]
        delta = update(folder,parent,pin,part,reg)
        parent,pin = folder/'checkpoint.json',delta['head']
    # Full-file approval is intentionally downstream of all simulated historical commits.
    audit = independent(root)
    write(root/'audit.json',audit)
    with ZipFile(ARCHIVE) as z:
        original = z.read('weights.json')
    need(digest(original)==WEIGHTS,'original version')
    state = call('migrate',weights=json.loads(original),openings=reg,ticket=audit['approval'])
    native = root/'native'
    native.mkdir()
    path = native/'checkpoint.json'
    write(path,state)
    write(native/'weights.json',export(state['weights']))
    frozen = path.read_bytes()
    pin = digest(frozen)
    rows = [r for v in b.values() for r in v]
    checks = {}
    for name,sequence in [('ordered',rows),('reverse',rows[::-1])]:
        checks[name] = update(native/name,path,pin,sequence,reg)
        need(frozen==path.read_bytes() and (native/'weights.json').read_bytes()==original
             and not (native/name).exists(),'non-idempotent import')
    write(native/'idempotent.json',dict(checks,unchanged=pin))
    result = evidence(root,seal,audit)
    need(result['history_scores']==384,'score budget')
    write(root/'receipt.json',result)
    return key(result)


def verify(root,seal):
    reg,b = sources(root,seal)
    need(not (root/'STOP.json').exists(),'stopped')
    audit = independent(root)
    rec = evidence(root,seal,audit)
    need(rec==read(root/'receipt.json') and rec['history_scores']==384,'receipt drift')
    native = root/'native'
    path = native/'checkpoint.json'
    rows = [r for v in b.values() for r in v]
    for name,sequence in [('ordered',rows),('reverse',rows[::-1])]:
        # Strictly no writing, including the no-op path.
        result = call('append',cp=checkpoint(path,rec['native']),pin=rec['native'],rows=sequence,approved=reg,sealed=None)
        need(result==read(native/'idempotent.json')[name] and not (native/name).exists(),'reentry')
    return dict(receipt=key(rec),full_scores=audit['full_scores'],new_scores=0,new_games=0)


if __name__=='__main__':
    root,mode,seal = Path(sys.argv[1]),sys.argv[2],sys.argv[3]
    def offline(event,args):
        if event.startswith('socket.') or event=='os.system':
            raise RuntimeError('offline only')
    sys.addaudithook(offline)
    if mode=='run':
        need(not any((root/d).exists() for d in ('history','native','STOP.json','receipt.json')),'single run')
        try:
            print(run(root,seal))
        except Exception as e:
            write(root/'STOP.json',dict(seal=seal,error=type(e).__name__,reason=str(e)))
            raise
    elif mode=='verify':
        print(json.dumps(verify(root,seal)))
    else:
        raise ValueError('unknown command')
