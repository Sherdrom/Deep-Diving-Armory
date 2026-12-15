"""Pre-consumption audit for one G1/G2 observer window. No issuer, launcher or engine imports."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'validation_modules'))
from modules_reader import CHILD, PARENT, NAMES, eq, fields, require, strict

NAME = "iatf9af594abd1e"
DRAFT = "3ee8e4905be973d95ae1656ab0b9e4471674a6891089248b0576dea41c044d10"
PROFILE = ["deep_meet_on_the_battleground:71:40","deep_close_combat_4:114:142"]
PINS = {
    "graph.json": PARENT,
    "modules.json": CHILD,
    "point.json": "70de7da2d539fdbcc36a3c219bcb51de5e437bcfefec2bceb16e90f756b87a53",
    "intent.json": "9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f",
    "image.json": "c695eb39ed72edabe194ba5111595eaab3f223fac91afd01e1f6cfd804e1effd",
}
BRAIN = "a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e"
DLL = "f9af594abd1e76b38ac24387e500bb8f1d631ab9c0d8a8e2272d92ccf931bc12"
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
    fields(v,"request",schema="patrol-authority-release/1",mode="pair",groups=[["a","b"]],root=str(t),
           cap=2,model="patrol-authority/1",delay=4,training=False,updates=0)
    for name,sha in v["files"].items():
        require(".." not in Path(name).parts and not Path(name).is_absolute(),"input path")
        eq(digest(root/name),sha,"pending "+name)
    eq(v["evaluation"],DRAFT,"reviewed development draft")
    e = pinned(root/"eval.json",DRAFT)
    fields(e,"evaluation",seeds=[27255,27262],training=False,updates=0,holdout=False,run=NAME)
    fields(e["study"],"roles",graph=PARENT,modules=CHILD,
           observer="97c53ce0270bd4e3d57e91a4a52997e7d86fc65280f1919bb8d676d7aa6d7989",
           authorityPlan="f7c1a8ff118e4148097e3985bcbd9db9bdac5825d8109ba0837c8d7f602210f4",
           authority="intent-authority/1", window="authority",spaceMode="active",parentDraws=0,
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
        original = HERE.parent/"validation_modules"/f
        if not original.exists():
            original = HERE.parent/"validation_graph"/f
        eq(digest(src/f),digest(original),"reader "+f)
    eq(digest(src/"authority_reader.py"),e["study"]["observer"],"frozen reader")
    eq(digest(HERE/"PLAN.md"),e["study"]["authorityPlan"],"frozen review plan")
    eq(digest(src/"authority_check.py"),digest(HERE.parent/"authority_host/authority_check.py"),"envelope")
    eq(e["collector"],"ef250b0be7bf00bb18529bfd3d99f15338ac11f892c66af4511e4294021bab42","collector")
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
    control = obs["api"]["trial"]["sources"]["control"]
    require(not any("recall" in k for k in control),"foreign experiment")
    for k,expected_sha in control.items():
        if k.startswith(("authority_host/","validation_authority/")) and "projected-" not in k:
            eq(digest(HERE.parent/k),expected_sha,"controller "+k)
    eq(obs["managed"]["GateHost.cs"],"a989987f87c4adc92cbad2e4e1ffcd5d635dc51f4af46d6fba68bf1aedce4b2d","tape")
    eq(obs["managed"]["Entry.cs"],"c73f92f7fbf1586256cd5f0c7ccb5603a928bf6a4563139584258145774cc41b","motion")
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
        fields(permit,"worker scope",scope="patrol-authority",authorized=False,training=False,
               updates=0,retries=0,label=slot,engineStarts=1,maxGames=2,plan=frozen["plan"])
        rules = (data/"transport.sb").read_text().splitlines()
        for block in ("network*","process-fork","process-exec","file-write*"):
            require("(deny "+block+")" in rules,"missing restriction "+block)
        eq([line for line in rules if line.startswith("(allow process-") or "allow network" in line],
           ['(allow process-exec (literal "'+frozen["exe"]+'"))'],"executable")
        plan = pinned(data/"plan.json",v["expected"][slot+"/plan.json"])
        # The worker lists training jobs. The enclosing request and permit use booleans.
        fields(plan,"sole purpose",schema="patrol-authority-worker/1",scope="patrol-authority",
               evaluation=DRAFT,model=BRAIN,cap=2,training=[],authorized=False,updates=0,
               engineRandomnessLocked=False)
        eq([j["episode"] for j in plan["jobs"]],frozen["keys"],"episode identities")
        require(len(plan["jobs"])==2 and not (data/"capture").exists(),"fresh lane")
        for i,j in enumerate(plan["jobs"]):
            fields(j,"job",ordinal=i,episode="res-"+t.parent.name.split(".")[1]+"-"+NAME+"-"+slot+"-"+str(i)+"-L",
                   scope="patrol-authority",geometry=PROFILE[i],opening="dda-duty-"+str(e["seeds"][i]),
                   source="graph",arm="L",authorized=False,trainable=False,model=BRAIN)
            eq(j["stream"]["start"],0,"stream start")
            ids.append(j["episode"])
    lib = Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
    for f in (t/"spent.json", t/"iat-claim.json",lib/"scheduler/in-flight.json",
              lib/"patrol-authority-approvals"/(NAME+".json"),lib/"patrol-authority-claims"/(NAME+".json")):
        require(not f.exists() and not f.is_symlink(),"unavailable window")
    return dict(request=rpin,run=NAME,evaluation=v["evaluation"],models=PINS,episodes=ids,limits=limits,
                collector=e["collector"],image=DLL,entry=entry,launcher=digest(src/"run.py"))


if __name__=="__main__":
    print(json.dumps(check(Path(sys.argv[1]),sys.argv[2]),sort_keys=True,indent=2))
