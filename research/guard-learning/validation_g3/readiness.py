"""Read-only staging checks. No approval writer, preparation, engine, or optimizer entry."""
import argparse
import ast
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from calculus import pin
from export_batch import ROOT, encode
from g3_reader import CONTRACT, TAGS, old, require, eq, fields
from reference import strict

BATCH="g3-first-100-001"
RUN="ig3"+CONTRACT[:12]
READER="d1edcc32726bd75371950082d48a9d8ec2de20d2b68adb6a93d74027197a3a30"
PROGRAM="137e7c54d09a35bc3c0d023dd05c96e518eb22034fdf0e4b3983f061fd49742c"
TRAINER="5437d21a6c1ebb7a41b7a64129072fc4cc53e0b39cd94aa106dc106a548480db"
DLL="632df93f94e076921b6e892b63ded3ee1f2126f395ce3f762b79a323f0b5526b"
WATCHDOG="985ae78f8dd6422fc79dc735163c8d8ba0cf67d64bbdda1ee16b0e3a767a0dc3"
HOST_C="c4fee2aceb1103590707dec28562f28cf2d1a99520089b5e40082705a7e63a92"
BASE_MODEL="a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e"
PINS={"graph.json":old.PARENT,"modules.json":old.CHILD,"g3-contract.json":CONTRACT,
      "point.json":"70de7da2d539fdbcc36a3c219bcb51de5e437bcfefec2bceb16e90f756b87a53",
      "intent.json":"9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f",
      "image.json":"fb605473d289e8976d5416a769de697754da9ed616e932424f547bcc94bc6fe6"}
LIMITS=dict(cap=25,gate=420,grace=5,load=177,physical=12*2**30,disk=12*2**30,
            heap=512*2**20,growth=64*2**20,one=1536*2**20,pairRSS=2560*2**20,rss=4096*2**20,
            total=6000,process=5400,watch=5365,
            pressure="4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e")
LIB=Path(pwd.getpwuid(os.getuid()).pw_dir)/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
REG=LIB/BATCH
CLAIM=LIB/"patrol-g3-claims"/(RUN+".json")
APPROVAL=LIB/"patrol-g3-approvals"/(RUN+".json")
SIX=("g3_learning/learner.py","g3_learning/native.py","g3_learning/core.py",
     "g3_learning/replay.py","validation_graph/reference.py","validation_graph/stream.py")


def read(path,expected=None):
    require(path.is_file() and path.resolve()==path,"missing or linked "+path.name)
    raw=path.read_bytes()
    if expected is not None:
        eq(pin(raw),expected,"digest "+path.name)
    return raw


def external(path,expected):
    require(path.stat().st_nlink==1 and not path.stat().st_mode & 0o022 and path.stat().st_uid==os.getuid() and
            ROOT.parents[1] not in path.parents,"external document")
    raw=read(path,expected)
    doc=strict(raw)
    require(raw==encode(doc),"canonical external document")
    return doc


def inside(name):
    require(isinstance(name,str) and name and name==str(Path(name)) and
            not Path(name).is_absolute() and ".." not in Path(name).parts and
            "\\" not in name and name!=".","relative file")
    return name


def programs():
    # Identity-only call. An unchanged collector is also pinned to each individual source.
    files={n:pin(read(ROOT/n)) for n in SIX}
    eq(pin(encode(files)),TRAINER,"learner implementation")
    inventory=read(HERE/"program.json",PROGRAM)
    inv=strict(inventory)
    fields(inv,"DDA",dda=DLL,image=PINS["image.json"])
    for name,digest in inv["files"].items():
        read(ROOT/inside(name),digest)
    read(HERE/"g3_reader.py",READER)
    read(ROOT/"intent_batch/contract.json",CONTRACT)
    read(ROOT/"intent_graph/model.json",old.PARENT)
    read(ROOT/"intent_modules/model.json",old.CHILD)
    read(ROOT/"spatial_move/model.json",PINS["point.json"])
    current=subprocess.check_output([sys.executable,"-I","-B","-S","g3_host/issue.py","--inventory"],
                                    cwd=ROOT,timeout=60)
    require(current==inventory,"rebuilt capture inventory")
    return inv


