"""Small synthetic contract cases only. No use of the source records."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate109 as v


def run():
    g = dict(game="alpha", opening="g", geometry="pair")
    a, b = [1,0,.5,1,1,.2], [.5,1,1,.25,1,.8]
    def wire(values):
        ids = [9,4,5,7][:len(values)]
        ctx = dict(g, origin=11, frame=7, seq=1, seat="h0", call=1, legal=ids)
        raw = json.dumps(dict(context=ctx,packet=dict(version="route-descriptor/1",
                         rows=[dict(id=i,values=t) for i,t in zip(ids,values)])))
        return dict(wire=raw,binding=v.digest(raw.encode()))

    def change(field,value):
        obj = json.loads(wire([a,b])["wire"])
        obj["packet"]["rows"][0][field]=value
        raw = json.dumps(obj)
        return dict(wire=raw,binding=v.digest(raw.encode()))

    passed=[]
    def good(name, ok):
        if not ok:
            raise AssertionError(name)
        passed.append(name)

    def bad(reason, call):
        try:
            call()
        except ValueError as exc:
            good("reject/"+reason,str(exc)==reason)
        else:
            raise AssertionError("accepted "+reason)

    for name, values in (("empty",[]),("single",[b]),("multi",[a,b]),("duplicate",[a,b,a])):
        c,X = v.project(wire(values),g)
        good(name,v.unpad(v.pad(X,6)) == values)
    rank = dict(episode="alpha",seat="h0",frame=7,id=17,seq=1,room=11,previousSeq=None,
                legal=c["legal"],scores=[1,0,1],original=9,pick={"actual":9})
    good("first exact tie",v.selection(c,rank,17,None)==0)
    good("later equivalent",v.collisions(X,2,[1,0,1.0000000000000002])["earlier"])
    near = copy.deepcopy(X)
    near[2][1] = 1e-16
    good("no rounding", v.collisions(near,2,[1,0,2])["distinct"]==3)
    bad("wire digest", lambda:v.project(dict(wire([a]),binding="bad"),g))
    bad("cross game", lambda:v.project(wire([a]),dict(g,game="beta")))
    bad("candidate order", lambda:v.project(change("id",4),g))
    bad("unknown or invalid column",lambda:v.project(change("values",[None]+a[1:]),g))
    bad("context schema",lambda:v.project(with_label(wire([a])),g))
    bad("rank mismatch", lambda:v.selection(c,dict(rank,seat="h1"),17,None))
    bad("rank mismatch", lambda:v.selection(c,dict(rank,episode="beta"),17,None))
    bad("rank mismatch", lambda:v.selection(c,dict(rank,legal=[4,9,5]),17,None))
    bad("illegal choice", lambda:v.selection(c,dict(rank,original=6,pick={"actual":6}),17,None))
    bad("rank winner", lambda:v.selection(c,dict(rank,original=5,pick={"actual":5}),17,None))
    bad("wrong delivery",lambda:v.check_delivery(dict(previous=dict(seq=1,end=2)),None,7))
    bad("mask",lambda:v.unpad(dict(v.pad(X,4),legal=[True,False,True,True])))
    good("interrupted issued",v.valid(2, dict(issued=0,outcome="interrupted")))
    good("unissued",not v.valid(2,dict(issued=None,outcome="interrupted")))
    good("censored",not v.valid(2,dict(issued=1,outcome="censored")))
    good("forced",not v.valid(1,dict(issued=0,outcome="completed")))
    good("no observation history",v.project(wire([a]),g)[1] == [a])
    return dict(synthetic=len(passed), cases=passed)


def with_label(env):
    obj=json.loads(env["wire"])
    obj["context"]["choice"]=0
    raw=json.dumps(obj)
    return dict(wire=raw,binding=v.digest(raw.encode()))


if __name__=="__main__":
    v.lock()
    print(json.dumps(run()))
