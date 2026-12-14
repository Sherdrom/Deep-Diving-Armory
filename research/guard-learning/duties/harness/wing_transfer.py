"""One historical leave-one-map-out comparison, separated from native import."""
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from harness import maps,native,wing_increment as w,wing_increment_audit as old,wing_structure as core
from harness.wing_structure import need,encode,key

SOURCE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-increment-20261214-dZCTdphf.zip'
ARCHIVE = '87c362658daa82cba693af59c84456239bbc62d252fd6d78eb753a3fa2159f9d'
SEAL = '688eb1e89aad47fc40882c5dff7a7dadb291930ffd32d9a5b7846ba20e70927b'
RECEIPT = '03438f6ffa896582c9c4079ad583324da3af509e9fac0bed1216db44d8d567ff'
MAPS = {'deep_close_combat_4':'132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0',
        'deep_meet_on_the_battleground':'5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8'}
TAGS = ('A','B')


class NativeArchive(ZipFile):
    def open(self,name,*args,**kw):
        need(name in ('wing.py','trial.py','matches.py','wing.dll','train.jsonl','weights.json'),'not development')
        return super().open(name,*args,**kw)


def read(path):
    return json.loads(path.read_bytes())


def write(path,data):
    with path.open('xb') as f:
        f.write(encode(data))
    return w.digest(path.read_bytes())


def guard(readonly):
    forbidden = {fn.__code__ for fn in (native.start,native.native_states,native.episode,old.handoff.episode,
                                         old.handoff.encounter,old.route_native.episode)}
    if readonly:
        forbidden.update(fn.__code__ for fn in (call,experiment,core.fit,core.migration))
    def check(frame,event,arg):
        if event=='call' and frame.f_code in forbidden:
            raise RuntimeError('execution blocked')
    def offline(event,args):
        if event.startswith('socket.') or event=='os.system':
            raise RuntimeError('offline')
    sys.setprofile(check)
    sys.addaudithook(offline)


def inputs():
    need(__debug__ and w.digest(SOURCE.read_bytes())==ARCHIVE,'84 source')
    with ZipFile(SOURCE) as z:
        need(w.digest(z.read('sealed.sha256'))==SEAL and w.digest(z.read('receipt.json'))==RECEIPT,'84 bindings')
        for row in z.read('sealed.sha256').decode().splitlines():
            digest,name = row.split()
            need(w.digest(z.read(name))==digest,'84 manifest')
        source_lines = z.read('source.sha256').decode().splitlines()
        for name,digest in MAPS.items():
            need(digest+'  ../../../sub/'+name+'.sub' in source_lines,'prior layout pin')
        receipt = json.loads(z.read('receipt.json'))
        raw_parent = z.read('native/checkpoint.json')
        need(w.digest(raw_parent)==core.PARENT,'checkpoint bytes')
        cp = json.loads(raw_parent)
        w.validate(cp,core.PARENT)
        need(receipt['native']==key(cp) and receipt['seal']==SEAL and receipt['train']==w.TRAIN and
             receipt['weights']==cp['version']==cp['parent']==w.WEIGHTS and receipt['index']==key(cp['openings'])
             and cp['line']=='native' and not cp['generation'],'native identity')
        prior = z.read('native/weights.json')
        need(prior==w.export(cp['weights']) and Path(w.__file__).read_bytes()==z.read('wing_increment.py')
             and Path(old.__file__).read_bytes()==z.read('wing_increment_audit.py'),'source interfaces')
    for name,digest in MAPS.items():
        need(w.digest((maps.ROOT/(name+'.sub')).read_bytes())==digest,'map identity')
    with NativeArchive(old.pb.ARCHIVE) as z:
        data = z.read('train.jsonl')
        need(w.digest(data)==w.TRAIN and z.read('weights.json')==prior,'original source')
        wing = old.reference(z)
    groups = w.group(list(map(json.loads,data.splitlines())))
    need({str(s):key(r) for s,r in groups.items()}==cp['openings'] and list(groups)==list(wing.TRAIN),'openings')
    need(len(groups)==24 and cp['weights']['stable']==list(groups),'cohort coverage')
    return cp,groups,wing


def graph(name):
    ids,nodes = maps.waypoints(name,centered=True)
    links = maps.rooms(name,centered=True)
    mapped = {row[0] for row in nodes.values()}
    need(len(set(ids))==len(ids)==len(links),'room mapping')
    return {k:sorted(ids[i] for i in links[j]) for j,k in enumerate(ids) if j in mapped}


def observation(r,links):
    bits = w.observe(r)
    need(r['trace'][0][0]==0,'first frame')
    out = []
    for j,(seat,where) in enumerate((('resident','elite'),('hunter','hunter'))):
        origin = r['fixture'][where]
        actor = r['trace'][0][1][str(r['ids'][j])]
        post = re.findall(r'\bpost=(\d+)\b',r['receipts'][seat])
        need(post==[str(origin)] and not actor['removed'] and actor['hull']==origin and
             origin in links and origin not in links[origin],'post or map')
        out.append([int(bits[j]),int(len(set(links[origin]))>=2)])
    return out


