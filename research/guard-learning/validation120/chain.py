"""Externally pinned two-hop provenance; no executable imports from game records."""
import ledger as c
from ledger import (test as need, equal as eq, digest, fields, sha, enc, MODEL, STATE, START,
                    P8, S8, BASE as LIB)

BASE="4c55c07d61b216bd63f0e7c823996d19e5db06db"
KEY="p119-27255-01"
NAME="probe119-pass-20261214-8lH04Ivf"
SOURCE="15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83"
GRANT="99efc3953ac119c2cb665350c109ab3490dec0d510efab9ecc8d133fe9a940be"
RECORD="656fa4cb045ccd023e53ef3a0b78da7147f5a211304829b63793225f6664daf3"
RECEIPT="46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff"
FREEZE="2e729d389ed9b131cf8b6ed85aa4d4ef45553ca319f419f65daa66750808f43b"
PLAN="d480cda7b4dd7f8b7889c65d015ef437dda08a4a469b2fd5c11a98d3f2b1db56"
AUTHORITY="1d0a41f503952d6ce00f15af25283521ab0c42afd4b66916dad18003ba028897"
JOBS="791010dcdd0456b6bc62bc38e8c5f288bb160e09e44c57a48f8ec417874634d1"
LINEAGE="004df3684c989f37be8bb1a1811a6b92484d93bacc361906a5399b7f96dc39a9"
JOB="9f27cccc9593b6262d920de17278bc2de042f03800af3d37b45f2e4429b88baf"
P9="3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e"
S9="5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749"
PR="ebbb78bea91197748faf678537a95e99f9c59fbb1a8d578920895979cdf47f2c"
PZIP="3cb786ab08b1762f47beb316e54bed18ae6111b1c3ba71239be23d66364ea4f0"
SB="1ce783490096b16176e2c04c5ff38b24aa9aae82f5341f2f847cee921a7ba9ed"
FILES={"bindings.json":GRANT,"episode.json":RECORD,"receipt.json":RECEIPT,"freeze.json":FREEZE,
       "state.json":STATE,"policy.json":MODEL,"plan.json":PLAN,"parent.json":S9,
       "authority.json":AUTHORITY,"jobs.json":JOBS,"lineage.json":LINEAGE,
       "source/release.json":"0dd54cadbd297dedc24367e5bf362093d7feae9114c69d856cd18001caa550e0",
       "SHA256SUMS":"3ae31bada3e7294754771d3b7158c1b4fd761d64e36b584f20a808e659f63d31",
       "27255/policy.sb":"f788a09031831c2ce94eb525e46a61f5bd9076a340fd8d3d56327ddd1c528ee4",
       "policy110/head.py":"27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba",
       "policy113/whole.py":"cefa9565df3c0fbe54d689f0f4ed1de028fead83990db67a968dd1401c091391",
       "policy113/admission.py":"c858956efc80bc8c42655ef0a763f2e93df2e9831cc45526235cf5ea97fc4221",
       "probe113/life.py":"62d3d89b96fee0f07c9f567f1778a7a88071bb7036c8efaab5aaa8dd2796133f"}
FIX={"testflow":"e03a03553b43bcd0a41f7196459a8b3badd883d6675dc3733028b815f89d6654",
     "testzero":"206893669c8145bda0a870d70db70fb7c22e2c547b80e95d3f914c3b8b300d00"}
OPT=dict(momentum=0.5,name="momentum-ascent/1",outputOnly=2,rate=0.24)
UPDATES=[
    ("probe115-pass-20261214-JN9StBSI","team-feedback-116V-cQUVwmb9",
     "p115-27255-01",44,P9,S9),
    ("probe117-pass-20261214-OpTZKo3I","native-resume-118V-EFN3iXHO",
     "p117-27255-01",8,MODEL,STATE)]
ROOT="policy110-20261214-8FdRtjJx"


def sources():
    return dict(base=BASE,archive=SOURCE,prior=PZIP,policy110=c.ZIP110,
                grants=[GRANT],pins=FILES,previousReceipt=PR,sandboxOriginal=SB)


def release(f,src,fixture,job):
    f.hashes({"source/release.json":FILES["source/release.json"],"lineage.json":LINEAGE,"parent.json":S9})
    spec=f.obj("source/release.json")
    scope="fixture" if fixture else "native"
    auth=f.obj("authority.json")
    fields(src["archives"],spec["archives"],"source","chain")
    fields(spec[scope],dict(authority=digest(auth),plan=digest(f.obj("plan.json")),
                            jobs=digest([job]),episode=job["episode"]),"release","identity")
    need(auth[scope]==[spec[scope]["plan"]] and auth["native" if fixture else "fixture"]==[]
         and digest([auth["job"]])==JOB and auth["root"]==S8 and
         auth["edges"]=={x["pin"]:"native" for x in spec["edges"]},"authority","scope")
    eq(job,dict(auth["job"],episode=job["episode"]),"release","scenario")
    build=f.obj("build119.json")
    f.hashes(build["inputs"])
    fields(build,dict(productionDefines=[],fixtureDefines=["OFFLINE116"],dda=src["dda"]),"build","identity")
    need(f.obj("engine.json")["Probe.dll"]==build["fixture" if fixture else "entry"],"build","entry")
    if not fixture:
        eq(f.obj("spent.json"),dict(attempts=1,retries=0,plan=PLAN,freeze=FREEZE,
           marker=sha((FREEZE+"\n").encode())),"collection","spent")


