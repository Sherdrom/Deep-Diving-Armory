"""Finite offline mutations. All changes are in memory, including resealed rows."""
import copy
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bridge as b
import resume


def run(p):
    rev=b.get(p/'review2.json')
    tree=b.get(p/'second/chain/lineage.json')
    requests=rev['request']['pairs']
    store=p/'store'
    failures={}
    def reject(name,fn):
        try:
            fn()
        except (ValueError,FileNotFoundError,FileExistsError,KeyError,IndexError) as exc:
            failures[name]=type(exc).__name__ if isinstance(exc,OSError) else str(exc)
        else:
            raise RuntimeError('accepted '+name)

    reject('approval-domain',lambda:resume.gate(rev,p))
    reject('missing-approval',lambda:resume.gate(dict(rev,request=dict(rev['request'],scope='native')),p/'absent'))
    reject('unreviewed',lambda:resume.checked(store,rev,'0'*64))
    fake=copy.deepcopy(rev)
    fake['hops'][0]['update']['proof']='0'*64
    reject('forged-proof',lambda:resume.checked(store,fake,b.key(fake)))
    for name,edit in [
        ('wrong-root',lambda r:r.update(root='1'*64)),
        ('same-job',lambda r:r['request']['episodes'].__setitem__(0,r['request']['episodes'][1])),
        ('prior-job',lambda r:r['request']['episodes'].__setitem__(1,tree['links'][-1]['source']['games'][1])),
        ('prior-batch',lambda r:r['request'].update(batch=tree['links'][-1]['source']['episode'])),
        ('no-update',lambda r:r['hops'][0].update(updates=0)),
        ('extra-update',lambda r:r['hops'][1].update(updates=2)),
        ('wrong-member',lambda r:r['hops'][0]['memberHashes'].update(proof='a'*64))]:
        r=copy.deepcopy(rev)
        edit(r)
        reject(name,lambda:b.validate(tree,r))

    for name,edit in [
        ('archive',lambda r:r['pairs'][1]['capture'].update(sha256='0'*64)),
        ('update',lambda r:r['pairs'][1]['update'].update(sha256='0'*64)),
        ('training-member',lambda r:r['pairs'][0]['update']['paths'].update(state='missing')),
        ('member-alias',lambda r:r['pairs'][0]['update']['paths'].update(proof=r['pairs'][0]['update']['paths']['receipt'])),
        ('reordered',lambda r:r['pairs'].reverse()),
        ('duplicate-capture',lambda r:r['pairs'].append(requests[0])),
        ('mixed-receipt',lambda r:r['pairs'][1].update(update=requests[0]['update'])),
        ('promote',lambda r:r.update(scope='native',batch='pair',episodes=['a','b']))]:
        req=copy.deepcopy(rev['request'])
        edit(req)
        reject(name,lambda:b.draft(store,req,resume.code()))
    o=b.get(p/'second/dry/plan.json')
    w=p/'witness/second'
    reject('reentry',lambda:resume.reserve(w,o))
    reject('same-parent-different-batch',lambda:resume.reserve(w,dict(o,batch='fixture-other')))
    # Mutate and re-pin each affected inner digest. Independent derived checks must still fail.
    f=p/'first/dry'
    blobs={str(k.relative_to(f)):k.read_bytes() for k in f.rglob('*') if k.is_file()}
    spine=b.get(p/'first/chain/lineage.json')
    prev=spine['links'][-1]['state']
    def resealed(edit):
        data={k:b.canon(blobs[k+'.json']) for k in ['bindings','signed','receipt','P1/episode']}
        r=data['receipt']
        bindings=data['bindings']
        edit(data['P1/episode'],r)
        rec=b.key(data['P1/episode'])
        bindings['entries'][0]['record']=r['units'][0]['record']=rec
        ac=b.get(f/'P1/accepted.json')
        u=b.get(f/'P1/receipt.json')
        u['record']=rec
        ac['receipt']=bindings['entries'][0]['receipt']=r['units'][0]['receipt']=b.key(u)
        bindings['entries'][0]['accepted']=b.key(ac)
        data.update({'P1/accepted':ac,'P1/receipt':u})
        bindings['retirement']=r['retirement']
        bindings['receipt']=data['signed']['hash']=b.key(r)
        data['signed']['bindings']=b.key(bindings)
        mutated={**blobs,**{k+'.json':b.encode(v) for k,v in data.items()}}
        return b.source(mutated.__getitem__,prev,spine,'c'*64,True)
    resealed(lambda e,r:None)
    for name,edit in [
        ('old-draw',lambda e,r:e['requests'][0].update(counter=229)),
        ('wrong-slot',lambda e,r:e['requests'][1].update(slot=1)),
        ('reuse',lambda e,r:e['requests'].__setitem__(2,e['requests'][0])),
        ('truncated',lambda e,r:e['requests'].pop()),
        ('incomplete',lambda e,r:e['verdict'].update(complete=False)),
        ('wrong-next',lambda e,r:r['retirement'].update(next=244)),
        ('missing-slot',lambda e,r:r['units'].pop())]:
        reject(name,lambda:resealed(edit))

    for name,edit in [
        ('old-momentum',lambda h:h['update'].update(oldVelocity='1'*64)),
        ('child-momentum',lambda h:h['state']['velocity'].__setitem__(0,.4)),
        ('cursor',lambda h:h['state'].update(cursor=229)),
        ('parent',lambda h:h['state'].update(previous=b.ROOT)),
        ('earlier-archive',lambda h:h['source'].update(archive='f'*64)),
        ('optimizer',lambda h:h['state']['optimizer'].update(rate=.2))]:
        chain,review=copy.deepcopy((tree,rev))
        ix=-2 if name=='earlier-archive' else -1
        hop=chain['links'][ix]
        edit(hop)
        w=review['hops'][ix]
        w.update(source=hop['source'],update=hop['update'],edge=b.key([hop['source'],hop['update']]))
        w['memberHashes']['state']=b.key(hop['state'])
        reject(name,lambda:b.validate(chain,review))
    return failures


if __name__=='__main__':
    sys.stdout.buffer.write(b.encode(run(Path.cwd())))
