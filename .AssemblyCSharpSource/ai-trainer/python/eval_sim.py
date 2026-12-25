"""Paired greedy evaluation and independent binary64 checks on live simulator views."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter

import numpy as np
import torch

import graph_network as ref
from graph_torch import CommandHead, Policy
from sim_env import Batch, ROOT, library, handwritten_follow, summarize

RUNS = ROOT/"runs"
PARENT = ROOT/"models/g1_model.json"


def tensors(obs, device, dtype=torch.float32):
    return tuple(torch.as_tensor(v, device=device, dtype=torch.bool if i==3 else dtype)
                 for i,v in enumerate(obs))


def logits(scores, x, mask):
    # Keep uses the same node score as its masked duplicate, once, in slot zero.
    keep = x[:,:,9].bool()
    current = scores.masked_fill(~keep,-torch.inf).amax(1,keepdim=True)
    # With every room excluded, slot zero means wait. Avoid all -inf softmax rows.
    wait = ~(keep.any(1, keepdim=True) | mask.any(1, keepdim=True))
    current = torch.where(wait, torch.zeros_like(current), current)
    return torch.cat((current,scores.masked_fill(~mask,-torch.inf)),1)


def next_memory(previous, proposed, scene, mask):
    """Quiet and waiting rows have no neural decision to commit."""
    acting = mask.any(1) | scene[:, 0].bool()
    return torch.where(acting[:, None], proposed, previous)


def decode(indices, x):
    return torch.where(indices==0,(2*x[:,:,9]+x[:,:,8]).argmax(1),indices-1)


@torch.no_grad()
def play(layouts, net, mode, batch, seed, forget=False, teams=(2,), lock_rate=.5, cmd_head=None):
    rows, outcomes = [], []
    start = perf_counter()
    for idx,m in enumerate(layouts):
        for a in teams:
            env = Batch(m,batch,seed+100*idx+a,mode,a,lock_rate)
            if net is not None:
                param = next(net.parameters())
                h = param.new_zeros((batch*a,64))
                adj = torch.as_tensor(m.adj,device=h.device,dtype=h.dtype)
            while env.live.any():
                obs = env.observe()
                cmd = None
                if net is None:
                    actions = handwritten_follow(obs)
                else:
                    x,s,e,mask = tensors(obs,h.device,h.dtype)
                    # Dead trajectories never re-enter this batch.
                    i = torch.as_tensor(np.flatnonzero(env.live.repeat(a)),device=h.device)
                    out = net(x[i],adj,s[i],e[i],h[i])
                    pick = logits(out.scores,x[i],mask[i]).argmax(1)
                    actions = env.at.copy()
                    chosen = decode(pick,x[i])
                    actions[i.cpu().numpy()] = chosen.cpu().numpy()
                    if cmd_head is not None:
                        cfeat = torch.as_tensor(env.cmd_features(actions),device=h.device,dtype=h.dtype)
                        row_idx = torch.arange(len(i),device=h.device)
                        clogits = cmd_head(out.fused, out.g[row_idx, chosen], cfeat[i])
                        cmd = np.zeros(batch*a, dtype=int)
                        cmd[i.cpu().numpy()] = clogits.argmax(1).cpu().numpy()
                    if not forget:
                        h[i] = next_memory(h[i], out.hidden, s[i], mask[i])
                env.step(actions, cmd)
            rows.append(env.result())
            outcomes.append(env.win)
    report = summarize(rows,perf_counter()-start)
    report["byMap"] = [dict(name=m.name,agents=a,**row)
                       for (m,a),row in zip(((m,a) for m in layouts for a in teams), rows)]
    return report,np.concatenate(outcomes)


def check_model(path, mode):
    """Replay sequential real views. Re-pin only a disposable copy of the CLI input contract."""
    ref.check_spec(ref.strict((ROOT/"models/g1_architecture.json").read_bytes()))
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    weights = ref.model(raw,sha)
    net = Policy.restore(raw)
    requests, expected = [], []
    torch_error = 0.
    with torch.no_grad():
        for k,m in enumerate(library("train")):
            a = 3 if mode=="sector" and k%2 else 2
            env = Batch(m,8,900+k,mode,a)
            old = ref.ZERO
            h = torch.zeros((1,64),dtype=torch.float64)
            for step in range(5):
                obs = env.observe()
                view = env.view(obs,0)
                result = ref.forward(weights,view,old)
                ref.match(view["extra"],result["extra"],"extra",0.)
                old = result["after"]
                x,s,e,mask = tensors(tuple(v[:1] for v in obs),"cpu",torch.float64)
                y = net(x,torch.from_numpy(m.adj),s,e,h)
                h = y.hidden
                index = logits(y.scores,x,mask).argmax(1)
                target = m.ids[decode(index,x).item()] if mask.any() or s[0,0] else None
                if target != result["goal"]:
                    raise ValueError("argmax mismatch")
                requests.append(dict(x=view["x"],links=m.links,scene=view["scene"],extra=view["extra"],
                                     reset=step==0,local=[0.]*8))
                targets = dict(scores=result["allScores"],after=old,value=result["value"],
                               fused=result["fused"],nodes=result["nodes"])
                expected.append(targets)
                for name,t in zip(targets,y):
                    torch_error = max(torch_error,ref.match(t[0].tolist(),targets[name],name,1e-11))
                env.step(handwritten_follow(obs))
                if not env.live[0]:
                    break
    RUNS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNS) as td:
        folder = Path(td)
        (folder/"g1_model.json").write_bytes(raw)
        (folder/"g2_model.json").write_bytes((ROOT/"models/g2_model.json").read_bytes())
        contract = ref.strict((ROOT/"models/g3_contract.json").read_bytes())
        contract["graphModel"] = sha
        (folder/"g3_contract.json").write_text(json.dumps(contract))
        # Isolate all build output, including obj, from the source tree.
        subprocess.run(["dotnet","build",ROOT/"csharp/AiTrainer.Core.csproj","--nologo",
                        "--artifacts-path",folder/"build"],check=True,stdout=subprocess.DEVNULL)
        dll = folder/"build/bin/AiTrainer.Core/debug/AiTrainer.Core.dll"
        proc = subprocess.run(["dotnet","--roll-forward","Major",dll,folder],input="".join(json.dumps(q)+"\n" for q in requests),
                              capture_output=True,text=True)
        if proc.returncode:
            raise RuntimeError(proc.stderr)
    outputs = [ref.strict(line) for line in proc.stdout.splitlines()]
    error = max(ref.match(o[k],t[k],k,1e-11) for o,t in zip(outputs,expected,strict=True) for k in t)
    if max(error,torch_error)>=1e-11:
        raise ValueError("binary64 parity")
    return dict(sha256=sha,views=len(outputs),maxAbsCSharp=error,maxAbsTorch=torch_error)


@torch.no_grad()
def g2_alignment(champion, parent, layout, seed=72000, steps=40, *, mode="hunt", g2_path=None):
    """Measure G1 latent drift and flip rates on the frozen G2 heads."""
    from selfplay_env import Arena5v5, g2_local_features
    if g2_path is None:
        g2_path = ROOT.parents[1] / ".AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/Weights/g2_model.json"
    payload = g2_path.read_bytes()
    g2 = json.loads(payload)["heads"]
    def head_score(name, fused, g_node, local):
        h = g2[name]
        w1 = torch.tensor([r[:-1] for r in h["hidden"]], dtype=torch.float32)
        b1 = torch.tensor([r[-1] for r in h["hidden"]], dtype=torch.float32)
        w2 = torch.tensor([r[:-1] for r in h["score"]], dtype=torch.float32)
        b2 = torch.tensor([r[-1] for r in h["score"]], dtype=torch.float32)
        return (torch.tanh(torch.cat([fused, g_node, local], -1) @ w1.T + b1) @ w2.T + b2).squeeze(-1)
    env = Arena5v5(layout, 24, seed, n0=2, n1=2)
    side = 0 if mode == "sector" else 1
    def advance(actions):
        if side == 0:
            env.step(actions, None, env.at[1].ravel())
        else:
            env.step(env.core, None, actions)
    adj = torch.as_tensor(layout.adj, dtype=torch.float32)
    from copy import deepcopy
    p_net, q_net = deepcopy(parent).float(), deepcopy(champion).float()
    hp, hq = torch.zeros(48, 64), torch.zeros(48, 64)
    cos_f, cos_g = [], []
    flips = {k: 0 for k in ("space", "cooperation", "state", "interaction", "breach")}
    samples = dict.fromkeys(flips, 0)
    for _ in range(steps):
        obs = env.observe_attacker() if side else env.observe_defender()
        x, s, e, mask = tensors(obs, "cpu")
        po = p_net(x, adj, s, e, hp)
        qo = q_net(x, adj, s, e, hq)
        hp, hq = next_memory(hp, po.hidden, s, mask), next_memory(hq, qo.hidden, s, mask)
        acting = mask.any(1) | s[:, 0].bool()
        if not acting.any():
            advance(env.at[side].ravel())
            continue
        cos_f.append(torch.nn.functional.cosine_similarity(po.fused[acting], qo.fused[acting], dim=-1).mean().item())
        cos_g.append(torch.nn.functional.cosine_similarity(po.g[acting].reshape(-1, 32), qo.g[acting].reshape(-1, 32), dim=-1).mean().item())
        act = decode(logits(po.scores, x, mask).argmax(1), x)
        idx = torch.arange(48)
        pg, qg = po.g[idx, act], qo.g[idx, act]
        sp, valid, coop, state, inter, breach = map(torch.as_tensor, g2_local_features(obs, act.numpy(), env, side))
        def best(fused, node):
            k = sp.shape[1]
            score = head_score("space", fused[:,None,:].expand(-1,k,-1), node[:,None,:].expand(-1,k,-1), sp)
            return score.masked_fill(~valid, -torch.inf).argmax(-1)
        multi = acting & (valid.sum(1) > 1)
        flips["space"] += int(((best(po.fused, pg) != best(qo.fused, qg)) & multi).sum())
        samples["space"] += int(multi.sum())
        for key, loc, threshold in (("cooperation", coop, 0.), ("state", state, 0.),
                                    ("interaction", inter, -.25), ("breach", breach, -.15)):
            head = "interaction" if key == "breach" else key
            changed = ((head_score(head, po.fused, pg, loc) > threshold) !=
                       (head_score(head, qo.fused, qg, loc) > threshold))
            flips[key] += int((changed & acting).sum())
            samples[key] += int(acting.sum())
        advance(act.numpy())
    return dict(g2Sha256=hashlib.sha256(payload).hexdigest(), fusedCos=float(np.mean(cos_f)), gCos=float(np.mean(cos_g)),
                samples=samples, flips={k: v / samples[k] if samples[k] else None for k, v in flips.items()})


def evaluate(path, mode, batch, seed, lock_rate=.5, previous=None):
    layouts = library("holdout")
    champion = Policy.restore(path.read_bytes())
    parent = Policy.load_or_expand(PARENT.read_bytes())
    cmd_path = path.with_name(f"{mode}_best_cmd.json")
    cmd_head = CommandHead.restore(cmd_path.read_bytes()) if mode=="sector" and cmd_path.is_file() else None
    result = dict(mode=mode,split="holdout",seed=seed,batch=batch,checks=check_model(path,mode),
                  g2Alignment=g2_alignment(champion,parent,layouts[0],seed,mode=mode),
                  lockRate=lock_rate if mode=="hunt" else 0)
    if cmd_head is not None:
        result["cmdSha256"] = hashlib.sha256(cmd_path.read_bytes()).hexdigest()
    teams = (1,2) if mode=="sector" else (2,)
    models = [("ppo",champion,cmd_head),("parent",parent,None),("handwritten",None,None),("zeroGRU",champion,cmd_head)]
    if previous:
        raw = previous.read_bytes()
        result["previousSha256"] = hashlib.sha256(raw).hexdigest()
        models.append(("previous",Policy.load_or_expand(raw),None))
    for label,net,ch in models:
        report,wins = play(layouts,net,mode,batch,seed,label=="zeroGRU",teams,lock_rate,ch)
        report["switchesPerGame"] = report["switches"]*report["steps"]/max(1,report["games"])
        report["newTasksPerGame"] = report["newTasks"]*report["steps"]/max(1,report["games"])
        if label=="ppo":
            reference = wins
        else:
            report["ppoOnlyWins"] = int((reference & ~wins).sum())
            report["otherOnlyWins"] = int((~reference & wins).sum())
        result[label] = report
        print(label,{k:v for k,v in report.items() if k!="byMap"},flush=True)
    print("g2Alignment",result["g2Alignment"])
    print(result["checks"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode",choices=["hunt","sector"],default="hunt")
    parser.add_argument("--model",type=Path)
    parser.add_argument("--batch",type=int,default=96)
    parser.add_argument("--seed",type=int,default=72000)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--lock-rate",type=float,default=.5)
    parser.add_argument("--previous",type=Path,help="additional frozen checkpoint on identical openings")
    args = parser.parse_args()
    torch.set_num_threads(2)
    path = args.model or RUNS/f"{args.mode}_best_g1.json"
    start = perf_counter()
    report = evaluate(path,args.mode,args.batch,args.seed,args.lock_rate,args.previous)
    report["totalSeconds"] = perf_counter()-start
    (args.out or RUNS/f"{args.mode}_eval.json").write_text(json.dumps(report,indent=2)+"\n")
