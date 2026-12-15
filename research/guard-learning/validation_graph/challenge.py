"""G1 probes fixed independently of the trainer. No generated episodes are used for fitting."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
import math
import random

from reference import ZERO, NODES, SCENE, EXTRA, SHAPES, domain, forward, require, strict, model


def view(edges, count, goal=None):
    ids=[71+i*3 for i in range(count)]
    links=[[] for i in ids]
    for i,j in edges:
        links[i].append(j)
        links[j].append(i)
    dist,legal=domain(ids,links,0)
    x=[]
    for i,row in enumerate(links):
        hops=dist.get(i,0)
        x.append([1.,0.,1.,0.,1.,0.,1./hops if hops else 0.,min(1.,len(row)/5),
                  int(i==0),int(i==goal),0.,.3,.5,(hops+1)*.11])
    x[0][:2]=[0.,1.]
    scene=[0.]*16
    if goal is not None:
        scene[:10]=[1.,.75,.25,x[goal][13],1.,0.,1.,0.,float(goal==0),.25]
        scene[15]=1
    return dict(ids=ids,links=links,at=0,goal=goal,x=x,scene=scene,legal=[ids[i] for i in legal],
                mask=[goal!=0 and i!=goal for i in legal],vitality=100,maximum=100,oxygen=100)


def graph_cases():
    # Rewire only hop 2 while keeping every node's raw features and distance fixed.
    for swap in (False,True):
        left,right = (4,3) if swap else (3,4)
        o=view([(0,1),(0,2),(1,left),(2,right)],6)
        o["x"][3][:4]=[0.,1.,0.,1.]
        o["x"][3][4:6]=[.25,1.]
        o["x"][4][4:6]=[.25,1.]
        yield o


def counterfactuals(w, witness):
    """Contrast two autonomous histories. Only pairs with equal final view *and task* qualify."""
    trace=[]
    matches=0
    example=None
    for seed in range(64):
        rnd=random.Random(54017+seed)
        base=view([(0,1),(0,2),(1,3),(2,4),(1,5),(2,6)],7)
        for row in base["x"][1:]:
            row[11:]=[rnd.uniform(.12,.64),rnd.uniform(.15,.85),rnd.uniform(.20,.8)]
            if rnd.randrange(2):
                row[:2]=[rnd.random(),1]
            if rnd.randrange(2):
                row[2:4]=[rnd.random(),1]
        first=forward(w,base,ZERO)
        i=base["ids"].index(first["goal"])
        o=deepcopy(base)
        o["goal"]=i
        o["mask"][i-1]=False
        o["x"][i][9]=1.
        alt=1+(i+seed%5)%6
        require(alt!=i,"history substitute")
        # Same gap at the penultimate and final frames. Only past path availability differs.
        states=[first["after"]]*2
        histories=[[],[]]
        inputs=[(base,ZERO)]
        for k in range(1,7):
            o["scene"]=[1.,1-k/24,k/24,o["x"][i][13],1.,0.,1.,0.,0.,.25,0.,0.,0.,0.,0.,1.]
            if k==6:
                o["x"][alt][10]=1.
                o["scene"][10:15]=[1.,.025,.6,1.,0.]
            for lane in range(2):
                v=deepcopy(o)
                if k<6:
                    v["scene"][7]=float(lane)
                inputs.append((v,states[lane]))
                result=forward(w,v,states[lane])
                histories[lane].append(result["goal"])
                states[lane]=result["after"]
            # No teacher forcing or replay of a suffix after diverging.
            if k<6 and any(path[-1]!=first["goal"] for path in histories):
                break
        if k==6:
            matches+=1
            if histories[0][-1]!=histories[1][-1]:
                trace.append(seed)
                if example is None:
                    require(inputs[-2][0]==inputs[-1][0],"terminal inputs")
                    witness.extend(inputs)
                    example=dict(seed=seed,goal=first["goal"],alternative=o["ids"][alt],actions=histories,
                                 lastViewSHA=sha256(json.dumps(o,sort_keys=True).encode()).hexdigest())
    return dict(pairs=64, matched=matches, switches=trace, example=example)


def vectors():
    views=list(graph_cases())
    views += [view([],1),view([(0,1)],2),view([(0,1)],2,1),view([(0,1)],2,0),
              view([(0,i) for i in range(1,65)],65)]
    far=view([(i,i+1) for i in range(7)],8)
    far["x"][7][4:6]=[.2,1.]
    views.append(far)
    for clue,covered,goal in product((0,1),(0,1),(None,1)):
        o=view([(0,1),(0,2),(2,3)],4,goal)
        o["x"][2][10]=clue
        o["scene"][10:15]=[clue,.02*clue,.33*clue,clue,covered*clue]
        o.update(vitality=-1 if clue else None,oxygen=135 if covered else None)
        views.append(o)
    return [(o,[math.sin(.37*i+n) for i in range(64)] if n>7 else ZERO) for n,o in enumerate(views)]


def checks(w):
    v=vectors()
    results=[forward(w,*pair) for pair in v]
    a,b=results[:2]
    require(a["inputs"]==b["inputs"] and a["after"]==b["after"] and a["nodes"]!=b["nodes"],
            "GNN branch")
    require(results[2]["index"]==-1 and results[3]["index"]==0 and
            results[4]["choice"]==results[5]["choice"]=="keep","boundary")
    require(results[6]["extra"][4]==1 and len(results[7]["scores"])==6 and
            results[7]["extra"][5]==0,"region")
    require(results[8]["extra"][:4]==[0,0,0,0] and results[-1]["extra"][:4]==[0,1,1,1],
            "sensor missing vs zero")
    o,h=deepcopy(v[0])
    old_ids=o["ids"]
    o["ids"]=list(reversed(o["ids"]))
    o["legal"]=[o["ids"][old_ids.index(t)] for t in o["legal"]]
    new=forward(w,o,h)
    require(new==dict(a,goal=o["ids"][old_ids.index(a["goal"])]),"renaming")
    zero={k:[[0.]*(ins+1) for _ in range(outs)] for k,(ins,outs,_) in SHAPES.items()}
    require(forward(zero,*v[0])["index"]==0 and forward(zero,*v[4])["index"] is None,"tie")
    changed=forward(dict(w,value=[[0.]*32+[3.0]]),*v[0])
    require(changed==dict(a,value=3.) and a["value"]!=3.,"critic")
    altered=forward(dict(w,neighbor1=zero["neighbor1"]),*v[0])
    require(altered["after"]==a["after"] and altered["nodes"]!=a["nodes"],"branch isolation")
    memory=forward(w,v[0][0],[.35]*64)
    require(memory["nodes"]==a["nodes"] and memory["after"]!=a["after"],"memory branch")
    # A closed form check exercises reset, update and the final bias column without using producer code.
    zero["update"][0][-1]=math.log(3)
    zero["reset"][0][-1]=-math.log(3)
    zero["proposal"][0][64]=2.
    expected=.25*.8+.75*math.tanh(.4)
    require(abs(forward(zero,o,[.8]+[0.]*63)["after"][0]-expected)<1e-15,"GRU formula")
    rejects={}
    def deny(k,f):
        try:
            f()
        except ValueError as e:
            rejects[k]=str(e)
            return
        raise ValueError("accepted "+k)
    for case in ("long range","duplicate","late mask","order","fake here","self loop","wrong goal","clue"):
        o,h=deepcopy(v[7] if case=="long range" else v[4] if case=="late mask" else v[0])
        if case=="long range": o["x"][7][6]=1/7
        if case=="duplicate": o["ids"][1]=o["ids"][0]
        if case=="late mask": o["mask"][0]=True
        if case=="order": o["legal"].reverse()
        if case=="fake here": o["x"][1][8]=1
        if case=="self loop": o["links"][2].append(2)
        if case=="wrong goal": o["goal"]=5
        if case=="clue": o["x"][1][10]=o["x"][3][10]=1
        deny(case,lambda: forward(w,o,h))
    for key in ("nodes","scene","extra","bias","shape","bool","layer"):
        m=dict(schema="patrol-graph/2",origin="synthetic-navigation/2",nodes=NODES.copy(),scene=SCENE.copy(),
               extra=EXTRA.copy(),layers=deepcopy(zero))
        if key in ("nodes","scene","extra"): m[key].reverse()
        if key=="bias":m["layers"]["actor"][0].pop()
        if key=="shape":m["layers"]["update"].pop()
        if key=="bool":m["layers"]["encoder1"][0][0]=False
        if key=="layer":del m["layers"]["critic"]
        raw=json.dumps(m).encode()
        deny(key,lambda: model(raw,sha256(raw).hexdigest()))
    deny("duplicate field",lambda:strict('{"x":1,"x":1}'))
    deny("nonfinite",lambda:strict('{"x":1e999}'))
    return dict(vectors=len(results), topology=[a["goal"],b["goal"]], denied=rejects)
