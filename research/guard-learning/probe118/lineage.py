"""Canonical, data-only plans. External trust is installed next to the reader, never taken from a draft."""
import hashlib,json,re,sys
from pathlib import Path
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'policy110'))
import head
from head import encode,digest,need,sha,write

ROOT='46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'
BASE='845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6'
JOB='9f27cccc9593b6262d920de17278bc2de042f03800af3d37b45f2e4429b88baf'
OLD='a578ed5d5fcee05285f698c74e6321e98572834bf18565162191010fb8b56349'
KNOWN='5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749'
CLOSED={'p115-27255-01','p117-27255-01'}
B=SimpleNamespace()

def get(f):
    data=f.read_bytes()
    obj=json.loads(data,object_pairs_hook=head.strict)
    need(encode(obj)==data,'noncanonical '+f.name)
    return obj

def fields(obj,names):
    need(type(obj) is dict and set(obj)==set(names.split()),'schema '+names)

def authority(p):
    trust=get(p/'authority.json')
    need((HERE/'authority.sha256').read_text()==digest(trust)+'\n','untrusted authority')
    fields(trust,'schema root job edges fixture native')
    need(trust['schema']=='lineage-release/1' and trust['root']==ROOT and digest([trust['job']])==JOB
         and trust['native']==[],'offline release')
    return trust

def transition(old,cp,source,update,model):
    fields(source,'kind episode archive receipt record job state policy start draws')
    fields(update,'kind archive receipt source previous parent oldVelocity state policy velocity optimizer step seed start next')
    head.restore(cp,digest(cp))
    need(type(cp['velocity']) is list and len(cp['velocity'])==64 and
         encode(cp['optimizer'])==encode(old['optimizer']) and type(cp['seed']) is int and
         cp['seed']==old['seed']==110 and cp['step']==old['step']+1 and cp['step']<2**31,'step or optimizer')
    need(encode(cp['model'])==encode(model) and cp['policy']==digest(model)!=OLD and
         model['parent']==old['policy'] and cp['previous']==digest(old),'parent or nested model')
    need(source['kind'] in ('native','fixture') and type(source['episode']) is str and
         source['episode'].startswith('fixture-')==(source['kind']=='fixture') and
         all(head.valid_sha(d[k]) for d in (source,update) for k in ['archive','receipt']) and
         head.valid_sha(source['record']) and source['job']==JOB,'provenance')
    need(source['state']==digest(old) and source['policy']==old['policy'] and
         type(source['start']) is int and source['start']==old['cursor'] and type(source['draws']) is int and
         1<=source['draws'] and old['cursor']+source['draws']==cp['cursor']<2**63-1,'draw interval')
    expected=dict(kind=source['kind'],archive=update['archive'],receipt=update['receipt'],source=digest(source),
        previous=digest(old),parent=old['policy'],oldVelocity=digest(old['velocity']),state=digest(cp),
        policy=digest(model),velocity=digest(cp['velocity']),optimizer=digest(old['optimizer']),
        step=cp['step'],seed=cp['seed'],start=old['cursor'],next=cp['cursor'])
    need(encode(update)==encode(expected),'update binding')

def walk(p,trust):
    tree=get(p/'lineage.json')
    fields(tree,'schema root links')
    need(tree['schema']=='six-lineage/1' and digest(tree['root'])==ROOT and
         type(tree['links']) is list and tree['links'],'root')
    old=tree['root']
    head.restore(old,ROOT)
    need(old['policy']==BASE,'base policy')
    seen=set()
    test=False
    proof={}
    for j,hop in enumerate(tree['links']):
        fields(hop,'source update model state')
        s,u,cp,m=[hop[k] for k in ('source','update','state','model')]
        transition(old,cp,s,u,m)
        need(s['episode'] not in seen,'source replay')
        seen.add(s['episode'])
        need(not test or s['kind']=='fixture','fixture contamination')
        test|=s['kind']=='fixture'
        need(j or digest(cp)==KNOWN and not test,'first child')
        need(trust['edges'].get(digest([s,u]))==s['kind'],'unreviewed edge '+str(j))
        for item in (s,u):
            h=item['receipt']
            f=p/'receipts'/(h+'.json')
            need(h not in proof and sha(f.read_bytes())==h,'missing or reused receipt')
            proof[h]=f
        parent,old=old,cp
    return tree,parent,old,seen,test,proof

def description(tree,leaf,trust,game,fixture):
    need(type(game) is str and re.fullmatch('[A-Za-z0-9_-]{1,80}',game) and game not in CLOSED and
         game.startswith('fixture-')==fixture,'game or scope')
    jobs=[dict(trust['job'],episode=game)]
    return jobs,dict(schema='probe-plan/118',scope='fixture' if fixture else 'native',
        source='fixture-handwritten' if fixture else 'native-reviewed',episode=game,job=digest(jobs),
        lineage=digest(tree),depth=len(tree['links']),state=digest(leaf),model=leaf['policy'],
        previous=leaf['previous'],parent=leaf['model']['parent'],step=leaf['step'],seed=leaf['seed'],cursor=leaf['cursor'])

def draft(src,game,out):
    trust=authority(src)
    tree,parent,leaf,seen,test,proof=walk(src,trust)
    need(game not in seen,'reused key')
    jobs,plan=description(tree,leaf,trust,game,test)
    out.mkdir(mode=0o700)
    for name,obj in [('jobs',jobs),('plan',plan),('parent',parent),('policy',leaf['model']),('state',leaf),
                     ('lineage',tree),('authority',trust)]:
        write(out/(name+'.json'),obj)
    (out/'receipts').mkdir()
    for h,f in proof.items():(out/'receipts'/(h+'.json')).write_bytes(f.read_bytes())
    return digest(plan)

def inspect(p,pin):
    trust=authority(p)
    tree,parent,leaf,seen,test,_=walk(p,trust)
    plan=get(p/'plan.json')
    need(digest(plan)==pin,'external plan pin')
    need(plan['episode'] not in seen,'reused key')
    jobs,expected=description(tree,leaf,trust,plan['episode'],test)
    need(encode(plan)==encode(expected) and encode(get(p/'jobs.json'))==encode(jobs),'plan')
    for name,obj in [('parent',parent),('policy',leaf['model']),('state',leaf)]:
        need(encode(get(p/(name+'.json')))==encode(obj),'detached '+name)
    return plan

def gate(p,fixture):
    pin=sha((p/'plan.json').read_bytes())
    r=inspect(p,pin)
    need(r['scope']==('fixture' if fixture else 'native'),'scope')
    need(fixture and pin in authority(p)['fixture'],'no execution grant')
    return r,pin

def bind(p,fixture):
    r,pin=gate(p,fixture)
    need(not vars(B) or pin==B.pin,'one plan per process')
    vars(B).update(r,pin=pin)
    return B

def check(p,fixture):
    need(vars(B) and gate(p,fixture)[1]==B.pin,'session drift')

def cli(args):
    if len(args)==4 and args[0]=='draft':
        return 'DRAFT_ONLY '+draft(Path(args[1]),args[2],Path(args[3]))
    if len(args)==3 and args[0]=='inspect':
        return 'CHECK_ONLY '+json.dumps(inspect(Path(args[1]),args[2]),sort_keys=True)
    if len(args)==3 and args[0]=='gate' and args[2] in ('native','fixture'):
        return 'FIXTURE_ONLY '+gate(Path(args[1]),args[2]=='fixture')[1]
    raise ValueError('draft INPUT NEW_KEY OUT | inspect DIR PIN | gate DIR native|fixture')

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    print(cli(sys.argv[1:]))
