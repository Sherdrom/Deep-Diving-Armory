"""Pre-consumption audit for one G1/G2 window. No issuer, launcher or engine imports."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from modules_reader import CHILD, PARENT, NAMES, eq, fields, require, strict

NAME = "igm4acbf74c773d"
DRAFT = "97f821e3cd61ff7e67f477c1e15d3e8a15a307db5e57af2d5176770e9172fe09"
PROFILE = ["deep_meet_on_the_battleground:71:40","deep_close_combat_4:114:142"]
PINS = {
    "graph.json": PARENT,
    "modules.json": CHILD,
    "point.json": "70de7da2d539fdbcc36a3c219bcb51de5e437bcfefec2bceb16e90f756b87a53",
    "intent.json": "9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f",
    "image.json": "5dadd4a4c59b8499d9d7baa035a9ba5a5014838a355f217883b9d2241cbbe3c9",
}
BRAIN = "a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e"
DLL = "ea8815d6b6673ba737915736e39da1bff4a81a33ea3d70a031f3af02f8df6beb"
LIMITS = dict(cap=2,gate=180,grace=5,load=177,physical=12*2**30,disk=12*2**30,
              heap=512*2**20,growth=64*2**20,one=1536*2**20,rss=2560*2**20,
              total=600,process=600,watch=565,
              pressure="4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e")


def digest(path):
    require(path.resolve()==path and path.is_file(),"not a regular input")
    return sha256(path.read_bytes()).hexdigest()


def pinned(path,expected):
    eq(digest(path),expected,"changed "+path.name)
    return strict(path.read_bytes())


def check(t,rpin):
    root = t/"pending"
    v = pinned(root/"request.json",rpin)
    require(t.name==NAME and t.parent.parent==Path("/private/tmp") and
            t.parent.name.startswith("dda-resident.") and not t.stat().st_mode & 0o077,"workspace")
    fields(v,"request",schema="patrol-modules-release/1",mode="pair",groups=[["a","b"]],root=str(t),
           cap=2,model="patrol-modules/1",delay=4,training=False,updates=0)
    for name,sha in v["files"].items():
        require(".." not in Path(name).parts and not Path(name).is_absolute(),"input path")
        eq(digest(root/name),sha,"pending "+name)
    eq(v["evaluation"],DRAFT,"reviewed development draft")
    e = pinned(root/"eval.json",DRAFT)
    fields(e,"evaluation",seeds=[27255,27262],training=False,updates=0,holdout=False,run=NAME)
    fields(e["study"],"roles",graph=PARENT,modules=CHILD,spaceMode="active",parentDraws=0,
           auditSeconds=180,frameCap=5400,windowSeconds=600,build=DLL,high="resume",active="graph",
           matrix={"a":["shadow","active"],"b":["active","shadow"]},heads=NAMES,
           plan=digest(HERE.parent/"validation_graph/PLAN.md"),point=PINS["point.json"],controller=PINS["intent.json"])
    for name,sha in PINS.items():
        eq(digest(root/name),sha,"frozen "+name)
    eq(strict((root/"modules.json").read_bytes())["parent"],PARENT,"parent")
    eq(e["lanes"]["a"],e["lanes"]["b"],"identical route parent")
    fields(e["lanes"]["a"]["published"],"parent lineage",step=219,model=BRAIN)
    src = root/"source"
    for f in ("modules_reader.py","math_reader.py","stream.py","reference.py"):
        original = HERE/f if (HERE/f).exists() else HERE.parent/"validation_graph"/f
        eq(digest(src/f),digest(original),"reader "+f)
    rules = ast.parse((src/"rules.py").read_text())
    limits, = [ast.literal_eval(n.value) for n in rules.body if isinstance(n,ast.Assign)
               and any(getattr(t,"id",None)=="LIMITS" for t in n.targets)]
    eq(limits,LIMITS,"monitor")
    image = strict((root/"image.json").read_bytes())
    eq(digest(t/"tree"/image["path"]),DLL,"projected DDA")
    obs = pinned(root/"observation.json",v["observation"])
    fields(obs,"identities",fixture=False,authorized=False,training=False,updates=0,evaluation=v["evaluation"])
    eq(obs["managed"]["Resident.cs"],"67186362ea3af54816ba08db51031a8d756724e1f4c9a1189e621f3f71d76e90","graph receiver")
    for name in ("issue.py","host_patch.py","readback.py","check.py","GateHost.cs"):
        path = "modules_host/"+name
        eq(obs["api"]["trial"]["sources"]["control"][path],digest(HERE.parent/path),"host "+name)
    entry = digest(t/"tree/Probe.dll")
    fields(strict((root/"engine.json").read_bytes()),"runtime",**{"Probe.dll":entry,image["path"]:DLL})
    ids = []
    for slot in "ab":
        data = t/"output"/slot
        for name,sha in v["expected"].items():
            if name.startswith(slot+"/"):
                require(".." not in Path(name).parts,"worker path")
                eq(digest(t/"output"/name),sha,"worker "+name)
        frozen = strict((data/"freeze.json").read_bytes())
        fields(frozen,"worker identity",engineStarts=1,entry=entry,name=slot,
               exe=str(t/("unit-"+slot)/"game/Probe"),plan=v["expected"][slot+"/plan.json"])
        permit = pinned(data/"permit.json",frozen["permit"])
        fields(permit,"worker scope",scope="patrol-modules",authorized=False,training=False,
               updates=0,retries=0,label=slot,engineStarts=1,maxGames=2,plan=frozen["plan"])
        rules = (data/"transport.sb").read_text().splitlines()
        for block in ("network*","process-fork","process-exec","file-write*"):
            require("(deny "+block+")" in rules,"missing restriction "+block)
        eq([line for line in rules if line.startswith("(allow process-") or "allow network" in line],
           ['(allow process-exec (literal "'+frozen["exe"]+'"))'],"executable")
        plan = pinned(data/"plan.json",v["expected"][slot+"/plan.json"])
        # The worker lists training jobs. The enclosing request and permit use booleans.
        fields(plan,"sole purpose",schema="patrol-modules-worker/1",scope="patrol-modules",
               evaluation=DRAFT,model=BRAIN,cap=2,training=[],authorized=False,updates=0,
               engineRandomnessLocked=False)
        eq([j["episode"] for j in plan["jobs"]],frozen["keys"],"episode identities")
        require(len(plan["jobs"])==2 and not (data/"capture").exists(),"fresh lane")
        for i,j in enumerate(plan["jobs"]):
            fields(j,"job",ordinal=i,episode="res-"+t.parent.name.split(".")[1]+"-"+NAME+"-"+slot+"-"+str(i)+"-L",
                   scope="patrol-modules",geometry=PROFILE[i],opening="dda-duty-"+str(e["seeds"][i]),
                   source="graph",arm="L",authorized=False,trainable=False,model=BRAIN)
            eq(j["stream"]["start"],0,"stream start")
            ids.append(j["episode"])
    lib = Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
    for f in (t/"spent.json", t/"igm-claim.json",lib/"scheduler/in-flight.json",
              lib/"patrol-modules-approvals"/(NAME+".json"),lib/"patrol-modules-claims"/(NAME+".json")):
        require(not f.exists() and not f.is_symlink(),"unavailable window")
    return dict(request=rpin,run=NAME,evaluation=v["evaluation"],models=PINS,episodes=ids,limits=limits,
                collector=e["collector"],image=DLL,entry=entry,launcher=digest(src/"run.py"))


if __name__=="__main__":
    print(json.dumps(check(Path(sys.argv[1]),sys.argv[2]),sort_keys=True,indent=2))
