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
from graph_torch import Policy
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
    return torch.cat((current,scores.masked_fill(~mask,-torch.inf)),1)


def decode(indices, x):
    return torch.where(indices==0,x[:,:,9].argmax(1),indices-1)


@torch.no_grad()
def play(layouts, net, mode, batch, seed, forget=False, teams=(2,), lock_rate=.5):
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
                if net is None:
                    actions = handwritten_follow(obs)
                else:
                    x,s,e,mask = tensors(obs,h.device,h.dtype)
                    # Dead trajectories never re-enter this batch.
                    i = torch.as_tensor(np.flatnonzero(env.live.repeat(a)),device=h.device)
                    out = net(x[i],adj,s[i],e[i],h[i])
                    pick = logits(out.scores,x[i],mask[i]).argmax(1)
                    actions = np.where(obs[3].any(1),obs[3].argmax(1),env.goal)
                    actions[i.cpu().numpy()] = decode(pick,x[i]).cpu().numpy()
                    if not forget:
                        h[i] = out.hidden
                env.step(actions)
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
                if m.ids[decode(index,x).item()] != result["goal"]:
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


def evaluate(path, mode, batch, seed, lock_rate=.5, previous=None):
    layouts = library("holdout")
    champion = Policy.restore(path.read_bytes())
    parent = Policy.restore(PARENT.read_bytes())
    result = dict(mode=mode,split="holdout",seed=seed,batch=batch,checks=check_model(path,mode),
                  lockRate=lock_rate if mode=="hunt" else 0)
    teams = (2,3) if mode=="sector" else (2,)
    models = [("ppo",champion),("parent",parent),("handwritten",None),("zeroGRU",champion)]
    if previous:
        raw = previous.read_bytes()
        result["previousSha256"] = hashlib.sha256(raw).hexdigest()
        models.append(("previous",Policy.restore(raw)))
    for label,net in models:
        report,wins = play(layouts,net,mode,batch,seed,label=="zeroGRU",teams,lock_rate)
        if label=="ppo":
            reference = wins
        else:
            report["ppoOnlyWins"] = int((reference & ~wins).sum())
            report["otherOnlyWins"] = int((~reference & wins).sum())
        result[label] = report
        print(label,{k:v for k,v in report.items() if k!="byMap"},flush=True)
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
