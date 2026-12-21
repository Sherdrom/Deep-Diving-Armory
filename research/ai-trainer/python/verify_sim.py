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
from maps import HOLDOUT, ROOT, VALIDATION, bfs, extract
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
    rooms,_,edges,_,_ = extract(path)
    assert sorted(rooms)==ids
    recorded = {tuple(sorted((ids[i],ids[j]))) for i,l in enumerate(links) for j in l}
    return dict(ship=path.name,games=len(games),rooms=len(ids),nativeEdges=len(recorded),
                matchingDefaults=sum(rooms[i]["waypoint"]==j for i,j in zip(ids,defaults)),
                matchingEdges=len(recorded.intersection(edges)),onlyNative=sorted(recorded-set(edges)),
                onlyXml=sorted(set(edges)-recorded))


def lock_layout():
    # A triangle with one bridge to a corridor. An identical first observation
    # must allow both edges, regardless of the referee's hidden choice of lock.
    links = [[1,2],[0,2,3],[0,1],[1,4],[3,5],[4]]
    m = Layout(dict(name="locks",ship="fixture",ids=list(range(1,7)),links=links,
                    rooms=[dict(center=[100*i,0],width=100,height=100) for i in range(6)],
                    edges=[dict(a=i,b=j,length=100,vertical=False)
                           for i,row in enumerate(links) for j in row if i<j]))
    return m


def check_locks():
    m = lock_layout()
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
    # A reachable detour follows 0->2->1. Only an unreachable goal gets
    # cancelled and excluded for thirty seconds, including the keep slot.
    np.testing.assert_array_equal(env.known, [True, False, True, False])
    np.testing.assert_array_equal(env.at, [2, 2, 1, 0])
    assert env.goal[0] == 1 and not env.blocked[0]
    assert env.goal[2] == -1 and env.blocked[2] and not obs[3][2, 3]
    assert env.retry[2, 3] == env.t + int(30/DT) and not obs[1][2, 0]
    with np.testing.assert_raises(ValueError):
        env.step(np.array([1, 0, 3, 2]))
    env.step(np.array([1, 0, 0, 2]))
    assert env.at[0] == 1 and env.at[2] == 0
    assert not env.observe()[3][2,3] and env.observe()[3][2,2]
    np.testing.assert_array_equal(env.locked,[[0,1],[1,3]])
    assert env.metrics["lockBlocked"] == .5 and env.metrics["detour"] == .5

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
    s_env.prey[:] = (s_env.at + 1) % m.n
    s_env.ord_at[:] = s_env.at[:, None]
    s_env.alert_until[:] = 15.
    s_env.awake[:] = True
    s_env.clue[:] = s_env.prey
    s_env.clue_at[:] = s_env.clue_since[:] = 0.
    s_obs = s_env.observe()
    s_act = handwritten_follow(s_obs)
    cf = s_env.cmd_features(s_act)
    assert cf.shape == (2, 12) and np.all(np.isfinite(cf)) and np.all((cf >= 0) & (cf <= 1))
    s_env.step(s_act, np.array([1, 2]))
    assert s_env.metrics["cmdPush"] == 1.0 and s_env.metrics["cmdConverge"] == 2.0


def invariants():
    check_locks()
    groups = [library(split) for split in ("train","validation","holdout")]
    ships = [set(m.ship for m in layouts) for layouts in groups]
    assert len(set.union(*ships)) == sum(map(len, ships))
    assert ships[1] == VALIDATION and ships[2] == HOLDOUT
    for layouts in groups:
        for m in layouts:
            assert m.ids==sorted(m.ids) and m.n>=6 and len(m.spawn) >= 6
            for i in range(m.n):
                _,legal = ref.domain(m.ids,m.links,i)
                assert legal==np.flatnonzero(m.legal[i]).tolist()
                assert all(m.next[i,j] in m.links[i] for j in legal)
                assert set(np.flatnonzero(m.reachable[i])) == set(bfs(m.links, i))
                assert not m.legal[i, ~m.reachable[i]].any()
    # An early terminal must suppress both bootstrap and advantage from the padded suffix.
    r = torch.tensor([[1.,2.],[3.,100.]])
    v = torch.tensor([[.5,.1],[.2,80.]])
    _,target = gae(r,v,torch.tensor([[True,True],[True,False]]),.9,.8)
    torch.testing.assert_close(target[0], torch.tensor([1+.9*.2+.9*.8*(3-.2),2.]))
    # Valid keep wins an exact tie. The masked duplicate cannot absorb probability mass.
    x = torch.zeros(1,3,18)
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


