"""Recompute the inventory, trace accounting and acceptance from evidence only."""
import ast
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from project import *
from inventory import fields

ORDER = ('engine-meta physics-meta fifo sliced post-queue cut-link post-cut dormant cctor-count exact '
         'other-object weak weak-table dependent array-rank excluded derived base-read images wrong-image '
         'different-instance boxed two-roots replaced-edge depth read-cap later-round end').split()
MATCH = {'sliced':['Small'],'exact':['First'],'base-read':['CharacterList'],
         'different-instance':['First'],'boxed':['Second'],'two-roots':['First','Second' ]}

def historical_gate(z):
    # Only three side-effect-free declarations + two expressions for constants, from the pinned old ZIP.
    with zipfile.ZipFile(z) as arc:
        syntax=ast.parse(arc.read('evidence/pending/source/boundary.py'))
    body=[x for x in syntax.body if isinstance(x,ast.FunctionDef) and x.name in ('inspect','memory')
          or isinstance(x,ast.Assign) and x.targets[0].id in ('LIMITS','TAGS')]
    need(len(body)==4,'gate shape')
    scope={'need':need}
    exec(compile(ast.Module(body=body,type_ignores=[]),'131-pure-boundary','exec'),scope)
    return scope['inspect']


def gate_result(inspect,t,instances):
    # Reuse only the old diagnostic predicate, with a synthetic slab padded by 5 absent targets.
    # This is never a game receipt or an approval.
    before=t['before']+[False]*5
    after=t['after']+[False]*5
    mem={'heap':1,'rss':1}
    d=dict(index=0,alive=before,after=after,proof=instances,mem=mem,seconds=t['seconds'],subscribers=0,
           trace=dict(t,before=before,after=after))
    g=inspect(d,dict(old=before,mem=mem),0,None)
    need(g['fault']=='retained' and g['liveCount']==1,'survivor did not block')
    return g['fault']


