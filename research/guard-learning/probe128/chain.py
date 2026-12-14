"""Reconstruct all three approved native hops, without any optimizer call."""
import json,sys,hashlib
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').exists() else HERE.parent/'probe120'))
from contract import key,sha,read,pin,write,need,encode
PARENT='bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9'
MODEL='5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01'
BASE='probe119-pass-20261214-8lH04Ivf'
UPDATE='native-positive-120V-YpbbsEEG'
GAME='15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83'
TRAIN='7764d9969306fa9eeac11518d74d5c5f40ea6cc0bb9495e404267ea13aac599a'
R119='46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff'
R120='2144de58486c69fa686d48286649ef036d81af31a20af22b6f4bebdc74f3f74c'
ALGO='382b61fa1c8d1cbf13f00186e57757ace9fa739dc2776b78a3598f688b9f760f'

def link(old,cp,s,archive,receipt):
    u=dict(kind='native',archive=archive,receipt=receipt,source=key(s),previous=key(old),parent=old['policy'],
           oldVelocity=key(old['velocity']),state=key(cp),policy=cp['policy'],velocity=key(cp['velocity']),
           optimizer=key(cp['optimizer']),step=cp['step'],seed=cp['seed'],start=old['cursor'],next=cp['cursor'])
    return dict(source=s,update=u,model=cp['model'],state=cp)

def provenance(z,b,p):
    release=read(b/'source/release.json')
    archives=dict(release['archives'],**{BASE:GAME,UPDATE:TRAIN})
    receipts=dict(release['receipts'],**{BASE:R119,UPDATE:R120})
    tree=read(b/'lineage.json')
    def fetch(name,*paths):
        with ZipFile(z/(name+'.zip')) as pack:
            prefix='' if 'receipt.json' in pack.namelist() else name+'/'
            return [json.loads(pack.read(prefix+path+'.json')) for path in paths]
    for name,h in archives.items():
        with ZipFile(z/(name+'.zip')) as pack:
            loc='receipt.json' if 'receipt.json' in pack.namelist() else name+'/receipt.json'
            need(pin(z/(name+'.zip'))==h and sha(pack.read(loc))==receipts[name],name)
    need(pin(b/'receipt.json')==R119 and pin(p/'receipt.json')==R120,'receipt')
    root,model,final=fetch(release['root'],'primary/state-8','primary/model-8','finish')
    need(root==tree['root'] and root['model']==model and key(root)==final['final'],'finish.final')
    prior=root
    edges=[]
    originals={}
    for i,(game,update) in enumerate([(x['game'],x['update']) for x in release['edges']]+[(BASE,UPDATE)]):
        r,bindings,episode,old,m,jobs=fetch(game,'receipt','bindings','episode','state','policy','jobs')
        step=str(i+9)
        u,cp,policy,proof=fetch(update,'receipt','state-'+step,'model-'+step,'optimizer-proof')
        t=proof['binding']
        need(r['status']==u['status']=='PASS' and not r['authorized'] and r['updates']==0 and u['updates']==1
             and not u['activeAuthorization'] and t['archive']==u['source']==archives[game] and t['source']=='native'
             and t['grant']==key(bindings)==u['grant'] and t['receipt']==key(r)==bindings['entries'][0]['receipt']
             and t['record']==key(episode)==r['record']==bindings['entries'][0]['record'] and t['game']==r['episode']==u['episode']
             and t['anchor']==key(old)==key(prior) and key(m)==prior['policy']==t['policy'] and
             u['cursor']==[old['cursor'],cp['cursor']] and cp['cursor']==t['next']==r['decoded']['next']
             and cp['step']==t['step']==i+9 and key(cp)==u['checkpoint'] and key(policy)==u['model']==cp['policy']
             and cp['model']==policy and r['reward']==u['reward'],'native binding '+step)
        if i:
            need(u['priorReceipt']==edges[-1]['update']['receipt'] and u['sourceReceipt']==key(r),'upstream')
        s=dict(kind='native',episode=r['episode'],job=key([dict(jobs[0],episode='p117-27255-01')]),
               archive=archives[game],receipt=key(r),record=key(episode),state=key(old),policy=key(m),
               start=r['decoded']['start'],draws=r['decoded']['draws'])
        edges.append(link(old,cp,s,archives[update],key(u)))
        for doc in (r,u):originals[key(doc)]=doc
        prior=cp
    need(edges[:2]==tree['links'] and key(prior)==PARENT and key(prior['model'])==MODEL and
         prior['step']==11 and prior['cursor']==229 and prior['seed']==110 and
         pin(p/'state-11.json')==PARENT and pin(p/'model-11.json')==MODEL,'real parent')
    tree['links']=edges
    return tree,originals

def verify(p,pins):
    import lineage
    trust=dict(edges=dict.fromkeys(pins,'native'))
    tree,prev,state,seen,test,receipts=lineage.walk(p/'chain',trust)
    need(not test and len(receipts)==6 and len(tree['links'])==len(pins)==3 and
         [key([x['source'],x['update']]) for x in tree['links']]==pins and key(state)==PARENT
         and state['policy']==MODEL and state['step']==11 and state['cursor']==229,'lineage')
    for x in tree['links']:
        s,u=x['source'],x['update']
        a,b=read(receipts[s['receipt']]),read(receipts[u['receipt']])
        need(a['record']==s['record'] and a['episode']==s['episode']==b['episode'] and
             a['status']==b['status']=='PASS' and a['decoded']['draws']==s['draws'] and
             b['source']==s['archive'] and b['checkpoint']==u['state'] and b['model']==u['policy']
             and b['cursor']==[u['start'],u['next']] and b['updates']==1 and not b['activeAuthorization'],'source receipt')
    return tree,prev,state