def deployed_stack():
    from selfplay_train import WEIGHTS, Policy, ModuleHeads, CombatHead, clamp_tactics, sha256_file

    torch.set_num_threads(1)
    def load(cls, name):
        return cls.restore((WEIGHTS / name).read_bytes()).float().eval()

    defender, attacker = load(Policy, "sector_g1_model.json"), load(Policy, "g1_model.json")
    command = load(CommandHead, "sector_cmd.json")
    modules, combat = load(ModuleHeads, "g2_model.json"), load(CombatHead, "combat_model.json")
    tactics = clamp_tactics(json.loads((WEIGHTS / "tactics.json").read_bytes()))
    hashes = {p.name: sha256_file(p) for p in sorted(WEIGHTS.glob("*.json"))}
    return (defender, command, attacker, modules, combat, tactics), hashes


def frozen_arena(seed, batch):
    """Post-selection diagnostics only. No league reads, updates, fitting or ranking."""
    from selfplay_train import eval_5v5

    (d, cmd, a, g, combat, tac), hashes = deployed_stack()
    rows = []
    for i, layout in enumerate(library("holdout")):
        stats = eval_5v5([layout], d, cmd, a, batch, seed + i, "neural", g, g, tac, tac,
                         combat_def_net=combat, combat_atk_net=combat)
        rows.append(dict(map=layout.name, seed=seed + i, **stats))
    return dict(split="holdout", selection=False, weights=hashes, rows=rows)


def native_tempo(ep):
    """Same sample boundary as the simulator. Unobserved events remain censored."""
    from calibrate_arena import round_drops
    injury = down = None
    units = (ep.get("opening") or {}).get("units", [])
    contact = 0.
    for frame in ep.get("frames", []):
        rows = frame["units"]
        # Removed actors no longer appear in GuardSystem's table.
        lost = any(u["alive"] == "0" for u in rows) or (units and len(rows) < len(units))
        if injury is None and (lost or any(float(u["hp"]) < .995 for u in rows)):
            injury = frame["t"]
        if down is None and lost:
            down = frame["t"]
        contact += .5 * sum(u["eng"] == "1" and u["alive"] == "1" for u in rows)
    return dict(nativeInjury=injury, nativeDown=down, nativeContactSeconds=contact,
                nativeRoundDrops=round_drops(ep))


