"""One 48-game handwritten panel, then mutations of files in memory only. No official maps or N2."""
from copy import deepcopy
from pathlib import Path
import sys
from harness import priority_test as e,priority_audit as audit
from harness.escape_study import net,sg,require,put,sha,read,actor,board,encode


def reject(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('negative control accepted')


def fixture():
    roles=e.g.sources()[0]['roles']
    models={}
    for seed in e.SEEDS:
        w=[0.]*80
        if seed=='90002':
            w[0],w[72]=6.,20.
        models[seed]=dict(weights=w,contract=net.SPEC,generation=2,t=32,seed=int(seed),parent=sha(['toy',seed]))
    src=dict(roles=roles,identities={s:sha(m) for s,m in models.items()})
    graphs=[]
    for i,family in enumerate(sg.FAMILIES):
        name='hand/'+str(i)
        edges=([[j,j+1] for j in range(1,8)] if not i else
               [[1,2],[1,3],[2,4],[3,4],[4,5],[5,6],[6,7],[7,8]])
        g=dict(name=name,n=8,edges=edges,streams=[name+'/stream'],attempt=0,family=family,
               start=[6,1,5] if i else [1,3,7])
        graphs.append(dict(**g,signature=sha(g)))
    return e.plan_for(src,models,graphs,True)


def run(root):
    root.mkdir()
    plan=fixture()
    put(root/'plan.json',plan)
    paths=[Path('harness/priority_test.py'),Path('harness/priority_audit.py'),Path('tests/test_priority.py')]
    (root/'source.sha256').write_text(''.join(f'{e.g.filehash(p)}  {p}\n' for p in paths))
    (root/'sealed.sha256').write_text(''.join(f'{e.g.filehash(root/n)}  {n}\n' for n in ['source.sha256','plan.json']))
    seal=e.g.seal(root)
    rec=e.controller(root,seal,fixture=True)
    folder=root/'main'
    counts=read(folder/'audit.json')
    require(counts['games']==48 and all(counts[k]>0 for k in
            ('no_trigger','trigger','ties','invisible','diverged_again')),'coverage')
    report=read(root/'report.json')
    require(report['comparisons']['M-A']['90001']['paths']==0,'zero head alignment')
    rows=e.g.prior.old.external(folder)
    batch=rows[(0,'active','hand/0/stream')]
    require(batch['F/90002']['steps'][0]['changed'] and
            batch['M/90002']['steps'][1]['changed'] and not batch['F/90002']['steps'][1]['changed'],
            'immediate and second divergence')
    opening=rows[(1,'active','hand/1/stream')]['U/90002']['steps'][0]
    require(opening['ties']==[0,1] and opening['costs']==[[0,2,0],[0,2,0]],'invisible cost tie')
    ids=plan['roster']
    reject(audit.preflight,plan,dict(ids,A=ids['I']))
    reject(audit.preflight,plan,dict(ids,**{'M/90001':ids['F/90001'],'F/90001':ids['M/90001']}))
    wrong=deepcopy(plan)
    wrong['models']['90001']['weights'][4]=1.
    reject(audit.preflight,wrong,ids)
    graph=plan['test'][0]
    roles=plan['source']['roles']
    for field in ('draw','execute','allowed','scores'):
        row=deepcopy(batch['F/90002'])
        row['steps'][0][field]=None
        reject(audit.inspect,board(graph),graph,row['stream'],row,actor(roles,'active'),roles,plan['models'])
    report['comparisons']['M-U']['all']['wins']+=1
    reject(audit.summary,plan,folder,report,read(root/'paired.json'))
    e.readonly()
    require(e.controller(root,seal,fixture=True,verify=True)==rec,'read only')
    print(encode(dict(receipt=sha(rec),budget=counts,negative=['identity','mode','model','draw','execute',
                          'allowed','scores','sign'],checks=['zero','hidden','first','second','ties','readonly'])).decode().strip())


if __name__=='__main__':
    run(Path(sys.argv[1]))
