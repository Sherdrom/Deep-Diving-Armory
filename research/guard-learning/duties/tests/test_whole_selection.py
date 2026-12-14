"""Two tiny hand-drawn boards per phase. 72 development and at most 36 external games."""
from copy import deepcopy
from pathlib import Path
import sys

from harness import whole_selection as w, whole_audit as a


def reject(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('expected a closed gate')


def toy():
    parents={}
    for s in w.SEEDS:
        weights=[0.0]*80
        if s=='90001':
            weights[1],weights[4],weights[72],weights[71]=-1.,-2.,4.,80.
        else:
            weights[0]=.002
        n=w.sha(['toy',s,weights])
        parents[s]=dict(N2=n,M=w.sha(dict(seed=int(s),role='runner',mode='M',model=n,entry=w.old.EXEC)),
                        weights=weights)
    src=dict(parents=parents,roles=w.trusted_roles())
    plan=dict(fixture=True,rules=w.RULES,source=src,bank=w.proposals(src))
    for phase in ('train','test'):
        plan[phase]=[]
        for j,family in enumerate(w.sg.FAMILIES):
            name='hand/'+phase+'/'+family
            edge=[[i,i+1] for i in range(1,10)]+([[7,10]] if j else [])
            if phase=='test':
                edge+=[[1,4]]
            m=dict(name=name,n=10,edges=edge,start=[10,2,3],family=family,streams=[name+'/u'])
            plan[phase].append(dict(**m,signature=w.sha(m)))
    return plan


def checks(plan):
    scores=[dict(wins=0,net=0) for _ in range(9)]
    scores[1]=dict(wins=4,net=-1)
    scores[2]=dict(wins=0,net=5)
    w.require(w.nominate(scores)==0,'no qualifying child')
    scores[3:6]=[dict(wins=1,net=x) for x in (0,1,1)]
    w.require(w.nominate(scores)==4,'tie order')
    p=deepcopy(plan)
    p['bank']['1/90001']['weights'][11]+=1.
    reject(a.proposals,p)
    roles=plan['source']['roles']
    ids=w.identities(roles,plan['bank'])
    ids['0/90001'],ids['0/90002']=ids['0/90002'],ids['0/90001']
    reject(a.roster,roles,plan['bank'],w.TRAIN,ids,'train')
    gates={k:dict(wins=0,n=10,net=0) for k in ['all',*w.SEEDS,*w.sg.FAMILIES,*w.SEATS]}
    gates['all']['wins_ci']=[.01,.02]
    gates['history']['net']=-1
    w.require(w.decision(gates)['passed'],'non-strict seed or seat')
    gates['all']['wins_ci'][0]=0
    w.require(not w.decision(gates)['passed'],'strict lower')


def test(root):
    p=toy()
    checks(p)
    root.mkdir()
    w.put(root/'plan.json',p)
    files=['harness/whole_selection.py','harness/whole_audit.py','tests/test_whole_selection.py']
    (root/'source.sha256').write_text(''.join(f'{w.g.filehash(Path(f))}  {f}\n' for f in files))
    (root/'sealed.sha256').write_text(''.join(f'{w.g.filehash(root/f)}  {f}\n' for f in ('plan.json','source.sha256')))
    rec=w.controller(root,w.g.seal(root),fixture=True)
    w.require(rec['selected']['90001']!=0 and rec['selected']['90002']==0,'one line retained')
    f=root/'main'
    r=w.read(root/'report.json')
    w.require(r['comparisons']['C-M']['90002']['paths']==0,'retained parent')
    ids=w.read(f/'test-roster.json')['ids']
    v=w.read(f/'commit.json')['versions']
    ids['C/90001'],ids['M/90001']=ids['M/90001'],ids['C/90001']
    reject(a.roster,p['source']['roles'],v,w.TEST,ids,'test')
    r['comparisons']['C-M']['all']['wins']+=1
    reject(a.summary,f,p,r)
    print('PASS',rec['actual'],rec['selected'],'no nomination, one retained, swapped columns, parent, sign, thresholds')


if __name__=='__main__':
    test(Path(sys.argv[1]))
