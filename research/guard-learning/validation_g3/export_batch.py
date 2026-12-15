"""Audit an inert BCL pack before projecting 100 synthetic fixtures. No native approval path."""
from pathlib import Path
import json
import sys
from hashlib import sha256

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from g3_reader import CONTRACT,TAGS,old,require
from g3_reader import fields, eq, review_game
from reference import strict

ROOT=HERE.parent
KINDS={"observation","proposal","rank_bind","commit","keep","return"}
STREAMS=("graph","modules","joint","intent","point","runtime","events")
VECTOR_PIN="6d2ddcd8d46f25873ca389dfde460e8f58561a9a2c9ab179da2f04c4266c7e30"


def encode(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n").encode()


def frozen(folder, sha):
    profile=strict(old.pinned((ROOT/"intent_batch/contract.json").read_bytes(),CONTRACT))
    eq(profile["tags"],list(TAGS),"tag order")
    eq(sorted(profile["trajectory"]["graphKinds"]),sorted(KINDS),"contract rows")
    summary=strict(old.pinned((folder/"bcl.json").read_bytes(),sha))
    fields(summary,"simulation only",contract=CONTRACT,schema="g3-bcl/1",source="synthetic",
           gameStarts=0,approvals=0,updates=0,groups=132)
    fields(summary["vectors"],"reference",external=VECTOR_PIN,cases=16)
    raw={}
    for n,digest in summary["files"].items():
        p=folder/n
        require(not Path(n).is_absolute() and ".." not in Path(n).parts and p.is_file() and
                p.resolve()==p and n not in raw,"sample file")
        raw[n]=old.pinned(p.read_bytes(),digest)
    return raw


def parse(files,case):
    info=strict(files[case+"/case.json"])
    require(set(info)=={"actors","game","mode","tag"},"case keys")
    eq(info["tag"],case.split("/")[1].split("_")[0],"external tag")
    return dict(info,g1=(ROOT/"intent_graph/model.json").read_bytes(),
                g2=(ROOT/"intent_modules/model.json").read_bytes(),
                records=strict(files[case+"/records.json"]),
                **{k:list(map(strict,files[case+"/"+k+".jsonl"].splitlines())) for k in STREAMS})


def export_batch(folder,sha):
    files=frozen(folder,sha)
    cases=sorted({name.rsplit("/",1)[0] for name in files if name.endswith("/case.json")})
    require(len(cases)==132 and {c for c in cases if c.startswith("samples/")}==
            {"samples/"+s for s in TAGS},"BCL set")
    expected={case+"/"+suffix for case in cases for suffix in
              ["case.json","records.json",*(k+".jsonl" for k in STREAMS)]}
    eq(sorted(files),sorted(expected|{"vectors.json"}),"file inventory")
    games=[]
    audits={}
    for name in ["samples/"+s for s in TAGS]+[n for n in cases if n.startswith("extra/")]:
        args=parse(files,name)
        audits[name]=review_game(**args)
        if name.startswith("samples/"):
            i=len(games)
            tag=TAGS[i]
            eq(args["tag"],tag,"slot")
            kind=int(tag[1:])%4
            terminal=dict(frame=600*(kind+1),win=kind%2==0)
            rows=[r for r in args["graph"] if r["kind"] in KINDS]
            require(all(0<=r["frame"]<=terminal["frame"] for r in args["graph"]),"synthetic horizon")
            games.append(dict(tag=tag,game=args["game"],seed=27255,actors=args["actors"],
                              terminal=terminal,graph=rows))
    require(len({g["game"] for g in games})==100,"duplicate game")
    require(sum(audits["samples/"+s]["behavior"]["draws"] for s in TAGS)>0,"empty batch")
    return dict(schema="intent-batch/1",batch="g3-first-100-001",contract=CONTRACT,graphModel=old.PARENT,
                modulesModel=old.CHILD,source="synthetic",archive=None,games=games),audits


if __name__=="__main__":
    result,_=export_batch(Path(sys.argv[1]).resolve(),sys.argv[2])
    sys.stdout.buffer.write(encode(result))
