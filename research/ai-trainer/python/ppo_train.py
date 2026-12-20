"""On-policy recurrent PPO. Minibatches shuffle whole actor trajectories, never ticks."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from torch.nn.utils import clip_grad_norm_

from eval_sim import RUNS, PARENT, check_model, decode, logits, next_memory, play, tensors
from graph_torch import CommandHead, Policy, SIZES
from sim_env import Batch, library, summarize


def gae(rewards, values, alive, gamma, lam):
    advantage = torch.zeros_like(values)
    next_value = carry = 0.
    for t in reversed(range(len(values))):
        delta = rewards[t] + gamma*next_value - values[t]
        carry = (delta + gamma*lam*carry) * alive[t]
        advantage[t] = carry
        next_value = values[t]*alive[t]
    returns = advantage+values
    valid = advantage[alive]
    return (advantage-valid.mean())/(valid.std(unbiased=False)+1e-6), returns


@torch.no_grad()
def rollout(net, base, env, gamma, lam, anchor, cmd_head=None):
    device = next(net.parameters()).device
    adj = torch.as_tensor(env.map.adj,dtype=torch.float32,device=device)
    h = torch.zeros((env.b*env.a,64),device=device)
    h_ref = torch.zeros((env.b*env.a,64),device=device)
    history = []
    while env.live.any():
        alive = torch.as_tensor(env.live.repeat(env.a),device=device)
        x,s,e,mask = tensors(env.observe(),device)
        out = net(x,adj,s,e,h)
        h = next_memory(h, out.hidden, s, mask)
        if anchor > 0:
            ref_out = base(x,adj,s,e,h_ref)
            h_ref = next_memory(h_ref, ref_out.hidden, s, mask)
            rf, rg = ref_out.fused, ref_out.g
        else:
            rf, rg = out.fused, out.g
        logp = logits(out.scores,x,mask).log_softmax(1)
        # Sample without consuming the simulator's random stream.
        pick = torch.multinomial(logp.exp(),1)
        chosen = logp.gather(1,pick).flatten()
        act_idx = decode(pick.flatten(),x)
        act_np = act_idx.cpu().numpy()
        if cmd_head is not None:
            cfeat = torch.as_tensor(env.cmd_features(act_np),device=device,dtype=torch.float32)
            row_idx = torch.arange(len(act_idx),device=device)
            clp = cmd_head(out.fused, out.g[row_idx, act_idx], cfeat).log_softmax(1)
            cpick = torch.multinomial(clp.exp(), 1)
            cchosen = clp.gather(1, cpick).flatten()
            cmd_np = cpick.flatten().cpu().numpy()
        else:
            cfeat = torch.zeros((len(act_idx), 12), device=device, dtype=torch.float32)
            cpick = torch.zeros((len(act_idx), 1), device=device, dtype=torch.long)
            cchosen = torch.zeros(len(act_idx), device=device, dtype=torch.float32)
            cmd_np = None
        reward = env.step(act_np, cmd_np)
        history.append((x,s,e,mask,pick,chosen,out.value,alive,
                        torch.as_tensor(reward,device=device,dtype=torch.float32),rf,rg,
                        act_idx,cfeat,cpick,cchosen))
    x,s,e,mask,pick,old,value,valid,rewards,rf,rg,act_idx,cfeat,cpick,cold = map(torch.stack,zip(*history))
    adv,target = gae(rewards,value,valid,gamma,lam)
    return adj,env.steps.repeat(env.a),(x,s,e,mask,pick,old,adv,target,rf,rg,act_idx,cfeat,cpick,cold)


class Learner:
    def __init__(self, net, args, cmd_head=None):
        self.net, self.args, self.cmd_head = net, args, cmd_head
        self.actor, self.critic = [], []
        for name,p in net.named_parameters():
            (self.critic if name.startswith(("critic.","value.")) else self.actor).append(p)
        groups = [dict(params=self.actor,lr=args.actor_lr),
                  dict(params=self.critic,lr=args.critic_lr)]
        if cmd_head is not None:
            groups.append(dict(params=list(cmd_head.parameters()), lr=args.actor_lr * 3.0))
        self.opt = torch.optim.Adam(groups, eps=1e-5)

    def update(self, trajectory, rng):
        adj,lengths,data = trajectory
        stats = []
        for _ in range(self.args.epochs):
            for ids in np.array_split(rng.permutation(len(lengths)),self.args.minibatches):
                ids = ids[np.argsort(-lengths[ids])]
                # Live rows form a shrinking prefix. No padded sample or reset enters the loss.
                sizes = np.bincount(lengths[ids])[::-1].cumsum()[::-1][1:]
                index = torch.as_tensor(ids,device=adj.device)
                x,s,e,mask,pick,old,adv,target,rf,rg,act_idx,cfeat,cpick,cold = [z.index_select(1,index) for z in data]
                h = adj.new_zeros((len(ids),64))
                policy, entropy, errors, clips, anchors = [], [], [], [], []
                for t,n in enumerate(sizes):
                    xt,st,et = x[t,:n],s[t,:n],e[t,:n]
                    out = self.net(xt,adj,st,et,h[:n])
                    h = next_memory(h[:n], out.hidden, st, mask[t,:n])
                    if self.args.anchor > 0:
                        # Keep G1's fused/node latent space aligned with frozen G2 execution heads.
                        anchors.append((out.fused - rf[t,:n]).square().mean() +
                                       (out.g - rg[t,:n]).square().mean())
                    lp = logits(out.scores,xt,mask[t,:n]).log_softmax(1)
                    log_prob = lp.gather(1,pick[t,:n]).flatten()
                    old_lp = old[t,:n]
                    ent_t = -(lp.exp()*lp.masked_fill(torch.isinf(lp),0.)).sum(1)
                    if self.cmd_head is not None:
                        ridx = torch.arange(n, device=adj.device)
                        # Detach trunk features so command head never perturbs frozen G2 alignment.
                        clp = self.cmd_head(out.fused.detach(), out.g.detach()[ridx, act_idx[t,:n]], cfeat[t,:n]).log_softmax(1)
                        dispatch = cfeat[t,:n,0] > .5
                        log_prob = log_prob + dispatch * clp.gather(1, cpick[t,:n]).flatten()
                        old_lp = old_lp + dispatch * cold[t,:n]
                        ent_t = ent_t - dispatch * (clp.exp() * clp).sum(1)
                    ratio = (log_prob - old_lp).exp()
                    a = adv[t,:n]
                    bound = self.args.clip
                    policy.append(torch.minimum(ratio*a,ratio.clamp(1-bound,1+bound)*a))
                    entropy.append(ent_t)
                    clips.append((ratio.detach().sub(1).abs()>bound).float())
                    # This stop-gradient is intentional: no critic update enters the actor trunk.
                    v = self.net.value(torch.tanh(self.net.critic(out.fused.detach()))).flatten()
                    errors.append((v-target[t,:n]).square())
                objective = torch.cat(policy).mean()
                ent = torch.cat(entropy).mean()
                mse = torch.cat(errors).mean()
                anc = torch.stack(anchors).mean() if anchors else objective.new_tensor(0.)
                loss = -objective - self.args.entropy*ent + .5*mse + self.args.anchor*anc
                self.opt.zero_grad(set_to_none=True)
                loss.backward()
                na = clip_grad_norm_(self.actor,self.args.actor_clip,error_if_nonfinite=True)
                nc = clip_grad_norm_(self.critic,self.args.critic_clip,error_if_nonfinite=True)
                if self.cmd_head is not None:
                    clip_grad_norm_(self.cmd_head.parameters(), self.args.actor_clip, error_if_nonfinite=True)
                self.opt.step()
                with torch.no_grad():
                    for p in self.net.parameters():
                        p.clamp_(-32,32)
                    if self.cmd_head is not None:
                        for p in self.cmd_head.parameters():
                            p.clamp_(-32, 32)
                stats.append(torch.stack((objective.detach(),ent.detach(),mse.detach(),
                                          anc.detach(),torch.cat(clips).mean(),na,nc)))
        return dict(zip(("surrogate","entropy","mse","anchor","clipFraction","actorNorm","criticNorm"),
                        torch.stack(stats).mean(0).cpu().tolist()))


def save(net,path,cls=Policy):
    payload = deepcopy(net).cpu().double().export()
    cls.restore(payload)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def validation_key(mode, score):
    rate, seconds = score["winRate"], score["winTime"]
    speed = -seconds if seconds is not None else -float("inf")
    sw_per_game = score["switches"] * score["steps"] / max(1, score["games"])
    if mode=="sector":
        utility = (rate + .25*score["crossfire"] + .15*score.get("overwatchCross", 0.)
                   - .08*score["sameRoom"] - .12*score.get("hazardExposure", 0.)
                   - .010*sw_per_game + .0015*speed)
        return utility, rate, speed
    # Favor real win rate, fast catches, low clumping, hazard avoidance, and low mid-task switch churn.
    utility = (rate - .10*score["sameGoal"] - .12*score["sameRoom"] - .10*score.get("hazardExposure", 0.)
               - .012*sw_per_game + .005*min(score["separation"],3.) + .002*speed)
    return utility, rate, speed


def train(args):
    RUNS.mkdir(exist_ok=True)
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    train_maps, validation = library("train"), library("validation")
    base = Policy.load_or_expand(args.init.read_bytes()).float().to(args.device)
    for p in base.parameters():
        p.requires_grad_(False)
    net = deepcopy(base).to(args.device)
    for p in net.parameters():
        p.requires_grad_(True)
    if args.mode == "sector":
        cmd_head = (CommandHead.load_or_expand(args.init_cmd.read_bytes())
                    if args.init_cmd and args.init_cmd.is_file() else CommandHead()).float().to(args.device)
    else:
        cmd_head = None
    learner = Learner(net,args,cmd_head)
    teams = (2,) if args.mode=="hunt" else (1,2)
    path = RUNS/f"{args.mode}_best_g1.json"
    cmd_path = RUNS/f"{args.mode}_best_cmd.json"
    stats, curve, updates = [], [], []
    best = None
    elapsed = 0.
    started = perf_counter()
    for i in range(args.rounds+1):
        if i:
            if (i-1)%len(train_maps)==0:
                order = rng.permutation(len(train_maps))
            m = train_maps[order[(i-1)%len(train_maps)]]
            tick = perf_counter()
            env = Batch(m,args.batch,args.seed+i,args.mode,teams[(i-1)%len(teams)])
            rollout_data = rollout(net,base,env,args.gamma,args.lam,args.anchor,cmd_head)
            measures = learner.update(rollout_data,rng)
            elapsed += perf_counter()-tick
            stats.append(env.result())
            updates.append(dict(round=i,map=m.name,agents=env.a,**stats[-1],**measures))
        if i%args.eval_every and i!=args.rounds:
            continue
        score,_ = play(validation,net,args.mode,args.eval_batch,50100,teams=teams,cmd_head=cmd_head)
        rate, speed = score["winRate"],score["winTime"]
        key = validation_key(args.mode,score)
        entry = dict(round=i,winRate=rate,winTime=speed,games=score["games"])
        entry.update({k:score[k] for k in ("sameGoal","sameRoom","separation","crossfire","hazardExposure")})
        entry["switchesPerGame"] = score["switches"]*score["steps"]/max(1,score["games"])
        if args.mode=="sector":
            tot_cmd = max(1e-9, score["cmdHold"]+score["cmdPush"]+score["cmdConverge"]+score["cmdOverwatch"])
            entry["cmdDist"] = [round(score[k]/tot_cmd, 3) for k in ("cmdHold","cmdPush","cmdConverge","cmdOverwatch")]
            entry["owCross"] = round(score.get("overwatchCross", 0.), 4)
        entry["utility"] = key[0] if speed is not None else None
        curve.append(entry)
        if i and (best is None or key>best):
            best, best_round = key,i
            save(net,path)
            if cmd_head is not None:
                save(cmd_head, cmd_path, CommandHead)
        print("validation",entry,"training seconds",round(elapsed,2),flush=True)
    wall = perf_counter()-started
    best_net = Policy.restore(path.read_bytes())
    base_cpu = Policy.load_or_expand(args.init.read_bytes())
    changes = {k:float((getattr(best_net,k).weight.detach()-getattr(base_cpu,k).weight.detach()).abs().max())
               for k in SIZES}
    if not all(changes.values()):
        raise RuntimeError("unchanged layer")
    result = dict(settings={k:str(v) if isinstance(v,Path) else v for k,v in vars(args).items()},
                  bestRound=best_round,validation=curve,training=summarize(stats,elapsed),
                  includingValidation=summarize(stats,wall),maxWeightChange=changes,
                  checks=check_model(path,args.mode),updates=updates)
    result["totalSeconds"] = perf_counter()-started
    (RUNS/f"{args.mode}_train.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(result["training"],"best",best_round,result["checks"],flush=True)


def options():
    p = argparse.ArgumentParser()
    p.add_argument("--mode",choices=["hunt","sector"],default="hunt")
    p.add_argument("--init",type=Path,default=PARENT)
    p.add_argument("--init-cmd",type=Path,default=None)
    p.add_argument("--device",choices=["cpu","mps"],default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--rounds",type=int,default=45)
    p.add_argument("--batch",type=int,default=48)
    p.add_argument("--eval-batch",type=int,default=32)
    p.add_argument("--eval-every",type=int,default=9)
    p.add_argument("--seed",type=int,default=4201)
    p.add_argument("--epochs",type=int,default=3)
    p.add_argument("--minibatches",type=int,default=2)
    p.add_argument("--actor-lr",type=float,default=.0005)
    p.add_argument("--critic-lr",type=float,default=.0025)
    p.add_argument("--actor-clip",type=float,default=.5)
    p.add_argument("--critic-clip",type=float,default=1.)
    p.add_argument("--gamma",type=float,default=.996)
    p.add_argument("--lam",type=float,default=.97)
    p.add_argument("--clip",type=float,default=.2)
    p.add_argument("--entropy",type=float,default=.005)
    p.add_argument("--anchor",type=float,default=1.5)
    return p


if __name__ == "__main__":
    train(options().parse_args())
