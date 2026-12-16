"""Offline invariants, including full episodes through the independent G1 reference."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import torch

from calibrate import ARCHIVE
from eval_sim import PARENT, RUNS, logits, ref
from maps import ROOT, bfs, extract
from ppo_train import gae
from sim_env import Batch, DT, handwritten_follow, library


def archive_topology():
    # Structural audit only. Never insert runtime edges into the training graph.
    tables = set()
    games = set()
    with ZipFile(ARCHIVE) as z:
        for name in z.namelist():
            if not Path(name).match("graph*.jsonl"):
                continue
            with z.open(name) as f:
                for line in f:
                    row = json.loads(line)
                    if row["kind"]=="observation":
                        d = row["data"]
                        games.add(row["game"])
                        tables.add(json.dumps([d["ids"],d["links"],d["defaults"]]))
                        break
    if len(tables)!=1:
        raise ValueError("expected one native layout")
    ids,links,defaults = json.loads(tables.pop())
    path = ROOT.parents[1]/"sub/deep_meet_on_the_battleground.sub"
    rooms,_,edges,_ = extract(path)
    assert sorted(rooms)==ids
    recorded = {tuple(sorted((ids[i],ids[j]))) for i,l in enumerate(links) for j in l}
    return dict(ship=path.name,games=len(games),rooms=len(ids),nativeEdges=len(recorded),
                matchingDefaults=sum(rooms[i]["waypoint"]==j for i,j in zip(ids,defaults)),
                matchingEdges=len(recorded.intersection(edges)),onlyNative=sorted(recorded-set(edges)),
                onlyXml=sorted(set(edges)-recorded))


def invariants():
    groups = [library(split) for split in ("train","validation","holdout")]
    ships = [set(m.ship for m in layouts) for layouts in groups]
    assert len(set.union(*ships))==sum(map(len,ships)) and len(ships[-1])>=4
    for layouts in groups:
        for m in layouts:
            assert m.ids==sorted(m.ids) and m.n>=6 and len(bfs(m.links,0))==m.n
            for i in range(m.n):
                _,legal = ref.domain(m.ids,m.links,i)
                assert legal==np.flatnonzero(m.legal[i]).tolist()
                assert all(m.next[i,j] in m.links[i] for j in legal)
    # An early terminal must suppress both bootstrap and advantage from the padded suffix.
    r = torch.tensor([[1.,2.],[3.,100.]])
    v = torch.tensor([[.5,.1],[.2,80.]])
    _,target = gae(r,v,torch.tensor([[True,True],[True,False]]),.9,.8)
    torch.testing.assert_close(target[0], torch.tensor([1+.9*.2+.9*.8*(3-.2),2.]))
    # Valid keep wins an exact tie. The masked duplicate cannot absorb probability mass.
    x = torch.zeros(1,3,14)
    x[0,2,9] = 1
    lp = logits(torch.ones(1,3),x,torch.tensor([[True,False,False]])).softmax(1)
    torch.testing.assert_close(lp,torch.tensor([[.5,.5,0.,0.]]))
    assert lp.argmax(1).item()==0
    weights = ref.strict(PARENT.read_bytes())["layers"]
    views = games = 0
    for mode,agents in (("hunt",2),("sector",2),("sector",3)):
        for layout in (min(groups[0],key=lambda m:m.n),max(groups[0],key=lambda m:m.n)):
            env = Batch(layout,1,107,mode,agents)
            hidden = [ref.ZERO]*agents
            while env.live.any():
                obs = env.observe()
                for i in range(agents):
                    view = env.view(obs,i)
                    out = ref.forward(weights,view,hidden[i])
                    hidden[i] = out["after"]
                    ref.match(out["extra"],view["extra"],"extra",0.)
                    for j,row in enumerate(view["x"]):
                        for k,table,scale in ((0,env.own,24),(2,env.peer,24),(4,env.claim,5)):
                            stamp = float(table[i,j])
                            assert row[k]==min(1.,(env.t*DT-stamp)/scale)
                            assert row[k+1]==int(np.isfinite(stamp))
                        assert row[11:13]==layout.size[j].tolist()
                        assert row[13]==min(1.,env.gaps[i,j]/1500)
                    views += 1
                env.step(handwritten_follow(obs))
            games += 1
    return dict(layouts=sum(map(len,groups)),games=games,referenceViews=views)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive",action="store_true")
    args = parser.parse_args()
    report = invariants()
    if args.archive:
        report["archiveTopology"] = archive_topology()
    RUNS.mkdir(exist_ok=True)
    (RUNS/"verify_sim.json").write_text(json.dumps(report,indent=2)+"\n")
    print(report)