def validate(d,z):
    need(list(d)==ORDER and d['end']==dict(initializers=0,gameLoaded=False), 'ordered evidence')
    need(d['post-queue'] is False and d['post-cut'] is False and d['cctor-count']==0, 'scanner root/initializer')
    images=d['images']['instances']
    need(len(images)==2 and images[0]['mvid']==images[1]['mvid'] and images[0]['name']==images[1]['name']
         and images[0]['context']!=images[1]['context'] and all(x['sameImage']==2 and x['live'] for x in images),
         'same-name and same-MVID ALC')
    old=d['fifo']
    stats=old['searches'][0]['stats']
    need(old['before']==old['after']==[True] and stats['cutoff']=='nodes' and stats['nodes']==150000 and
         stats['cursor']==1 and stats['reads']==149998 and stats['seconds']<3 and not old['proofs'],'legacy cut')
    inspect=historical_gate(z)
    costs={}
    table={}
    for name,t in d.items():
        if not isinstance(t,dict) or 'searches' not in t or name=='fifo':
            continue
        need(t['before']==[True] and len(t['searches'])==1 and t['after']==[name!='cut-link'],name+' lifetime')
        lim=t['limits']
        need((lim['Levels'],lim['Nodes'],lim['Reads'],lim['seconds'],lim['slice'])==(56,150000,1000000,3,32),
             name+' limits')
        group=t['searches'][0]
        s=group['stats']
        c=costs[name]=s['byRoot']
        roots=group['roots']
        need(s['roots']==len(roots)==len(c) and 0<=s['nodes']<=150000 and s['reads']+s['replayBudget']<=1000000
             and 0<=s['seconds']<3 and s['errors']==0 and s['maxDepth']<=56,name+' budget')
        for field in ('reads','replayBudget','nodes','cursor','depthLimit','skippedArrays','errors','weak','excluded'):
            need(s[field]==sum(x[field] for x in c),name+' aggregate '+field)
        need(s['accepted']==[i for i,v in enumerate(c) if v['read']] and
             s['rejected']==[i for i,v in enumerate(c) if not v['read']],name+' root partition')
        for i,(r,v) in enumerate(zip(roots,c)):
            need(v['root']==i and v['pending']==v['nodes']-v['cursor']>=0 and v['next']>=0 and
                 v['workTicks']>=0 and v['slices']>=0 and v['maxDepth']<=56,name+' work')
            w=v['witness']
            if w:
                need((w['instance'],w['module'],w['owner'],w['field'])==
                     (r['instance'],images[r['instance']]['mvid'],r['owner'],r['field'])
                     and w['token']>>24==4 and w['round']==1, name+' witness join')
            if v['read']:
                need((r['basis']=='observed' and w and v['reason']=='witness')
                     or (r['basis']=='no-cctor' and v['reason']=='no-cctor'), name+' read without proof')
        confirmed=[]
        for x in t['proofs']:
            i=roots.index(x['root'])
            need(c[i]['stop']=='complete' and c[i]['pending']==0 and c[i]['read'] and x['target']==0 and
                 c[i]['replayBudget']>=len(x['edges']) and x['confirmed']==(x['reason']=='same-object'),name+' incomplete')
            if x['confirmed']:
                e=x['edges']
                need(t['after'][0] and e[0]['field']==roots[i]['field'] and e[0]['owner']==roots[i]['owner'] and
                     not e[-1]['boxed'] and x['replay']==['value-step' if edge['boxed'] else 'same-reference' for edge in e],
                     name+' recheck')
                confirmed.append(roots[i]['field'])
        need(confirmed==MATCH.get(name,[]), name+' unexpected match')
        table[name]=dict(confirmed=confirmed,stop=s['cutoff'],block=gate_result(inspect,t,d['images']))
    a,b=costs['sliced']
    need(a['stop']=='nodes' and a['pending']>0 and b['stop']=='complete' and b['nodes']==b['cursor']==3
         and a['nodes']+b['nodes']==150000 and b['slices']==1 and a['slices']>1 and a['next']<149998,
         'fanout fairness')
    path=d['sliced']['proofs'][0]
    need([x['field'] for x in path['edges']]==['Small','value',None] and path['edges'][-1]['index']==0 and
         path['replay']==['same-reference']*3,'same object proof')
    need([x['reason'] for x in costs['dormant']]==['no-field-read','unbound-instance'] and
         costs['exact'][1]['reason']=='no-field-read' and costs['later-round'][0]['reason']=='no-field-read',
         'sleep or stale stamp')
    need([x['reason'] for x in costs['excluded']]==['leaf-field','literal-or-thread','not-declared-static','catalog-mismatch']
         and costs['array-rank'][0]['stop']=='array','exclusions')
    need([x['reason'] for x in costs['derived']]==['no-field-read','not-declared-static'] and
         costs['base-read'][0]['witness']['site']=='Counts.characters' and not costs['base-read'][1]['read'],'base')
    need(not costs['wrong-image'][0]['read'] and all(x['read'] for x in costs['different-instance'])
         and d['different-instance']['proofs'][0]['root']['instance']==0,'cross-ALC')
    need(costs['weak'][0]['weak']==2 and costs['weak'][1]['reason']=='weak-field' and
         costs['weak-table'][0]['weak']==1 and costs['dependent'][0]['weak']==1,'conditional references')
    need('value-step' in d['boxed']['proofs'][0]['replay'] and
         all(d[n]['proofs'][0]['reason']=='changed-reference' for n in ('replaced-edge','cut-link')),'identity replay')
    need(costs['depth'][0]['stop']=='depth' and costs['read-cap'][0]['stop']=='reads' and
         costs['read-cap'][0]['discarded']==1 and costs['read-cap'][0]['reads']==1000000,'truncated candidates')
    return table


if __name__=='__main__':
    need(len(sys.argv)==3, 'audit.py original-131.zip synthetic-cases.jsonl')
    z=Path(sys.argv[1])
    prior=history(z)
    data=[json.loads(l) for l in Path(sys.argv[2]).read_bytes().splitlines()]
    need([v['name'] for v in data]==ORDER,'ordered cases')
    d={x['name']:x['value'] for x in data}
    inventory,summary=fields(*prior,[d['engine-meta'],d['physics-meta']])
    table=validate(d,z)
    sys.stdout.buffer.write(encode(dict(status='synthetic-only',coverage=summary,checks=table)))
