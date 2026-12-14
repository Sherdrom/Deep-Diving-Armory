"""Rejection fixtures over the two existing layouts. No seed generator calls."""
import copy
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import isolation as p


def main(repo):
    p.guard()
    docs,meta,_=p.frozen(repo)
    maps={name:p.Layout(name,doc) for name,doc in docs.items()}
    blocked={maps[name].key(a,b) for name,a,b in p.KNOWN.values()}
    rejected=[]

    def refuse(name,why,func,*args):
        try:
            func(*args)
        except ValueError as e:
            p.need(str(e)==why,(name,str(e)))
            rejected.append(name)
            return
        raise AssertionError(name)

    def specimen(old):
        name,a,b=p.KNOWN[old]
        sid=110000+old%16
        # Artificial metadata with a changed seed; never a sampled proposal.
        return dict(seed=sid,opening="dda-duty-"+str(sid),fixture=dict(layout=name,home=a,target=b,
                    hunters=2,hunterKit=0,entrantKit=1,side=-1,hops=1), geometry=f"{name}:{a}:{b}",
                    identity=p.ROLES,rooms=[a,a,b],offsets=[70,30,-100],layoutSha256=p.DIGESTS[name],
                    status=p.STATIC,ready=False,key=maps[name].key(a,b),split="development")

    for old in p.KNOWN:
        x=specimen(old)
        refuse("relabel-"+str(old),"used or reserved",p.screen,[x],blocked,set(),maps)
        y=copy.deepcopy(x)
        y["fixture"]["home"],y["fixture"]["target"]=y["fixture"]["target"],y["fixture"]["home"]
        refuse("reverse-"+str(old),"used or reserved",p.screen,[y],blocked,set(),maps)
    # Unit tests of the split checker with an intentionally empty history only.
    a=specimen(27255)
    p.screen([a],set(),set(),maps)
    b=copy.deepcopy(a)
    b.update(seed=a["seed"]+16,split="evaluation-candidate")
    b["fixture"].update(side=1,entrantKit=4)
    refuse("cross-split-alias","duplicate group",p.screen,[a,b],set(),set(),maps)
    refuse("seed-reserved","used or reserved",p.screen,[a],set(),{a["seed"]},maps)
    for field,value in (("mode","X"),("tier",9),("seats",["h1","h0"]),("opponentTeam",0)):
        refuse(field,"role identity",p.screen,[dict(a,identity={**p.ROLES,field:value})],set(),set(),maps)
    for field,value,reason in [("key","renamed","geometry key"),("ready",True,"unsupported promotion"),
                               ("opening","alias","fixture identity"),("layoutSha256","0"*64,"map identity"),
                               ("offsets",[0,0,0],"fixture identity"),("split","other","allocation")]:
        refuse(field,reason,p.screen,[dict(a,**{field:value})],set(),set(),maps)
    refuse("changed-layout","layout digest",p.verify_layout,p.LAYOUTS[0],b"changed")
    refuse("forbidden-field","non-metadata",p.check_metadata,[dict(meta[0],extra=1)]+meta[1:])
    p.need(len(rejected)==18,"test budget")
    return dict(synthetic=True,rejected=rejected,positive=1,games=0)


if __name__=="__main__":
    sys.stdout.buffer.write(p.dump(main(Path(sys.argv[1]))))
