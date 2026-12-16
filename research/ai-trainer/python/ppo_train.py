"""On-policy recurrent PPO. Minibatches shuffle whole actor trajectories, never ticks."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from torch.nn.utils import clip_grad_norm_

from eval_sim import RUNS, PARENT, check_model, decode, logits, play, tensors
from graph_torch import Policy, SIZES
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
def rollout(net, env, gamma, lam):
    device = next(net.parameters()).device
    adj = torch.as_tensor(env.map.adj,dtype=torch.float32,device=device)
    h = torch.zeros((env.b*env.a,64),device=device)
    history = []
    while env.live.any():
        alive = torch.as_tensor(env.live.repeat(env.a),device=device)
        x,s,e,mask = tensors(env.observe(),device)
        out = net(x,adj,s,e,h)
        h = out.hidden
        logp = logits(out.scores,x,mask).log_softmax(1)
        # Sample without consuming the simulator's random stream.
        pick = torch.multinomial(logp.exp(),1)
        chosen = logp.gather(1,pick).flatten()
        reward = env.step(decode(pick.flatten(),x).cpu().numpy())
        history.append((x,s,e,mask,pick,chosen,out.value,alive,
                        torch.as_tensor(reward,device=device,dtype=torch.float32)))
    x,s,e,mask,pick,old,value,valid,rewards = map(torch.stack,zip(*history))
    adv,target = gae(rewards,value,valid,gamma,lam)
    return adj,env.steps.repeat(env.a),(x,s,e,mask,pick,old,adv,target)


class Learner:
    def __init__(self, net, args):
        self.net, self.args = net, args
        self.actor, self.critic = [], []
        for name,p in net.named_parameters():
            (self.critic if name.startswith(("critic.","value.")) else self.actor).append(p)
        self.opt = torch.optim.Adam([dict(params=self.actor,lr=args.actor_lr),
                                     dict(params=self.critic,lr=args.critic_lr)],eps=1e-5)

    def update(self, trajectory, rng):
        adj,lengths,data = trajectory
        stats = []
        for _ in range(self.args.epochs):
            for ids in np.array_split(rng.permutation(len(lengths)),self.args.minibatches):
                ids = ids[np.argsort(-lengths[ids])]
                # Live rows form a shrinking prefix. No padded sample or reset enters the loss.
                sizes = np.bincount(lengths[ids])[::-1].cumsum()[::-1][1:]
                index = torch.as_tensor(ids,device=adj.device)
                x,s,e,mask,pick,old,adv,target = [z.index_select(1,index) for z in data]
                h = adj.new_zeros((len(ids),64))
                policy, entropy, errors, clips = [], [], [], []
                for t,n in enumerate(sizes):
                    out = self.net(x[t,:n],adj,s[t,:n],e[t,:n],h[:n])
                    h = out.hidden
                    lp = logits(out.scores,x[t,:n],mask[t,:n]).log_softmax(1)
                    ratio = (lp.gather(1,pick[t,:n]).flatten()-old[t,:n]).exp()
                    a = adv[t,:n]
                    bound = self.args.clip
                    policy.append(torch.minimum(ratio*a,ratio.clamp(1-bound,1+bound)*a))
                    entropy.append(-(lp.exp()*lp.masked_fill(torch.isinf(lp),0.)).sum(1))
                    clips.append((ratio.detach().sub(1).abs()>bound).float())
                    # This stop-gradient is intentional: no critic update enters the actor trunk.
                    v = self.net.value(torch.tanh(self.net.critic(out.fused.detach()))).flatten()
                    errors.append((v-target[t,:n]).square())
                objective = torch.cat(policy).mean()
                ent = torch.cat(entropy).mean()
                mse = torch.cat(errors).mean()
                loss = -objective - self.args.entropy*ent + .5*mse
                self.opt.zero_grad(set_to_none=True)
                loss.backward()
                na = clip_grad_norm_(self.actor,self.args.actor_clip,error_if_nonfinite=True)
                nc = clip_grad_norm_(self.critic,self.args.critic_clip,error_if_nonfinite=True)
                self.opt.step()
                with torch.no_grad():
                    for p in self.net.parameters():
                        p.clamp_(-32,32)
                stats.append(torch.stack((objective.detach(),ent.detach(),mse.detach(),
                                          torch.cat(clips).mean(),na,nc)))
        return dict(zip(("surrogate","entropy","mse","clipFraction","actorNorm","criticNorm"),
                        torch.stack(stats).mean(0).cpu().tolist()))


def save(net,path):
    payload = deepcopy(net).cpu().double().export()
    Policy.restore(payload)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def validation_key(mode, score):
    rate, seconds = score["winRate"], score["winTime"]
    speed = -seconds if seconds is not None else -float("inf")
    if mode=="sector":
        return rate, speed
    # Charge one win-rate point for ten points of duplicate goals. Cap the
    # spacing credit so avoiding pursuit cannot keep increasing the score.
    utility = (rate - .10*score["sameGoal"] - .08*score["sameRoom"]
               + .004*min(score["separation"],3.) + .0015*speed)
    return utility, rate, speed


def train(args):
    RUNS.mkdir(exist_ok=True)
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    train_maps, validation = library("train"), library("validation")
    base = Policy.restore(args.init.read_bytes()).float()
    net = deepcopy(base).to(args.device)
    learner = Learner(net,args)
    teams = (2,) if args.mode=="hunt" else (2,3)
    path = RUNS/f"{args.mode}_best_g1.json"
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
            rollout_data = rollout(net,env,args.gamma,args.lam)
            measures = learner.update(rollout_data,rng)
            elapsed += perf_counter()-tick
            stats.append(env.result())
            updates.append(dict(round=i,map=m.name,agents=env.a,**stats[-1],**measures))
        if i%args.eval_every and i!=args.rounds:
            continue
        score,_ = play(validation,net,args.mode,args.eval_batch,50100,teams=teams)
        rate, speed = score["winRate"],score["winTime"]
        key = validation_key(args.mode,score)
        entry = dict(round=i,winRate=rate,winTime=speed,games=score["games"])
        if args.mode=="hunt":
            entry.update({k:score[k] for k in ("sameGoal","sameRoom","separation","crossfire")})
            entry["utility"] = key[0] if speed is not None else None
        curve.append(entry)
        if i and (best is None or key>best):
            best, best_round = key,i
            save(net,path)
        print("validation",entry,"training seconds",round(elapsed,2),flush=True)
    wall = perf_counter()-started
    best_net = Policy.restore(path.read_bytes())
    changes = {k:float((getattr(best_net,k).weight.detach()-getattr(base,k).weight.detach()).abs().max())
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
    p.add_argument("--device",choices=["cpu","mps"],default="cpu")
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--rounds",type=int,default=54)
    p.add_argument("--batch",type=int,default=64)
    p.add_argument("--eval-batch",type=int,default=48)
    p.add_argument("--eval-every",type=int,default=9)
    p.add_argument("--seed",type=int,default=4201)
    p.add_argument("--epochs",type=int,default=3)
    p.add_argument("--minibatches",type=int,default=2)
    p.add_argument("--actor-lr",type=float,default=.0008)
    p.add_argument("--critic-lr",type=float,default=.003)
    p.add_argument("--actor-clip",type=float,default=.5)
    p.add_argument("--critic-clip",type=float,default=1.)
    p.add_argument("--gamma",type=float,default=.98)
    p.add_argument("--lam",type=float,default=.95)
    p.add_argument("--clip",type=float,default=.2)
    p.add_argument("--entropy",type=float,default=.008)
    return p


if __name__ == "__main__":
    train(options().parse_args())
