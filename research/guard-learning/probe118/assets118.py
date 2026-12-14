"""Assemble normalized evidence from the four already checked archives and two hand-authored fixture branches."""
import sys,os,json,copy
from pathlib import Path
from lineage import BASE,ROOT,KNOWN,JOB,encode,digest,sha,get,write,need,transition,description
A='probe115-pass-20261214-JN9StBSI'
V='team-feedback-116V-cQUVwmb9'
F='probe117-pass-20261214-OpTZKo3I'
R='policy110-20261214-8FdRtjJx'
ARCH={A:'01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75',
      V:'0e0a62e3e99a5cfb9701c70acf82b7c61992f59ed5ec10a4cd45fc085025489c',
      F:'c040bbcdcae409bb637259800dcf1ebbe26a8d00e692d7fc50d095e65724d6d2',
      R:'0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996'}
RECEIPTS={A:'0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb',
          V:'74f278aaba54ed3baf6dcc1d7f93980853a5d1675a87b55b7eab34c91a9d7068',
          F:'fb56582d4bb3fd056f955aeffb2ee4b137e528bd3d6680c5af4d00757c33294a',
          R:'e01bed9357ac39b51cd03dc696ebd5246e18f076fac999b6b090568404b64d91'}
TAGS=('a10','b10','a11','reload')
def pack(old,cp,s,archive,receipt):
    u=dict(kind=s['kind'],source=digest(s),archive=archive,receipt=receipt,previous=digest(old),
        parent=old['policy'],oldVelocity=digest(old['velocity']),state=digest(cp),policy=cp['policy'],
        velocity=digest(cp['velocity']),optimizer=digest(old['optimizer']),step=cp['step'],
        seed=cp['seed'],start=old['cursor'],next=cp['cursor'])
    transition(old,cp,s,u,cp['model'])
    return dict(source=s,update=u,state=cp,model=cp['model'])

def handwritten(old,tag,count,weight,velocity,proof):
    # Deliberately assigned numbers. No training data, gradient, optimization or rollout.
    model=dict(old['model'],step=old['step']+1,parent=old['policy'],
               theta=old['model']['theta'][:56]+[weight,0.,0.,0.,0.,0.,0.,0.])
    cp=dict(old,model=model,previous=digest(old),policy=digest(model),step=model['step'],
            velocity=[velocity]*64,cursor=old['cursor']+count)
    episode='fixture-handwritten-'+tag
    mock=dict(schema='fixture-source/1',episode=episode,parent=digest(old),start=old['cursor'],draws=count)
    out=dict(schema='fixture-update/1',episode=episode,source=digest(mock),state=digest(cp),updates=0)
    for x in (mock,out):proof[digest(x)]=x
    s=dict(kind='fixture',episode=episode,job=JOB,state=digest(old),policy=old['policy'],start=old['cursor'],
           draws=count,record=digest([tag,'no-game']),receipt=digest(mock),archive=digest([tag,'fixture-source']))
    return pack(old,cp,s,digest([tag,'fixture-update']),digest(out))

def evidence(t):
    for key in ARCH:
        need(sha((t/key/'receipt.json').read_bytes())==RECEIPTS[key],key)
    old=get(t/R/'primary/state-8.json')
    need(digest(old)==get(t/R/'finish.json')['final']==ROOT and digest(get(t/R/'primary/model-8.json'))==BASE
         and get(t/A/'state.json')==old and digest(get(t/A/'policy.json'))==BASE,'finish.final')
    cp=get(t/V/'state-9.json')
    v=get(t/V/'receipt.json')
    d=get(t/A/'receipt.json')
    f=get(t/F/'receipt.json')
    b=get(t/V/'optimizer-proof.json')['binding']
    g=get(t/A/'bindings.json')
    for name in ('once','claim','audit-lock','optimizer-proof','state-9','model-9'):
        need(v['files'][name+'.json']==sha((t/V/(name+'.json')).read_bytes()),'prior update file')
    need(v['source']==b['archive']==ARCH[A] and v['grant']==digest(g)==b['grant'] and
         b['anchor']==g['state']==ROOT and b['policy']==g['policy']==BASE and
         b['receipt']==digest(d)==g['entries'][0]['receipt'] and b['record']==d['record']==g['entries'][0]['record']
         and b['game']==d['episode']==v['episode']=='p115-27255-01' and v['step']==[8,9] and
         v['cursor']==[160,204] and d['decoded']['draws']==44 and b['next']==204 and
         v['updates']==1 and v['activeAuthorization'] is False and v['status']==d['status']=='PASS','update evidence')
    need(digest(cp)==KNOWN==v['checkpoint']==digest(get(t/F/'state.json')) and
         digest(get(t/V/'model-9.json'))==cp['policy']==v['model']==digest(get(t/F/'policy.json'))==
         '3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e','real child')
    jobs=get(t/F/'jobs.json')
    need(digest(jobs)==JOB and [dict(get(t/A/'jobs.json')[0],episode='p117-27255-01')]==jobs
         and f['behaviorPlan']==digest(get(t/F/'plan.json'))=='95e6d8a8afa070163bb8894af57452227766a345fd892ff6ce8acf4e82ef9bad'
         and f['freeze']==sha((t/F/'freeze.json').read_bytes())=='8eab57fa4d2c093d22ea95a8f5ca2a516545d899229ddcb71c5b7908e92693e1'
         and f['record']==sha((t/F/'episode.json').read_bytes())=='d8ddb2fdedc9a89923f681cf5df9f0076e328a836876443bff9b76a042d12d61'
         and f['decoded']['start']==204 and f['decoded']['next']==212 and f['updates']==0 and not f['authorized'],'spent collection')
    s=dict(kind='native',episode=d['episode'],job=JOB,archive=ARCH[A],receipt=digest(d),record=d['record'],
           state=ROOT,policy=BASE,start=d['decoded']['start'],draws=d['decoded']['draws'])
    nine=pack(old,cp,s,ARCH[V],digest(v))
    proof={digest(d):d,digest(v):v}
    a=handwritten(cp,'a10',7,2.75,.03125,proof)
    b10=handwritten(cp,'b10',7,-2.75,-.03125,proof)
    deep=handwritten(a['state'],'a11',5,-1.25,.0625,proof)
    paths=dict(native=[nine],a10=[nine,a],b10=[nine,b10],a11=[nine,a,deep])
    auth=dict(schema='lineage-release/1',root=ROOT,job=jobs[0],edges={},fixture=[],native=[])
    trees={}
    for tag,hops in paths.items():
        tree=trees[tag]=dict(schema='six-lineage/1',root=old,links=hops)
        for link in hops:
            auth['edges'][digest([link['source'],link['update']])]=link['source']['kind']
        if tag!='native':
            _,r=description(tree,hops[-1]['state'],auth,'fixture-118-'+tag,True)
            auth['fixture'].append(digest(r))
    return auth,trees,proof

def prepare(t):
    auth,trees,proof=evidence(t)
    for tag,tree in trees.items():
        p=t/'inputs'/tag
        (p/'receipts').mkdir(parents=True)
        for h in tree['links']:
            for k in ('source','update'):
                v=h[k]['receipt']
                write(p/'receipts'/(v+'.json'),proof[v])
        write(p/'lineage.json',tree)
        write(p/'authority.json',auth)
    print(digest(auth),auth['fixture'])

if __name__=='__main__':prepare(Path(sys.argv[1]))