def dataset(groups,wing):
    links = {name:graph(name) for name in MAPS}
    data = {k:[] for k in TAGS}
    features = []
    for s,batch in groups.items():
        name = batch[0]['fixture']['layout']
        label = TAGS[list(MAPS).index(name)]
        readings = [observation(r,links[name]) for r in batch]
        need(len(set(map(key,readings)))==1 and len({key(old.pb.loadout(r)) for r in batch})==1,'four-arm match')
        obs = readings[0]
        labels = {}
        for r in batch:
            need(wing.verify(r,None)[0]==[x[0] for x in obs],'role bits')
            labels[r['arm']] = w.score(r)
        data[label].append([obs,labels])
        features.append([s,label,obs,[len(links[name][batch[0]['fixture'][k]]) for k in ('elite','hunter')]])
    need([len(v) for v in data.values()]==[12,12],'map split')
    return data,features


def call(op,**payload):
    p = subprocess.run([sys.executable,'-I','-B','-S',core.__file__],input=encode(dict(op=op,**payload)),
                       capture_output=True)
    if p.returncode:
        raise ValueError(p.stderr.decode().strip().splitlines()[-1])
    return json.loads(p.stdout)


def experiment(dest,data,features,cp,fixture=False):
    dest.mkdir()
    write(dest/'mapping.json',features)
    # A fold process never receives the other map or the original parent.
    seals = {}
    for train,hold in [('B','A'),('A','B')]:
        fold = dest/hold
        fold.mkdir()
        fitted = call('fit',batch=data[train])
        model = fitted['models']
        need([m['source'] for m in model]==[key(data[train])]*2,'fold input identity')
        seals[hold] = dict(fit=write(fold/'fit.json',fitted),models=list(map(key,model)))
    write(dest/'models.json',seals)
    for hold in TAGS:
        fold = dest/hold
        frozen = read(fold/'fit.json')
        need(key(frozen)==seals[hold]['fit'],'freeze')
        blind = [x for x,_ in data[hold]]
        picks = call('predict',models=frozen['models'],ids=seals[hold]['models'],views=blind)
        seals[hold]['choices'] = write(fold/'choices.json',picks)
    lock = write(dest/'frozen.json',seals)
    # The held outcome lookup is deferred to the separate audit process. Import cannot inform either fit.
    full = data['A']+data['B']
    migrated = call('synthetic' if fixture else 'migrate',batch=full,cp=cp,digest=key(cp) if fixture else core.PARENT)
    write(dest/'migration.json',migrated)
    legacy = read(dest/'migration.json')
    results = call('deploy',model=legacy['model'],pin=migrated['identity'])
    write(dest/'fallback.json',results)
    return lock


def verify_seal(root,seal):
    need(__debug__ and w.digest((root/'sealed.sha256').read_bytes())==seal,'seal')
    for filename,base in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
        for row in (root/filename).read_text().splitlines():
            h,name = row.split(maxsplit=1)
            need(w.digest((base/name).read_bytes())==h,'changed '+name)


def report(root,seal,lock):
    result = subprocess.check_output([sys.executable,'-B','-m','harness.wing_structure_audit',str(root),lock])
    audit = json.loads(result)
    return audit,dict(seal=seal,archive=ARCHIVE,prior=RECEIPT,parent=core.PARENT,maps=MAPS,train=w.TRAIN,
         evidence=key(audit),frozen=lock,migration=key(read(root/'experiment/migration.json')),
         preserved=audit['preserved'],screen=audit['screen'],new_games=0,new_maps=0,writes_to_league=0)


def command(root,mode,seal):
    if mode=='verify':
        verify_seal(root,seal)
        rec = read(root/'receipt.json')
        audit,expected = report(root,seal,rec['frozen'])
        need(rec==expected and audit==read(root/'audit.json') and not (root/'STOP.json').exists(),'evidence drift')
        return dict(receipt=key(rec),preserved=rec['preserved'],screen=rec['screen'],games=0)
    need(mode=='run' and not any((root/f).exists() for f in ('experiment','receipt.json','STOP.json')),'single batch')
    try:
        verify_seal(root,seal)
        cp,groups,wing = inputs()
        data,features = dataset(groups,wing)
        lock = experiment(root/'experiment',data,features,cp)
        audit,rec = report(root,seal,lock)
        write(root/'audit.json',audit)
        return write(root/'receipt.json',rec)
    except Exception as e:
        write(root/'STOP.json',dict(error=type(e).__name__,reason=str(e),seal=seal))
        raise


if __name__=='__main__':
    guard(sys.argv[2]=='verify')
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:])))