def paired_arena(path):
    """Replay mirror starts with deployed weights. Frame data never enters the simulator."""
    from selfplay_train import eval_5v5
    (defender, command, attacker, modules, combat, tactics), _ = deployed_stack()
    layouts = [m for split in ("train", "validation", "holdout") for m in library(split)]
    rows = []
    with path.open() as f:
        for line in f:
            if not line.strip():
                continue
            ep = json.loads(line)
            j = ep["job"]
            if j["arm"] != "mirror" or any(j.get(f"team{s}{head}") for s in (0, 1)
                                         for head in ("G1", "Cmd", "G2", "Combat", "Tactics")):
                raise ValueError("expected native mirror jobs using the deployed weights")
            home, entry = j["home"], j["target"]
            m = next(m for m in layouts if m.ship == j["map"])
            opening = ep.get("opening")
            if opening and "hulls" in opening:
                from maps import build, ROOT
                ship = ROOT.parents[1] / "sub" / (m.ship + ".sub")
                m = next(Layout(row) for row in build(ship, opening) if home in row["ids"] and entry in row["ids"])
            else:
                m = next(m for m in layouts if m.ship == j["map"] and home in m.ids and entry in m.ids)
            result = eval_5v5([m], defender, command, attacker, 1, j["seed"],
                              g2_def_net=modules, g2_atk_net=modules, tactics0=tactics, tactics1=tactics,
                              combat_def_net=combat, combat_atk_net=combat,
                              tier=j.get("tier", 7), opening_units=opening["units"] if opening else None,
                              openings=[(home, entry)], seconds=j["maxFrames"] / 60.,
                              factions=(j["team0Faction"], j["team1Faction"]))
            winner = "team0" if result["defWinRate"] else "team1" if result["atkWinRate"] else "timeout"
            # Outcome frames are used only below, after the simulation has finished.
            samples = [u for f in ep.get("frames", []) for u in f["units"] if u["alive"] == "1"]
            outside = sum(int(u["hull"]) not in m.ids for u in samples)
            rows.append(dict(map=m.ship, seed=j["seed"], home=home, entry=entry, tier=j.get("tier", 7),
                             layout="native" if opening and "hulls" in opening else "authored",
                             hulls=m.n, edges=len(m.passages), outsideLayoutSamples=outside, aliveSamples=len(samples),
                             patrolDecisions=result["patrolDecisions"], combatDecisions=result["combatDecisions"],
                             hpLost=result["hpLost"], contactSeconds=result["contactSeconds"],
                             simInjury=result["firstInjurySeconds"] if result["injuryGames"] else None,
                             simDown=result["firstDownSeconds"] if result["downGames"] else None,
                             roundsFired=result["roundsFired"], impacts=result["impacts"],
                             knifeHits=result["knifeHits"], **native_tempo(ep),
                             sim=winner, simSeconds=result["meanSeconds"],
                             native=ep["winner"], nativeSeconds=ep["seconds"]))
    if not rows:
        raise ValueError("no native games")
    from selfplay_env import load_arena_cal
    from guard_runtime import DAMAGE_MODEL, weapon_scale
    report = dict(games=len(rows), rows=rows, damageModel=DAMAGE_MODEL, weaponScale=weapon_scale(load_arena_cal()))
    report["outcomeMatches"] = sum(r["native"] == r["sim"] for r in rows)
    report["secondsMAE"] = round(float(np.mean([abs(r["nativeSeconds"] - r["simSeconds"]) for r in rows])), 2)
    report["outsideLayoutSamples"] = sum(r["outsideLayoutSamples"] for r in rows)
    measured = [r for r in rows if r["nativeRoundDrops"] is not None]
    if measured:
        def rate(shots, seconds):
            exposure = sum(r[seconds] for r in measured)
            return round(sum(r[shots] for r in measured) / exposure, 4) if exposure else None
        report["roundsPerContactSecond"] = dict(games=len(measured),
            nativeLowerBound=rate("nativeRoundDrops", "nativeContactSeconds"),
            sim=rate("roundsFired", "contactSeconds"))
    for event in ("Injury", "Down"):
        paired = [(r["native" + event], r["sim" + event]) for r in rows
                  if r["native" + event] is not None and r["sim" + event] is not None]
        report["first" + event] = dict(
            paired=len(paired), secondsMAE=round(float(np.mean([abs(a-b) for a,b in paired])), 2) if paired else None,
            nativeCensored=sum(r["native" + event] is None for r in rows),
            simCensored=sum(r["sim" + event] is None for r in rows))
    for source in ("native", "sim"):
        counts = {outcome: sum(row[source] == outcome for row in rows)
                  for outcome in ("team0", "team1", "timeout")}
        report[source] = dict(**counts, meanSeconds=round(float(np.mean([r[source+"Seconds"] for r in rows])), 2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive",action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--frozen-arena", type=int, metavar="SEED", help="report-only 5v5 on the holdout ships")
    parser.add_argument("--batch", type=int, default=8)
    group.add_argument("--arena", type=Path, help="compare a native mirror trajectory JSONL with frozen weights")
    args = parser.parse_args()
    if args.frozen_arena is not None:
        if args.batch < 1 or args.frozen_arena < 0:
            parser.error("expected a positive batch and nonnegative seed")
        print(json.dumps(frozen_arena(args.frozen_arena, args.batch), indent=2))
        raise SystemExit
    if args.arena:
        print(json.dumps(paired_arena(args.arena), indent=2))
        raise SystemExit
    report = invariants()
    if args.archive:
        report["archiveTopology"] = archive_topology()
    RUNS.mkdir(exist_ok=True)
    (RUNS/"verify_sim.json").write_text(json.dumps(report,indent=2)+"\n")
    print(report)
