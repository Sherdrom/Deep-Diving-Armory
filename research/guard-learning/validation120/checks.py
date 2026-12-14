"""Preseal, fixture-only. Decode through both readers, never call an optimizer."""
import sys
from pathlib import Path
from copy import deepcopy

sys.path.insert(0,str(Path(__file__).resolve().parent))
import evidence as e


def run(root):
    rejected=[]
    def deny(label,reason,fn):
        try:
            fn()
        except ValueError as ex:
            actual=ex.reason if isinstance(ex,e.Reject) else str(ex)
            e.eq(actual,reason,label,"wrong-reason")
            rejected.append([label,actual])
        else:
            raise AssertionError(label)

    with e.archive(root) as z:
        sys.path.insert(0,str(root/"policy113"))
        import whole,admission
        e.need(not admission.AUTHORIZED,"fixture","unexpected-grant")
        anchor=whole.Anchor(e.STATE,e.MODEL,e.START)
        report={}
        for case in e.FIX:
            f=e.Evidence(z,e.NAME+"/"+case)
            b,_=e.identity(f,case)
            cp=f.obj("state.json")
            e.parent(cp)
            m=anchor.restore(cp)
            info,samples,reward,_=admission.decode(root/case/"fixture",b["r"],b["s"],m,e.START,e.c.RULE)
            check=e.audit(z,case)
            e.eq(info,b["s"]["decoded"],case,"reference")
            e.need(check["teamReward"]==reward and len(samples)==check["stats"]["requests"] and
                   check["nextCursor"]==info["next"],case,"join")
            report[case]=dict(decode=info,judge=check["judge"],counts=check["stats"])
            deny(case,"non-native",lambda:e.grant(b))

        f=e.Evidence(z,e.NAME+"/testflow")
        b,en=e.identity(f,"testflow")
        ev,raw,_=e.sessions(f,b)
        vs,deaths,uses,_,_=e.judge(ev,b,en)
        def journal(changes):
            events,stream=deepcopy((uses,raw))
            changes(events,stream)
            return e.c.runtime(stream,b["job"],b["a"]["actors"],events,vs["ticks"],m)
        def change(path,value):
            def mutate(events,raw):
                x=events
                for key in path[:-1]:
                    x=x[key]
                x[path[-1]]=value
            return mutate
        deny("counter","policy-draw",lambda:journal(change([0,1,"counter"],160)))
        deny("draw","policy-draw",lambda:journal(change([1,1,"draw"],.5)))
        deny("duplicate-ticket","join",lambda:journal(change([1,1,"ticket"],uses[0][1]["ticket"])))
        deny("foreign-seat","join",lambda:journal(change([0,1,"ticket","seat"],"h1")))
        deny("probability","behavior",lambda:journal(change([1,1,"evaluation","probabilities",0],0.0)))
        deny("consumed","consumption",lambda:journal(change([1,2,"index"],-1)))
        deny("stale-mask","policy-draw",lambda:journal(change([1,1,"maskHash"],"a"*64)))
        def lost(_ev,raw):
            x=next(x for x in raw if x["channel"]=="before" and x["data"]["previous"])
            x["data"]["previous"]=None
        deny("receipt-erased","previous",lambda:journal(lost))
        deny("reward-copy","reward-copy",lambda:e.c.reward_copy(b["s"],False))
        deny("credit-twice","duplicate-reward",lambda:e.c.reward_copy(dict(b["s"],labels=[1]),True))
        deny("old-parent","snapshot/start",lambda:anchor.restore(f.obj("parent.json")))
        deny("changed-velocity","parent",lambda:e.parent(dict(cp,velocity=[0.]*64)))
        deny("stale-start","snapshot/start",lambda:whole.Anchor(e.STATE,e.MODEL,160).restore(cp))
        grant=dict(schema="native-grant/1",state=e.STATE,policy=e.MODEL,start=e.START,entries=[])
        deny("self-grant","no current native authorization",lambda:admission.native(cp,anchor,grant,e.digest(grant)))
        deny("wrong-scope","fixture isolation",lambda:admission.admit(b["r"],b["s"]))
        req=b["r"]["requests"][0]
        out=uses[0][1]
        context=req["context"]
        wire=raw[req["input"]-1]["data"]["wire"]
        inp={k:context[k] for k in ("game","seat","frame","seq","origin","legal")}
        inp.update(wire=wire,mask=req["mask"],counter=e.START)
        sample=dict(kind="sample",case="ordered-six",request=inp,output=out,consumed=True,issued=None)
        deny("repeated-sample","draw clock",lambda:whole.episode(context["game"],[sample,sample],1,e.START,m))
        deny("without-consumption","consumption",lambda:whole.episode(context["game"],
             [dict(sample,consumed=False)],1,e.START,m))
        e.need(len(rejected)==19 and not admission.AUTHORIZED,"fixture","scope")
        return dict(scope="synthetic-only",synthetic=report,negative=rejected,updates=0,authorized=False)


if __name__=="__main__":
    sys.stdout.buffer.write(e.enc(run(Path(sys.argv[1]).resolve())))
