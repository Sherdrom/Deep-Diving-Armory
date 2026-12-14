"""Hand-authored journal fragments, not simulated game rounds."""
import sys
from pathlib import Path
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit import summarize
from source import enc,require
import streams

T=9
G="test"
IDS=[31,32,39]


class Tape:
    def __init__(self):
        self.rows=[]
        self.q={}
        self.count={"h0":0,"h1":0}
        self.put(0,"starts",episode=G,ids=IDS[:2])

    def put(self,t,tag,**d):
        self.rows.append(dict(episode=G,ordinal=len(self.rows)+1,frame=t,channel=tag,data=d))

    def pick(self,t,s,goal=3,prev=None,call=1,legal=None):
        n=self.count[s]+1
        legal=[3,4] if legal is None else legal
        self.put(t,"enter",seat=s,origin=2,call=call)
        self.put(t,"before",seat=s,previous=deepcopy(prev))
        self.put(t,"route_inputs")
        line=len(self.rows)
        self.q[line]=dict(frame=t,seat=s,origin=2,call=call,seq=n,legal=legal,target=goal,
                          counter=len(self.q),choice=100+line,wire="test")
        self.put(t,"ranks",episode=G,id=IDS[int(s[-1])],seat=s,room=2,frame=t,seq=n,
                 legal=legal,previousSeq=prev["seq"] if prev else None,pick=dict(actual=goal,status="external"))
        if goal:
            self.put(t,"execution",seat=s,seq=n,goal=goal,origin=2,legal=legal)
            self.count[s]+=1
        self.put(t,"return",seat=s,call=call,target=goal or None)

    def send(self,t,s,goal=3,restored=False):
        self.put(t,"seek_enter",seat=s,active=0 if restored else self.count[s],goal=goal,origin=2)
        if restored:
            self.count[s]+=1
            self.put(t,"execution",seat=s,seq=self.count[s],goal=goal,origin=2,legal=None)
        for tag in ("callback","callback_return","seek_return"):
            self.put(t,tag,seat=s,seq=self.count[s],goal=goal)

    def end(self,t,s,issued,requests=1,prev=None,outcome="interrupted"):
        start=next(x for x in reversed(self.rows) if x["channel"]=="execution" and x["data"]["seat"]==s)
        x=start["data"]
        self.put(t,"actions",episode=G,actor=s,seq=self.count[s],target=x["goal"],origin=2,legal=x["legal"],
                 start=start["frame"],issued=issued,end=t,requests=requests,outcome=outcome,reason="test",previousSeq=prev)
        return self.rows[-1]["data"]

    def finish(self):
        self.put(T,"closure",episode=G,end=T,sampled=T,lost=False,fallbacks=0,counts=self.count)
        for k in ("senses","positions"):
            self.put(T,k,episode=G)
        return self


def check(tape,ok):
    results=[]
    for fn in (streams.scan,streams.index):
        args=tape.rows,tape.q,G,IDS,T
        try:
            parts=fn(*args)
            answer=summarize(tape.rows,tape.q,parts,T,[],fn.__name__)
        except (ValueError,KeyError,IndexError) as exc:
            if ok:
                raise
            results.append(type(exc).__name__+":"+str(exc))
        else:
            require(ok,"accepted mutation "+fn.__name__)
            results.append(answer)
    if ok:
        require(enc(results[0])==enc(results[1]),"fixture methods differ")
        return results[0]
    return results


def cases():
    log={}
    def good(name,x):
        obj=check(x.finish(),True)
        log[name]="matched"
        return obj
    require(good("no decision",Tape())["times"]["callback"]["neither"]["tail"]==[1,T],"empty")
    x=Tape()
    x.pick(1,"h0")
    x.pick(1,"h1")
    x.send(2,"h0")
    x.send(2,"h1")
    x.send(4,"h1")
    x.end(4,"h0",2)
    x.end(T,"h1",2,2,outcome="censored")
    z=good("equal seat-local seq, delayed, censored, window gap",x)
    require(z["times"]["callback"]["both"]["n"]==1 and z["times"]["window"]["both"]["n"]==3
            and z["times"]["callback"]["neither"]["longest"]==[5,T],"intersection")
    y=Tape()
    y.pick(1,"h0")
    y.send(1,"h0")
    y.put(1,"switches",actor="h0",episode=G,seq=1,frame=1,next="Listen",safety=False)
    p=y.end(1,"h0",1)
    y.pick(1,"h0",4,p,2)
    y.send(1,"h0",4)
    y.end(2,"h0",1,prev=1)
    z=good("same frame switch and delivery",y)
    require(z["seats"]["h0"]["duplicateFrameCalls"]==z["seats"]["h0"]["windowOverlap"]==
            z["seats"]["h0"]["sameFrameReceived"]==1,"same frame")
    c=Tape()
    c.pick(2,"h1")
    c.send(2,"h1")
    c.end(3,"h1",2)
    c.put(4,"enter",seat="h1",origin=2,call=2)
    c.put(4,"return",seat="h1",target=3,call=2)
    c.send(5,"h1",restored=True)
    c.end(6,"h1",5)
    z=good("cache and restoration",c)
    require(z["seats"]["h1"]["restoreCalls"]==1 and z["times"]["callback"]["either"]["n"]==1,
            "restore counted as ranked")
    a=Tape()
    a.pick(2,"h1",0,legal=[])
    a.pick(3,"h1",call=2,legal=[3])
    a.end(5,"h1",None,0)
    z=good("empty, forced, not issued",a)
    require(z["seats"]["h1"]["unissued"]==1 and z["times"]["callback"]["either"]["n"]==0,"unissued")
    cases=[
        (x,"callback","seat","h1"),(x,"callback_return","goal",8),
        (x,"seek_return","seq",99),(y,"switches","actor","h1"),
        (x,"ranks","id",32),(x,"execution","legal",[4,3]),
        (x,"actions","issued",3),(x,"actions","requests",100),(x,"closure","lost",True),
        (y,"return","target",7),(x,"enter","call",3)]
    for tape,tag,k,v in cases:
        tmp=deepcopy(tape)
        next(r for r in tmp.rows if r["channel"]==tag)["data"][k]=v
        log[tag+"."+k]=check(tmp,False)
    tmp=deepcopy(y)
    next(r for r in tmp.rows if r["channel"]=="before" and r["data"]["previous"])["data"]["previous"]["end"]=2
    log["forged receipt"]=check(tmp,False)
    tmp=deepcopy(x)
    tmp.rows.pop()
    log["cut tail"]=check(tmp,False)
    tmp=deepcopy(x)
    next(r for r in tmp.rows if r["channel"]=="callback_return")["channel"]="missing"
    log["lost return"]=check(tmp,False)
    tmp=deepcopy(x)
    next(r for r in tmp.rows if r["channel"]=="callback")["episode"]="foreign"
    log["wrong game"]=check(tmp,False)
    require(len(log)<=20,"fixture limit")
    return log


if __name__=="__main__":
    sys.stdout.buffer.write(enc(cases()))
