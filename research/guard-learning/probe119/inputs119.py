"""Construct an unapproved 118 draft from independently pinned native records, then compare a separate release."""
import sys, json, shutil, subprocess
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'probe118'
sys.path.insert(0,str(OLD))
import lineage as h
from assets118 import pack
from lineage import need,sha,digest,get,write

def originals(t,r):
    archives=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
    for name,expected in r['archives'].items():
        path=archives/(name+'.zip')
        need(sha(path.read_bytes())==expected,'ZIP '+name)
        with ZipFile(path) as z:
            prefix='' if 'receipt.json' in z.namelist() else name+'/'
            need(sha(z.read(prefix+'receipt.json'))==r['receipts'][name] and
                 (t/name/'receipt.json').read_bytes()==z.read(prefix+'receipt.json'),name)
            if name==r['history']:
                for k,v in json.loads(z.read(prefix+'source-files.json')).items():
                    need(sha((OLD/k).read_bytes())==v,k)
            if name==r['template']:
                for f in (HERE.parent/'probe117').iterdir():
                    rel=f.name if f.name in ['README.md','report117.py'] else 'source/'+f.name
                    need(f.read_bytes()==z.read(prefix+rel),rel)
    history=get(t/r['history']/'history.json')
    for k in ('archives','receipts'):
        need(all(r[k][a]==b for a,b in history[k].items()),'history '+k)

def assemble(t,r):
    originals(t,r)
    src=t/'draft-input'
    (src/'receipts').mkdir(parents=True)
    root=t/r['root']
    old=get(root/'primary/state-8.json')
    need(digest(old)==get(root/'finish.json')['final']==h.ROOT and
         old['policy']==digest(get(root/'primary/model-8.json'))==h.BASE,'finish.final')
    tree=dict(schema='six-lineage/1',root=old,links=[])
    job,=get(t/r['template']/'jobs.json')
    authority=dict(schema='lineage-release/1',root=h.ROOT,job=job,edges={},fixture=[],native=[])
    previous=None
    for edge in r['edges']:
        a,v=edge['game'],edge['update']
        p,q=t/a,t/v
        d,u=get(p/'receipt.json'),get(q/'receipt.json')
        g=get(p/'bindings.json')
        b=get(q/'optimizer-proof.json')['binding']
        step=str(old['step']+1)
        for k in ['state-'+step,'model-'+step,'optimizer-proof','claim','once','audit-lock']:
            need(sha((q/(k+'.json')).read_bytes())==u['files'][k+'.json'],k)
        cp=get(q/('state-'+step+'.json'))
        need(get(q/('model-'+step+'.json'))==cp['model'] and cp['policy']==u['model'] and
             digest(cp)==u['checkpoint'] and u['source']==b['archive']==r['archives'][a] and
             u['grant']==digest(g)==b['grant'] and b['source']=='native' and
             g['state']==b['anchor']==digest(old)==digest(get(p/'state.json')) and
             g['policy']==b['policy']==old['policy']==digest(get(p/'policy.json')) and
             g['entries'][0]['receipt']==b['receipt']==digest(d) and
             g['entries'][0]['record']==b['record']==d['record']==sha((p/'episode.json').read_bytes()) and
             b['game']==d['episode']==u['episode'] and b['step']==cp['step'] and
             b['next']==d['decoded']['next']==cp['cursor'] and u['cursor']==[old['cursor'],cp['cursor']] and
             u['step']==[old['step'],cp['step']] and d['reward']==u['reward'] and
             d['updates']==0 and d['authorized'] is False and d['status']==u['status']=='PASS' and
             u['updates']==1 and not u['activeAuthorization'],'historical grant '+v)
        if previous:
            need(u['priorReceipt']==previous and u['parent']==old['policy'] and
                 u['previous']==digest(old) and u['sourceReceipt']==digest(d),'upstream update')
        previous=digest(u)
        need(get(p/'jobs.json')==[dict(job,episode=d['episode'])],'scenario')
        s=dict(kind='native',episode=d['episode'],job=h.JOB,archive=r['archives'][a],receipt=digest(d),
               record=d['record'],state=digest(old),policy=old['policy'],start=d['decoded']['start'],draws=d['decoded']['draws'])
        link=pack(old,cp,s,r['archives'][v],digest(u))
        need(digest([s,link['update']])==edge['pin'],'reviewed edge')
        tree['links'].append(link)
        authority['edges'][edge['pin']]='native'
        for receipt in [d,u]:write(src/'receipts'/(digest(receipt)+'.json'),receipt)
        old=cp
    need(digest(tree)==r['lineage'] and digest(authority)==r['draft'] and
         digest(old)==r['state'] and old['policy']==r['model'],'independent draft pins')
    write(src/'authority.json',authority)
    write(src/'lineage.json',tree)
    tool=t/'draft-tool'
    for f in ('source/lineage.py','policy110/head.py','probe109/policy.json'):
        (tool/f).parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(OLD/'lineage.py' if f.startswith('source') else OLD.parent/f,tool/f)
    (tool/'source/authority.sha256').write_text(r['draft']+'\n')
    def cli(*args):
        return subprocess.check_output([sys.executable,'-I','-B',tool/'source/lineage.py',*args],timeout=10).decode().strip()
    n=r['native']
    out=t/'draft'
    need(cli('draft',src,n['episode'],out)=='DRAFT_ONLY '+n['plan'] and
         cli('inspect',out,n['plan']).startswith('CHECK_ONLY ') and digest(get(out/'jobs.json'))==n['jobs'],'118 draft')
    print('draft checked',get(out/'plan.json'))
    return tree,authority

def publish(t,r):
    tree=get(t/'draft/lineage.json')
    auth=get(t/'draft/authority.json')
    need(digest(tree)==r['lineage'] and digest(auth)==r['draft'],'draft drift')
    for test in (False,True):
        scope='fixture' if test else 'native'
        data=r[scope]
        jobs,plan=h.description(tree,tree['links'][-1]['state'],auth,data['episode'],test)
        release=dict(auth,**{scope:[data['plan']]})
        need(digest(plan)==data['plan'] and digest(jobs)==data['jobs'] and digest(release)==data['authority'],'release '+scope)
        p=t/('fixture-request' if test else 'request')
        shutil.copytree(t/'draft',p,ignore=shutil.ignore_patterns('jobs.json','plan.json','authority.json'))
        for name,obj in [('jobs',jobs),('plan',plan),('authority',release)]:write(p/(name+'.json'),obj)
        print(scope,digest(release),digest(plan))

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    t=Path(sys.argv[1])
    r=json.loads((HERE/'release.json').read_bytes())
    need(sys.argv[2:] in (['draft'],['publish']),'ROOT draft|publish')
    if sys.argv[2]=='draft':assemble(t,r)
    else:publish(t,r)
