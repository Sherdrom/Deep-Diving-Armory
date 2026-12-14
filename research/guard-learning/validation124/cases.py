"""Handwritten projection contracts. No real events, simulation or game calls."""
from copy import deepcopy
from basis import parse,enc,sha,need,Fault


def example(name="x",other=33,change=False,shift=0,reorder=False,same=False,drift=False,salt=False):
    # A minimal logged choice in a 3-room graph; unit first coefficient.
    ids=[1 if salt and name=='y' else 12 if drift else 11,22,other]
    job=dict(episode=name,geometry="toy",rooms=[20,20,30])
    E={}
    R={}
    def event(k,t=0,**d):
        E[len(E)+1]=dict(tick=t,kind=k,worlds=0,data=d)
    def runtime(k,t,**d):
        R[len(R)+1]=dict(channel=k,data=d,frame=t)
    event("binding",index=0)
    event("loaded",level="toy",sub="demo",entities=1,bodies=2,ways=2,round=0,difficulty=0,random=9)
    event("placement",positions=[dict(id=i,x=2,y=3) for i in ids],round=0,bodies=2)
    event("graph",ids=[20,25,30],links=[[1,2],[0,2],[0,1]])
    event("stage",ids=ids,profile=[dict(id=str(i)) for i in ids],round=0,physics=0,**{"global":0})
    runtime("starts",0,episode=name,ids=ids[:2],initial=[[0,1,0,20,1],[0,2,0,20,1],[0,3,0,30,1]])
    def motion(t):
        event("life_motion",t,positions=[dict(id=i,x=t,y=i==22,hull=20,path=2) for i in ids])
    motion(0)
    event("life_sample",0,round=0,physics=0,**{"global":0})
    motion(1)
    t=2+shift
    values=[.2 if change else .8,.6]
    legal=[25,30]
    scores=[values[0]+46192e-10,values[1]+12197e-10]
    if drift:scores=[values[0]+51841e-10,values[1]+35708e-10]
    if same:values[0],scores[0]=.9,.9+46192e-10
    if salt:
        values=[.5,.5]
        scores=[.5+x*1e-10 for x in ([33360,65477] if name=='y' else [46192,12197])]
    if reorder:
        scores.reverse()
        values.reverse()
        legal.reverse()
    a=scores.index(max(scores))
    goal=legal[a]
    c=dict(game=name,call=1,seat="h0",frame=t,seq=1,origin=20,legal=legal)
    wire=enc(dict(context=c,packet=dict(rows=[dict(id=i,values=[x,1,1,1,1,.4])
              for i,x in zip(legal,values)]))).decode()
    binding=sha(wire.encode())
    ticket=dict(game=name,seat="h0",call=1,frame=t,seq=1,binding=binding)
    event("life_request",t)
    event("proposal",t,ticket=ticket,mask=[True,True])
    event("choice",t,ticket=ticket,target=goal,index=a)
    runtime("enter",t,call=1,seat="h0",origin=20)
    runtime("before",t,seat="h0",previous=None)
    runtime("route_inputs",t,wire=wire,binding=binding)
    runtime("ranks",t,episode=name,seat="h0",frame=t,seq=1,room=20,id=ids[0],x=50,scores=scores,
            original=goal,legal=legal,pick=dict(actual=goal),prefix=None,previousSeq=None,received=0)
    runtime("execution",t,seat="h0",seq=1,legal=legal,goal=goal)
    runtime("return",t,seat="h0",call=1,target=goal)
    for op in ("callback","callback_return","seek_return"):
        runtime(op,t,seat="h0",goal=goal,seq=1)
    runtime("actions",4,episode=name,actor="h0",seq=1,issued=t,target=goal,end=4)
    runtime("senses",4,observations=[[1,ids[0],"None",False],[1,22,"None",False]])
    runtime("positions",4,positions=[[1,1,1,20,1]])
    motion(2)
    motion(3)
    return dict(meta=dict(ids=ids,life=dict(frames=4),scope=dict(stage=5),
                          ledger=dict(h0=dict(tickets=[dict(rank=5,request=9,time=t,seq=1,target=goal,execution=6)]),
                                      h1=dict(tickets=[]))),
                job=job,E=E,R=R,weights=[1.,0.,0.,0.,0.,0.])


def inputs(name):
    a=example()
    kw={"renamed":dict(other=77),"reordered":dict(reorder=True),"score":dict(drift=True),
        "same-action":dict(same=True),"late":dict(shift=1)}
    y=example("y",change=name in ("fork","suffix","pre","same-tick","salt"),**kw.get(name,{}))
    if name=="copy":y=deepcopy(a)
    if name=="missing":y["R"][12]["data"]["observations"]=[]
    if name=="suffix":
        y["E"][13]["data"]["positions"][0]["x"]=10
        y["R"][11]["data"]["end"]=10
        y["R"][12]["data"]["observations"].append([3,11,"later",True])
    if name=="same-tick":y["E"][12]["data"]["positions"][0]["x"]=55
    if name=="pre":y["E"][8]["data"]["positions"][0]["x"]=1.0000000000001
    if name=="salt":return example(salt=True),example("y",salt=True)
    if name=="clock":y["E"][5]["data"]["round"]=.1
    if name=="seed":y["E"][2]["data"]["random"]=8
    if name=="stale":y["R"][3]["data"]["previous"]={"episode":"x"}
    if name=="wire":y["R"][4]["data"]["wire"]+=" "
    if name=="mixed":y["R"][5]["data"]["id"]=22
    if name=="moved-row":y["R"][5]["data"]["legal"].reverse()
    if name=="return":y["R"][7]["data"]["target"]=50
    if name=="spawn":y["R"][1]["data"]["initial"][1][1]=2.001
    return a,y


def manual():
    from prefix import run
    accepted={}
    for name in ("copy","renamed","reordered","score","same-action","late","missing","fork","suffix",
                 "pre","same-tick","salt","clock","seed","spawn"):
        r=run(inputs(name))
        f=r["layers"]
        if name in ("copy","renamed"):
            need(all(t["kind"] in ("missing","same") for t in f.values()),name)
        if name in ("reordered","score","same-action"):
            k={"reordered":"legal","score":"score","same-action":"six"}[name]
            need(f[k+"/h0"]["kind"]=="value" and f["goal/h0"]["kind"]=="same",name)
        if name=="late":need(f["goal/h0"]["kind"]=="time" and r["fork"] is None,name)
        if name=="missing":need(f["senses/h0"]["kind"]=="missing",name)
        if name in ("fork","suffix","same-tick","pre"):
            need(r["fork"]["split"][1]["goal"]==30 and r["decision"]["verdict"]=="REJECT_STRICT",name)
            need(("xy/h0" in r["decision"]["counterexamples"])==(name=="pre"),name)
        if name=="salt":need(r["fork"]["sameSix"] and r["fork"]["oppositeMarginsWithCommonBase"],name)
        if name=="suffix":need(r["fork"]==accepted["fork"]["fork"] and r["decision"]==accepted["fork"]["decision"],name)
        if name in ("clock","seed","spawn"):
            key={"clock":"setup","seed":"engineSeed","spawn":"spawn"}[name]
            need(f[key]["kind"]=="value",name)
        accepted[name]=r
    rejected={}
    for name,reason in (("stale","previous"),("wire","wire"),("mixed","join"),("moved-row","join"),("return","join")):
        try:run(inputs(name))
        except Fault as ex:
            need(ex.args[0]==reason,"wrong-rejection",name,str(ex))
            rejected[name]=str(ex)
        else:raise Fault("missed",name)
    return accepted,rejected
