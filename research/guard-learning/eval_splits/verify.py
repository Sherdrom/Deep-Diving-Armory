"""Second reader. No generator import. Rebuild from DOM, all-pairs distances and 110-V metadata."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
from xml.dom import minidom
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
OLD = Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives/opening-isolation-110V-gENobMT4.zip"
PIN = "3108c4cc60ed94db896d9af42c49c53aa8eec10699b17b79f6c66547b78b56ce"
NEW = "deep_meet_on_the_battleground1"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def key(x):
    return digest((json.dumps(x,sort_keys=True,indent=2)+"\n").encode())


def parse(raw):
    doc = minidom.parseString(gzip.decompress(raw))
    nodes = [el for el in doc.documentElement.childNodes if el.nodeType==el.ELEMENT_NODE]
    rects = {int(el.getAttribute("ID")):list(map(int,el.getAttribute("rect").split(",")))
             for el in nodes if el.tagName=="Hull"}
    distances = []
    for center in (False,True):
        inside, links = {}, []
        for el in nodes:
            if el.tagName!="WayPoint":
                continue
            d = dict(el.attributes.items())
            if d.get("IsDisabled","").casefold()=="true" or d.get("spawn","path" if center else "").casefold()!="path":
                continue
            x,y = float(d["x"])+(8 if center else 0), float(d["y"])-(8 if center else 0)
            for i,(left,top,w,h) in rects.items():
                if 0<=x-left<=w and 0<=top-y<=h:
                    inside[d["ID"]] = i
                    break
            links.extend((d["ID"],v) for k,v in d.items() if k.casefold().startswith("linkedto"))
        mat = {i:{j:0 if j==i else 999 for j in rects} for i in rects}
        for a,b in links:
            if a in inside and b in inside and inside[a]!=inside[b]:
                i,j = inside[a],inside[b]
                mat[i][j]=mat[j][i]=1
        for k in rects:
            for i in rects:
                for j in rects:
                    mat[i][j] = min(mat[i][j], mat[i][k]+mat[k][j])
        distances.append(mat)
    return rects, distances


def geometry(r, i, j):
    orders=[]
    for s,t in ((i,j),(j,i)):
        x,y,w,h=r[s]
        a,b,c,d=r[t]
        orders.append([[w,h],[c,d],abs((2*x+w)-(2*a+c)),y-b])
    return key(min(orders))


def options(r, m):
    fits = [i for i in r if r[i][2]>=300 and r[i][3]>=168]
    first = [i for i in fits if list(m[0][i].values()).count(1)>=3]
    layers = {}
    for i in first:
        one = [j for j in fits if m[0][i][j]==1]
        two = [j for j in fits if m[0][i][j]==2] if one else []
        layers[i]=[[i],one or [i],two or one or [i]]
    return layers


def available(m,i,j,d):
    return d>0 and all(v[i][j]==d and list(v[i].values()).count(1)>=3 for v in m)


def panel(rows, used=frozenset(), shapes=frozenset(), chosen=()):
    if len(chosen)==6:
        return list(chosen)
    for k,(s,jump,i,j,sig) in enumerate(rows):
        if {i,j}&used or sig in shapes or sum(prev[1]==jump for prev in chosen)>=3:
            continue
        out=panel(rows[k+1:],used|{i,j},shapes|{sig},chosen+(rows[k],))
        if out:
            return out
    return None


def draws(r,m,blocked,busy):
    layers=options(r,m)
    def choose(stream, seq):
        while True:
            k=stream.getrandbits(len(seq).bit_length())
            if k<len(seq):
                return seq[k]
    unique={}
    counts=Counter()
    for s in range(210000,214096):
        if s in busy or s%16 not in (3,7,10,14):
            continue
        counts["tier8Duo"]+=1
        generator=random.Random(s+34712)
        i=choose(generator,list(layers))
        d={3:0,7:1,10:2,14:1}[s%16]
        j=choose(generator,layers[i][d])
        if [choose(generator,range(k)) for k in (2,5,2)]!=[0,1,0]:
            continue
        counts["scriptMatch"]+=1
        g=geometry(r,i,j)
        if g not in blocked and available(m,i,j,d):
            counts["admissibleDraws"]+=1
            unique.setdefault((i,j),(s,d,i,j,g))
    chosen=panel(list(unique.values()))
    check(chosen is not None,"no panel")
    order=sorted(chosen,key=lambda a:(sum(x[1]==a[1] and x[0]<a[0] for x in chosen),-a[1]))
    return order,dict(counts),len(unique)


def verify(archive):
    meta=(HERE/"manifest.json").read_bytes()
    check(digest(meta)==PIN,"manifest hash")
    manifest=json.loads(meta)
    def read(path):
        return subprocess.check_output(["git","--no-replace-objects","cat-file","blob",manifest["revision"]+":"+path],
                                       cwd=HERE.parents[2],env=dict(os.environ,GIT_OPTIONAL_LOCKS="0",
                                       GIT_NO_LAZY_FETCH="1",GIT_ALLOW_PROTOCOL=""))
    for p,expected in manifest["sources"].items():
        check(digest(read(p))==expected,"source "+p)
    maps={}
    for name,meta in manifest["layouts"].items():
        raw=read("sub/"+name+".sub")
        check(digest(raw)==meta["sha"],"layout "+name)
        maps[name]=parse(raw)
    check(digest(archive.read_bytes())=="32e96af38bc447c863962215af98653d6ce018c5aa555aedbae674c8b0cb029e","110 archive")
    with ZipFile(archive) as z:
        raw=z.read("census.json")
    check(digest(raw)=="18361f9df6efaf15587fd5cc5c0237525bccf5b396b8eb04923ba40d7b832daa","110 census")
    c=json.loads(raw)["data"]
    records=[(x["seed"],x["layout"],x["home"],x["target"]) for x in c["history"]]
    busy=set(c["reservedSeeds"])
    for x in c["proposals"]:
        f=x["fixture"]
        records.append((x["seed"],f["layout"],f["home"],f["target"]))
        busy.add(x["seed"])
    veto={geometry(maps[n][0],i,j) for _,n,i,j in records}
    check(len(records)==manifest["historyRows"] and key(sorted(records))==manifest["historySha"]
          and len(busy)==manifest["reservationCount"] and len(veto)==manifest["excludedShapes"],"reservation binding")
    for n,(r,m) in maps.items():
        valid={geometry(r,i,j) for i,ls in options(r,m).items() for d in (1,2) for j in ls[d]
               if available(m,i,j,d)}-veto
        check(len(valid)==manifest["layouts"][n]["distinctStaticAfterVeto"],"capacity "+n)
    r,m=maps[NEW]
    order,counts,size=draws(r,m,veto,busy)
    check(counts==manifest["counts"] and size==manifest["directed"],"filter counts")
    items=[]
    detail=[]
    for seed,d,i,j,g in order:
        items.append(dict(seed=seed,sub=manifest["layouts"][NEW]["sha"],fixture=dict(layout=NEW,home=i,
            target=j,side=-1,hops=d,hunterKit=0,entrantKit=1,hunters=2)))
        via=sorted(k for k in r if d==2 and m[0][i][k]==m[0][k][j]==1)
        detail.append(dict(seed=seed,group=g,rects=[r[i],r[j]],via=via))
    check(detail==manifest["panel"],"geometry order")
    for i,suffix in enumerate(("01","02","03","all")):
        f="openings-"+suffix+".json"
        b=(HERE/f).read_bytes()
        expected=dict(schema="native-eval-openings/1",set="n8dev"+suffix,
                      openings=items if suffix=="all" else items[2*i:2*i+2])
        check(digest(b)==manifest["openings"][f]==key(expected),f)
    return dict(status="STATIC_MATCH",manifest=PIN,groups=len(order),layouts=1,
                seeds=[x[0] for x in order],oldShapes=len(veto),runtimeVerified=False,finalHoldout=0)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--census",type=Path,default=OLD,help="exact metadata-only 110-V ZIP")
    print(json.dumps(verify(cli.parse_args().census),sort_keys=True))
