"""Read six content-addressed archives as data. No entry point from an archive is imported."""
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile

LIB=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
BASE="d19e342816a30d82661c647e59aa9fccb42c4437"
PINS=[
 ("probe115-pass-20261214-JN9StBSI","01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75","0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb"),
 ("team-feedback-116V-cQUVwmb9","0e0a62e3e99a5cfb9701c70acf82b7c61992f59ed5ec10a4cd45fc085025489c","74f278aaba54ed3baf6dcc1d7f93980853a5d1675a87b55b7eab34c91a9d7068"),
 ("probe117-pass-20261214-OpTZKo3I","c040bbcdcae409bb637259800dcf1ebbe26a8d00e692d7fc50d095e65724d6d2","fb56582d4bb3fd056f955aeffb2ee4b137e528bd3d6680c5af4d00757c33294a"),
 ("native-resume-118V-EFN3iXHO","3cb786ab08b1762f47beb316e54bed18ae6111b1c3ba71239be23d66364ea4f0","ebbb78bea91197748faf678537a95e99f9c59fbb1a8d578920895979cdf47f2c"),
 ("probe119-pass-20261214-8lH04Ivf","15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83","46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff"),
 ("native-positive-120V-YpbbsEEG","7764d9969306fa9eeac11518d74d5c5f40ea6cc0bb9495e404267ea13aac599a","2144de58486c69fa686d48286649ef036d81af31a20af22b6f4bebdc74f3f74c")]
MODELS=[
 ("845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6","46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9"),
 ("3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e","5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749"),
 ("adccd5fc672b6a8698bd0ebd7d9f476f0d8a0d07fe380bf8d9f2bff62ea93265","77ca2fc889f95d31877b6d11b7f9feae745af37821cd91051eb4a72481755e84"),
 ("5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01","bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9")]
GAMES=["p115-27255-01","p117-27255-01","p119-27255-01"]
EDGES=["8→9","9→10","10→11"]
CLOCK=[160,204,212,229]
SIGN=[-1,-1,1]
COUNTS=[(19,25),(4,4),(8,9)]
COLUMNS="own_age24 received_age24 reservation_age5 inverse_hops neighbor_age24 degree5".split()
EPS=1e-11
OBS=2e-12


class Mismatch(ValueError):
    pass


def need(ok,where):
    if not ok:
        raise Mismatch(where)


