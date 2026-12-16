"""Offline invariants, including full episodes through the independent G1 reference."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import torch

from calibrate import ARCHIVE
from eval_sim import PARENT, RUNS, logits, ref
from graph_torch import CommandHead
from maps import ROOT, bfs, extract
from ppo_train import gae
from sim_env import Batch, DT, Layout, handwritten_follow, library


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


def check_locks():
    # A triangle with one bridge to a corridor. An identical first observation
    # must allow both edges, regardless of the referee's hidden choice of lock.
    links = [[1,2],[0,2,3],[0,1],[1,4],[3,5],[4]]
    m = Layout(dict(name="locks",ship="fixture",ids=list(range(1,7)),links=links,
                    rooms=[dict(center=[100*i,0],width=100,height=100) for i in range(6)],
                    edges=[dict(a=i,b=j,length=100,vertical=False)
                           for i,row in enumerate(links) for j in row if i<j]))
    env = Batch(m,2,107,lock_rate=0,inertia=False)
    env.cal.update(activeBlocked=0,activeUnknown=0)
    env.speed[:] = 1000
    env.at[:] = env.segment[:] = [0,0,1,1]
    env.prey[:] = env.destination[:] = 5
    env.wait[:] = 1000
    before = env.observe()
    env.locked[:] = [[0,1],[1,3]]
    for old,new in zip(before,env.observe()):
        np.testing.assert_array_equal(old,new)
    goals = np.array([1,2,3,0])
    env.step(goals)
    obs = env.observe()
    np.testing.assert_array_equal(obs[1][:,7],[1,0,1,0])
    np.testing.assert_array_equal(env.known,[True,False,True,False])
    np.testing.assert_array_equal(env.at,[0,2,1,0])
    # Retrying the first goal takes the alternate 0->2->1. Retrying
    # the disconnected bridge never advances, even after the initial report.
    env.step(np.array([1,0,3,2]))
    obs = env.observe()
    assert env.at[0]==2 and not env.blocked[0] and env.at[2]==1 and env.blocked[2]
    env.step(np.array([1,2,0,1]))
    assert env.at[0]==1 and env.at[2]==0
    assert not env.observe()[3][2,3] and env.observe()[3][2,2]
    np.testing.assert_array_equal(env.locked,[[0,1],[1,3]])
    assert env.metrics["lockBlocked"]==1.5 and env.metrics["detour"]==.5

    # Verify physical switching stall, door pause, and in-room final lease under inertia=True.
    env2 = Batch(m,1,108,lock_rate=0,inertia=True)
    env2.cal.update(activeBlocked=0,activeUnknown=0)
    env2.speed[:] = 400
    env2.at[:] = env2.segment[:] = [0,0]
    env2.prey[:] = env2.destination[:] = 5
    env2.wait[:] = 1000
    env2.observe()
    env2.step(np.array([1,2]))
    # First tick has start stall (0.25s), so neither hunter teleports across the room on tick 0.
    assert np.all(env2.at == 0) and env2.metrics["newTasks"] == 1.0 and env2.metrics["switches"] == 0.0
    # Mid-task turnaround switch imposes stall and increments switches.
    env2.observe()
    env2.step(np.array([2,2]))
    assert env2.metrics["switches"] == 0.5 and env2.stall[0] >= 0.50
    # Continuing until arrival enters final lease (scene[8]==1, all mask False).
    saw_final = False
    for _ in range(15):
        obs2 = env2.observe()
        if obs2[1][1,8] == 1:
            assert not obs2[3][1].any() and env2.goal[1] == env2.at[1]
            saw_final = True
            break
        env2.step(np.where(obs2[1][:,8]>0, env2.at, np.array([2,2])))
    assert saw_final, "expected final in-room lease"
    # Verify CommandHead canonical export/restore roundtrip and 1-elite + 2-ordinary sector squad.
    ch = CommandHead()
    raw_ch = ch.export()
    ch2 = CommandHead.restore(raw_ch)
    assert ch2.export() == raw_ch
    s_env = Batch(m, 2, 109, mode="sector", agents=1)
    s_obs = s_env.observe()
    s_act = handwritten_follow(s_obs)
    cf = s_env.cmd_features(s_act)
    assert cf.shape == (2, 8) and np.all(np.isfinite(cf)) and np.all((cf >= 0) & (cf <= 1))
    s_env.step(s_act, np.array([1, 2]))
    assert s_env.metrics["cmdPush"] == 1.0 and s_env.metrics["cmdConverge"] == 1.0


def invariants():
    check_locks()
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