def check_kit(doc):
    eq(doc,dict(schema="patrol-g3-kit-review/1",batch=BATCH,run=RUN,contract=CONTRACT,
                program=PROGRAM,reader=READER,graphModel=old.PARENT,modulesModel=old.CHILD),
       "kit scope")


def workspace(path):
    require(path.name==RUN and path.parent.parent==Path("/private/tmp") and
            re.fullmatch(r"dda-resident\.[A-Za-z0-9_-]{8}",path.parent.name),"host identity")
    return path.parent.name.split(".")[-1]


def stage(t,request_sha,review_sha,inv,*,archived=False):
    root=t/"pending"
    v=strict(read(root/"request.json",request_sha))
    fields(v,"request",schema="patrol-g3-release/1",mode="quad",groups=[list("abcd")],cap=25,
           model="patrol-g3/1",delay=4,training=False,updates=0)
    original=Path(v["root"])
    nonce=workspace(original)
    require(re.fullmatch("[0-9a-f]{64}",review_sha),"missing external kit digest")
    if not archived:
        require(t==original==t.resolve() and not t.stat().st_mode & 0o077,"private workspace")
    eq({str(p.relative_to(root)):pin(read(p)) for p in root.rglob("*") if p.is_file()},
       {**v["files"],"request.json":request_sha},"full pending inventory")
    for name,digest in v["expected"].items():
        read(t/"output"/inside(name),digest)
    eq(strict(read(root/"g3-program.json",PROGRAM)),inv,"actual kit program")
    for name,digest in PINS.items():
        read(root/name,digest)
    e=strict(read(root/"eval.json",v["evaluation"]))
    fields(e,"draft",schema="patrol-g3-draft/1",run=RUN,seeds=[27255]*25,training=False,
           holdout=False,updates=0,engineRandomnessLocked=False)
    fields(e["study"],"scope",batch=BATCH,window="g3",contract=CONTRACT,program=PROGRAM,
           reader=READER,kitReview=review_sha,behavior="intent-behavior/1",tags=list(TAGS),
           high="resume",active="graph",spaceMode="active",heads=old.NAMES,point=PINS["point.json"],
           parentDraws=0,graph=old.PARENT,modules=old.CHILD,controller=PINS["intent.json"],
           matrix={s:["active"]*25 for s in "abcd"},build=DLL,image=inv["image"],
           frameCap=5400,auditSeconds=420,windowSeconds=6000,start=0)
    eq(sorted(e["lanes"]),list("abcd"),"four published lanes")
    for lane in "bcd":
        eq(e["lanes"]["a"],e["lanes"][lane],"shared parent")
    fields(e["lanes"]["a"]["published"],"parent",step=219,model=BASE_MODEL,state=e["study"]["parent"])
    eq(e["extension"],dict(initial=e["study"]["parent"],snapshots={},receipt=None),"no other policy")
    obs=strict(read(root/"observation.json",v["observation"]))
    fields(obs,"sources",schema="patrol-g3-source/1",fixture=False,authorized=False,training=False,
           updates=0,evaluation=v["evaluation"])
    sources=obs["api"]["trial"]["sources"]
    eq(pin(encode(sources)),e["collector"],"actual collector")
    fields(sources["control"],"program files",**inv["files"])
    require(not any("recall" in k or "authority_host" in k for k in sources["control"]),"new observation")
    eq(obs["managed"]["GateHost.cs"],sources["control"]["g3_host/projected-host"],"actual host")
    eq(obs["api"]["trial"]["window"],"g3","observer window")
    for group,folder in (("managed","projected"),("readers","source")):
        for name,digest in obs[group].items():
            eq(v["files"][folder+"/"+inside(name)],digest,"projected bytes")
    for name,digest in inv["files"].items():
        if name.startswith("validation_") and name.endswith(".py"):
            eq(obs["readers"][Path(name).name],digest,"review source")
    rules=ast.parse(read(root/"source/rules.py"))
    limits,=[ast.literal_eval(n.value) for n in rules.body if isinstance(n,ast.Assign)
             and any(getattr(x,"id",None)=="LIMITS" for x in n.targets)]
    eq(limits,LIMITS,"resource and parent deadlines")
    image=strict(read(root/"image.json"))
    engine=strict(read(root/"engine.json"))
    eq(engine[image["path"]],DLL,"installed image")
    eq(engine["Probe"],WATCHDOG,"watchdog binary")
    eq(obs["readers"]["host115.c"],HOST_C,"watchdog source")
    if not archived:
        read(t/"tree/Probe",WATCHDOG)
        read(t/"tree"/inside(image["path"]),DLL)
        read(t/"tree/Probe.dll",engine["Probe.dll"])
    games=[]
    for lane in "abcd":
        out=t/"output"/lane
        h=v["expected"][lane+"/plan.json"]
        plan=strict(read(out/"plan.json",h))
        worker=strict(read(out/"freeze.json",v["expected"][lane+"/freeze.json"]))
        fields(worker,"entry",host=WATCHDOG,engineStarts=1,entry=engine["Probe.dll"],name=lane,
               exe=str(original/("unit-"+lane)/"game/Probe"),plan=h)
        limit=strict(read(out/"permit.json",worker["permit"]))
        fields(limit,"scope",scope="patrol-g3",authorized=False,training=False,updates=0,
               label=lane,retries=0,engineStarts=1,maxGames=25,plan=h)
        sb=read(out/"transport.sb").decode().splitlines()
        for name in ("network*","process-fork","process-exec","file-write*"):
            require("(deny "+name+")" in sb,"missing sandbox boundary")
        eq([x for x in sb if x.startswith("(allow process-") or "allow network" in x],
           ['(allow process-exec (literal "'+worker["exe"]+'"))'],"sandbox target")
        fields(plan,"worker",schema="patrol-g3-worker/1",scope="patrol-g3",cap=25,training=[],
               authorized=False,updates=0,engineRandomnessLocked=False,model=BASE_MODEL,
               evaluation=v["evaluation"])
        jobs=strict(read(out/"jobs.json",v["expected"][lane+"/jobs.json"]))
        require(len(jobs)==len(plan["jobs"])==25,"25 per process")
        for i,(record,job) in enumerate(zip(plan["jobs"],jobs)):
            game=f"res-{nonce}-{RUN}-{lane}-{i}-L"
            fields(record,"binding",ordinal=i,episode=game,scope="patrol-g3",arm="L",source="graph",
                   opening="dda-duty-27255",model=BASE_MODEL,authorized=False,trainable=False)
            eq(record["stream"]["start"],0,"parent offset")
            fields(job,"scenario",episode=game,geometry="deep_meet_on_the_battleground:71:40",
                   lifeRule="n8-single-life/1",seed=27255,build=DLL)
            games.append(game)
        eq(worker["keys"],games[-25:],"ordered episodes")
    return dict(run=RUN,request=request_sha,draft=v["evaluation"],collector=e["collector"],
                observer=v["observation"],entry=engine["Probe.dll"],games=games,authorized=False)