def enc(x):
    return (json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(x):
    return sha(enc(x))


def read(b):
    def pairs(items):
        d=dict(items)
        need(len(d)==len(items),"duplicate-key")
        return d
    def invalid(_):
        raise Mismatch("nonfinite")
    return json.loads(b,object_pairs_hook=pairs,parse_constant=invalid)


def same(x,y,where):
    need(enc(x)==enc(y),where)


def fields(obj,where,**expected):
    for k,v in expected.items():
        need(k in obj,where+"."+k+":missing")
        same(obj[k],v,where+"."+k)


def real(x):
    return type(x) in (float,int) and math.isfinite(x)


class Source:
    def __init__(self,i):
        name,self.pin,self.receipt=PINS[i]
        path=LIB/(name+".zip")
        need(path.is_file() and not path.is_symlink(),name+":path")
        raw=path.read_bytes()
        need(sha(raw)==self.pin,name+":zip")
        self.prefix=name+"/"
        self.z=zipfile.ZipFile(io.BytesIO(raw))
        need(len(self.z.namelist())==len(set(self.z.namelist())),name+":duplicates")
        self.r=self.obj("receipt.json",self.receipt)
        fields(self.r,name,status="PASS")

    def data(self,name,pin):
        b=self.z.read(self.prefix+name)
        need(sha(b)==pin,self.prefix+name+":sha")
        return b

    def obj(self,name,pin):
        return read(self.data(name,pin))

    def lines(self,name):
        return [read(x) for x in self.data("27255/"+name+".jsonl",self.r["raw"][name+".jsonl"]).splitlines()]


def pair(i):
    """Common trust boundary, before either ticket reader."""
    a,b=Source(2*i),Source(2*i+1)
    game=GAMES[i]
    start,end=CLOCK[i:i+2]
    n=end-start
    p,s=MODELS[i]
    q,t=MODELS[i+1]
    fields(a.r,game,episode=game,trainingEligible=True,authorized=False,updates=0,reward=SIGN[i])
    fields(b.r,game,episode=game,source=a.pin,step=[8+i,9+i],cursor=[start,end],
           model=q,checkpoint=t,denominator=1,updates=1,activeAuthorization=False,reward=SIGN[i])
    if i:
        fields(b.r,game,sourceReceipt=a.receipt,priorReceipt=PINS[2*i-1][2],parent=p,previous=s)
    old=a.obj("policy.json",p)
    new=b.obj(f"model-{9+i}.json",q)
    cp=a.obj("state.json",s)
    child=b.obj(f"state-{9+i}.json",t)
    fields(cp,game,model=old,policy=p,seed=110,cursor=start,step=i+8)
    fields(child,game,model=new,policy=q,previous=s,seed=110,cursor=end,step=i+9)
    for step,m in enumerate((old,new),i+8):
        fields(m,game,schema="ordered-six-residual/1",base=[1,0,0,4,1,0.5],step=step)
        need(len(m["theta"])==64 and all(map(real,m["theta"])),game+":theta")
    fields(new,game,parent=p)
    ep=a.obj("episode.json",a.r["record"])
    fields(ep,game,episode=game,schema="ordered-six-episode/2",source="native-development",
           initialCursor=start,nextCursor=end,model=p,checkpoint=s,columns=COLUMNS,seed=110,trainable=True)
    same(ep,dict(a.obj("assembled.json",a.r["assembled"]),trainable=True),game+":quality")
    fields(ep["verdict"],game,win=SIGN[i]>0,complete=True,ticks=[5400,5400,3960][i])
    need(digest(ep["verdict"])==a.r["verdict"],game+":verdict")
    job,=a.obj("jobs.json",a.r["plan"])
    fields(job,game,episode=game,seed=27255,mode="N")
    grant=a.obj("bindings.json",b.r["grant"])
    fields(grant,game,policy=p,state=s,start=start)
    item,=grant["entries"]
    fields(item,game,episode=game,record=a.r["record"],receipt=a.receipt,journal="27255")
    def get(name):
        return b.obj(name,b.r["files"][name])
    proof=get("optimizer-proof.json")
    witness=get("independent.json")
    fields(proof["binding"],game,policy=p,anchor=s,archive=a.pin,game=game,record=a.r["record"],
           receipt=a.receipt,grant=b.r["grant"],independent=digest(witness),source="native",step=i+9,next=end)
    fields(witness,game,episode=game,model=p,state=s,record=a.r["record"],denominator=1,
           teamReward=SIGN[i],nextCursor=end,authorizedByRecord=False)
    fields(proof["full"],game,denominator=1,start=start,next=end,feedback="SIGNAL")
    signed,=proof["perEpisode"]
    fields(signed,game,episode=game,draws=n,multi=n,start=start,next=end,signed=proof["full"]["gradient"])
    fields(a.r["stats"]["multi"],game,h0=COUNTS[i][0],h1=COUNTS[i][1])
    need(len(ep["requests"])==len(proof["terms"])==len(witness["terms"])==n,game+":denominator")
    # These are archived, unsigned score-function gradients. No differentiation/update call.
    for j,(r,v) in enumerate(zip(proof["terms"],witness["terms"])):
        for x in (r,v):
            need(len(x["gradient"])==64 and all(map(real,x["gradient"])),f"{game}:{j}:vector")
        need(max(abs(x-y) for x,y in zip(r["gradient"],v["gradient"]))<=EPS,f"{game}:{j}:prior-proof")
    for j,value in enumerate(signed["signed"]):
        need(abs(SIGN[i]*math.fsum(x["gradient"][j] for x in proof["terms"])-value)<=EPS,
             f"{game}:{j}:raw-sign")
    aep=a.lines("events")
    rt=a.lines("runtime")
    for k in ("route_inputs","ranks","actions"):
        same([x["data"] for x in rt if x["channel"]==k],a.lines(k),game+":"+k)
    a.z.close()
    b.z.close()
    return ep,job,old,new,aep,rt,proof["terms"],witness["terms"]


def guard(event,args):
    if event=="open":
        import os
        if args[2] & (os.O_WRONLY|os.O_RDWR|os.O_APPEND|os.O_CREAT|os.O_TRUNC):
            raise PermissionError("read only")
    if event.startswith(("socket.","subprocess.","ctypes.","os.system","os.exec","os.spawn",
                         "os.remove","os.rename","os.mkdir","os.link","os.chmod")):
        raise PermissionError("offline")
    if event=="import" and args[0].split(".")[0] in ("whole","head","admission","life"):
        raise PermissionError("audit only")