def parent(cp):
    fields(cp,dict(schema="six-checkpoint/1",step=10,cursor=START,seed=110,optimizer=OPT,
                   policy=MODEL,previous=S9),"state","anchor")
    need(len(cp["velocity"])==64 and all(map(c.finite,cp["velocity"])) and
         digest(cp["model"])==MODEL and digest(cp)==STATE,"state","parent")
    with c.read_zip(LIB/(NAME+".zip"),SOURCE) as z:
        f=c.Files(z,NAME)
        f.hashes(FILES)
        tree=f.obj("lineage.json")
        spec=f.obj("source/release.json")
        ah,rh=spec["archives"],spec["receipts"]
        need(ah[ROOT]==c.ZIP110 and ah[UPDATES[1][1]]==PZIP and rh[UPDATES[1][1]]==PR,
             "lineage","release")
        old=tree["root"]
        need(tree["schema"]=="six-lineage/1" and digest(old)==S8 and old["policy"]==P8 and
             len(tree["links"])==len(spec["edges"])==2,"lineage","root")
        eq(old["model"],c.snapshot(),"lineage","original")
        previous=None
        for j,(game,step,key,count,model,state) in enumerate(UPDATES):
            link=tree["links"][j]
            n=9+j
            with c.read_zip(LIB/(game+".zip"),ah[game]) as gz,c.read_zip(LIB/(step+".zip"),ah[step]) as uz:
                g,u=c.Files(gz,game),c.Files(uz,step)
                for item,name in ((g,game),(u,step)):
                    h=rh[name]
                    need(sha(item.read("receipt.json"))==h and item.read("receipt.json")==f.read("receipts/"+h+".json"),
                         name,"receipt")
                native=g.obj("receipt.json")
                received=u.obj("receipt.json")
                u.hashes(received["files"])
                g.hashes({"policy.json":old["policy"],"state.json":digest(old),"episode.json":native["record"],
                          "bindings.json":received["grant"]})
                fields(native,dict(episode=key,status="PASS",updates=0,authorized=False,trainingEligible=True),
                       game,"source")
                fields(native["decoded"],dict(start=old["cursor"],next=old["cursor"]+count,draws=count),
                       game,"draws")
                eq(g.obj("jobs.json"),[dict(f.obj("authority.json")["job"],episode=key)],game,"job")
                fields(received,dict(status="PASS",source=ah[game],episode=key,activeAuthorization=False,
                       updates=1,cursor=[old["cursor"],old["cursor"]+count],step=[n-1,n],model=model,
                       checkpoint=state,reward=native["reward"]),step,"update")
                if previous:
                    fields(received,dict(priorReceipt=previous,sourceReceipt=rh[game],
                           previous=digest(old),parent=old["policy"]),step,"chain")
                verified=u.obj("state-"+str(n)+".json")
                u.hashes({"state-"+str(n)+".json":state,"model-"+str(n)+".json":model})
                fields(verified,dict(seed=110,step=n,cursor=old["cursor"]+count,previous=digest(old),
                       policy=model,optimizer=OPT,model=u.obj("model-"+str(n)+".json")),step,"parent")
                fields(verified["model"],dict(base=old["model"]["base"],parent=old["policy"],step=n),step,"policy")
                fields(u.obj("optimizer-proof.json")["binding"],dict(archive=ah[game],grant=received["grant"],
                       record=native["record"],receipt=rh[game],game=key,anchor=digest(old),policy=old["policy"],
                       source="native",next=verified["cursor"],step=n),step,"proof")
                s=dict(archive=ah[game],draws=count,episode=key,job=JOB,kind="native",policy=old["policy"],
                       receipt=rh[game],record=native["record"],start=old["cursor"],state=digest(old))
                v=dict(kind="native",archive=ah[step],receipt=rh[step],source=digest(s),step=n,seed=110,
                       previous=digest(old),parent=old["policy"],oldVelocity=digest(old["velocity"]),
                       optimizer=digest(OPT),state=state,policy=model,velocity=digest(verified["velocity"]),
                       start=old["cursor"],next=verified["cursor"])
                eq(link,dict(source=s,update=v,state=verified,model=verified["model"]),step,"lineage")
                eq(spec["edges"][j],dict(game=game,update=step,pin=digest([s,v])),step,"edge")
                previous=rh[step]
                ancestor,old=old,verified
        eq(old,cp,"lineage","tip")
        eq(ancestor,f.obj("parent.json"),"lineage","previous")
        return ancestor,received["metrics"]["current"]


def carry_files(z):
    """Verbatim supporting evidence. The next archive/receipt cannot sign itself."""
    f=c.Files(z,NAME)
    out={"receipts/"+RECEIPT+".json":f.read("receipt.json")}
    for n in ("bindings","plan","authority","lineage","spent","jobs"):
        out["provenance/"+n+".json"]=f.read(n+".json")
    for row in f.obj("lineage.json")["links"]:
        for kind in ("source","update"):
            name="receipts/"+row[kind]["receipt"]+".json"
            out[name]=f.read(name)
    return out