def fresh(t=None):
    paths=[REG/"review",REG/"step-0001",REG/"approval.json",REG/"capture-review.json",
           CLAIM,APPROVAL,LIB/"scheduler/in-flight.json"]
    if t:
        paths.extend([t/"spent.json",t/"ig3-claim.json"]+
                     [t/"output"/lane/"capture" for lane in "abcd"])
    for p in paths:
        require(not os.path.lexists(p),"already registered "+str(p))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    opts=parser.add_mutually_exclusive_group(required=True)
    opts.add_argument("--inventory", action="store_true")
    opts.add_argument("--check-kit",nargs=2,metavar=("KIT","PIN"))
    opts.add_argument("--check-request",nargs=4,metavar=("KIT","PIN","WORKSPACE","REQUEST_SHA"))
    args=parser.parse_args()
    inv=programs()
    check=dict(batch=BATCH,collectorProgram=PROGRAM,trainer=TRAINER,reader=READER,
               dependencies=len(inv["files"]),authorized=False,engineStarts=0,updates=0)
    t=None
    if not args.inventory:
        k,h,*rest=args.check_kit or args.check_request
        require(Path(k)==REG/"kit-review.json","registered kit path")
        check_kit(external(Path(k),h))
        if rest:
            t=Path(rest[0])
            check["pending"]=stage(t,rest[1],h,inv)
        check["kitReview"]=h
    fresh(t)
    sys.stdout.buffer.write(encode(check))


if __name__=="__main__":
    main()
