"""A one-track miniature through the real subprocess controller. No formal games or models."""
from copy import deepcopy
from pathlib import Path
import sys
from harness import greedy_growth as g, growth_audit as audit
from harness.escape_study import actor, duel, net, sg, read, sha, put, require


def fixture():
    src,_,_=g.sources()
    models={s:net.checkpoint('T',int(s),net.initial('toy/'+s),sha(['fixture',s])) for s in g.SID}
    graphs={}
    for j,phase in enumerate(g.PHASES):
        batch=[]
        for i,f in enumerate(sg.FAMILIES):
            n=8+2*j+i
            name=f'hand/{phase}/{i}'
            edges=[[x,x+1] for x in range(1,n)]+[[1,n],[2,5]]+([[3,6],[1,4]] if i else [])
            b=dict(name=name,family=f,n=n,edges=edges,attempt=0,start=([1,3,6] if i==0 else [6,2,8]),
                   streams=[name+'/private'])
            batch.append(dict(**b,signature=sha(b)))
        graphs[phase]=batch
    return dict(fixture=True,source=dict(roles=src['roles'],originals={s:sha(m) for s,m in models.items()}),
                base=models,batches=graphs,rules=g.RULES)


def reject(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('negative control accepted')


def small():
    b=sg.board(9,[(i,i+1) for i in range(1,9)])
    runner=duel.Policy('oscillate',lambda b,v,u:3 if v.trail[-1]==2 else 2)
    seeker=duel.Policy('far',lambda b,v,u:8 if v.trail[-1]==9 else 9)
    first=g.play(b,[9,2,4],seeker,runner,'micro',(1,1))
    last=g.play(b,[9,2,4],seeker,runner,'micro',(12,4))
    require(first['trace'][1][1]==1 and first['outcome']=='timeout' and len(last['trace'])==13
            and last['outcome']=='escape','first or last')
    sees=duel.Policy('respond',lambda b,v,u:min(v.legal) if v.visible or v.trail[-1]==5 else max(v.legal))
    left=duel.Policy('left',lambda b,v,u:v.legal[0])
    a=g.play(b,[5,2,7],sees,left,'joint')
    c=g.play(b,[5,2,7],sees,left,'joint',(1,3))
    require(a['trace'][1][0]==c['trace'][1][0] and a['trace'][2][0]!=c['trace'][2][0],'reaction')
    loop=sg.board(5,[(1,2),(1,3),(2,4),(3,4),(4,5)])
    v=duel.observe(loop,(1,),5,4)
    w=net.initial('test')
    require([net.actor(w).choose(loop,v,t) for t in (.49,.50)]==[2,3],'exact ties')
    before=g.start_state({'weights':w})
    require(g.fit(before,[])==(before,[]),'empty update')
    w=w[:72]+[.13]*8
    data=[(loop,v,[(1,0)])]
    grad=g.objective(w,data)[1]
    for k in (0,8,36,72,78):
        def loss(dx):
            q=w[:]
            q[k]+=dx
            return g.objective(q,[(b,duel.observe(b,(2,),4,7),[(1,0)])])[0]
        independent=audit.objective_derivative([(b,duel.observe(b,(2,),4,7),[(1,0)])],w)[1][k]
        require(abs((loss(1e-5)-loss(-1e-5))/2e-5-independent)<1e-8,'finite difference')
    require(all(x==0 for x in grad),'indistinguishable features')
    return 4


def run(root):
    root.mkdir()
    script_checks=small()
    plan=fixture()
    put(root/'plan.json',plan)
    manifest=Path('tests/test_greedy_growth.py')
    paths=[Path(g.__file__),Path(audit.__file__),manifest]
    (root/'source.sha256').write_text(''.join(f'{g.filehash(p)}  {p.relative_to(Path.cwd()) if p.is_absolute() else p}\n' for p in paths))
    (root/'sealed.sha256').write_text(''.join(f'{g.filehash(root/n)}  {n}\n' for n in ['source.sha256','plan.json']))
    rec=g.controller(root,fixture=True)
    f=root/'main'
    roles=plan['source']['roles']
    x=plan['batches']['g1'][0]
    row=next(r for r in audit.ref.rows(f/'g1.jsonl') if 'runs' in r)
    for k,value in [('parent','0'*64),('stream','wrong'),('labels',[7]),('pairs',[[0,0]])]:
        reject(audit.position,g.board(x),x,actor(roles,'active'),'90001','active',plan['base']['90001'],
               dict(row,**{k:value}),None)
    columns=read(f/'roster.json')
    reject(audit.preflight,plan,f,dict(columns,A=columns['I']))
    parent=read(f/'N1.json')
    bad=deepcopy(parent)
    bad['90001']['m'][1]+=.001
    require(sha(bad)!=read(f/'commit1.json')['models'],'optimizer identity')
    bad_report=read(root/'report.json')
    bad_report['contrasts']['N2-A']['all']['wins']+=1
    reject(audit.verify_summary,plan,f,bad_report)
    require(g.controller(root,fixture=True,verify=True)==rec,'read-only replay')
    print(g.encode(dict(fixture=sha(rec),budget=rec['budget'],boundary_games=script_checks,
        total=script_checks+rec['budget']['total'],faults=['parent','stream','labels','pairs','swap','contrast'],
        checks=['first','last','response','tie','empty','finite-difference','optimizer','reload','read-only'])).decode().strip())


if __name__=='__main__':
    run(Path(sys.argv[1]))
