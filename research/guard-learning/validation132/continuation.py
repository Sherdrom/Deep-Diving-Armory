"""Exercise frozen 129 source/edge on the four actual archive members. No new job or permit."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
STORE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
DEPS = {'source/bridge.py':'8045488c09df0695b399b13493e54e2dcb396f28777445109deefe07ccf33e66',
        'policy110/head.py':'27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba',
        'probe109/policy.json':'3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    sys.path.insert(0,str(ROOT/'code'))
    from recheck import stop_writes,need,enc,read
    sys.addaudithook(stop_writes)
    for name,expected in DEPS.items():
        need(digest(ROOT/'deps'/name)==expected,'129 dependency')
    sys.path.insert(0,str(ROOT/'deps/source'))
    import bridge
    need(Path(bridge.__file__)==ROOT/'deps/source/bridge.py' and
         Path(bridge.head.__file__)==ROOT/'deps/policy110/head.py','bridge import')
    item = read('pair')
    cap,update = item['capture'],item['update']
    need([cap['file'],cap['sha256']]==read('request')['capture'] and
         cap['path']=='evidence/native','wrong capture')
    with bridge.archive(STORE,cap) as z:
        tree = bridge.canon(z.read('evidence/chain/lineage.json'))
        cp = tree['links'][-1]['state']
        s = bridge.source(lambda f:z.read(cap['path']+'/'+f),cp,tree,cap['sha256'],False)
        need(cp==read('parent'), 'different checkpoint')
        need(s['record']==read('request')['grant']['binding'] and s['counts']==[x['draws'] for x in
             read('receipt')['stats']] and s['retired']==read('receipt')['retired'],'different cohort')
    with bridge.archive(ROOT,update) as z:
        paths = update['paths']
        need(set(paths)=={'receipt','model','state','proof'} and len(z.namelist())==4,'members')
        blobs={k:z.read(bridge.clean_name(path)) for k,path in paths.items()}
        for k,raw in blobs.items():
            need(raw==(ROOT/paths[k]).read_bytes(),'member bytes')
        pins={k:bridge.sha(v) for k,v in blobs.items()}
        receipt,proof = [bridge.canon(blobs[k]) for k in ('receipt','proof')]
        need(receipt['updates']==1 and receipt['proof']==pins['proof'] and
             receipt['status']=='PASS' and proof['binding']['grant']==s['record'], 'not a new step')
        link = bridge.edge(cp,s,bridge.canon(blobs['state']),bridge.canon(blobs['model']),update['sha256'],pins)
    u = link['update']
    return enc(dict(source=s,update=u,memberHashes=pins,updates=1,edge=bridge.key([s,u])))


if __name__=='__main__':
    sys.stdout.buffer.write(verify())
