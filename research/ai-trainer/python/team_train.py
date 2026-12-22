"""Joint command, spatial and combat policy gradients with centralized team credit."""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
import sys

import numpy as np
import torch
from torch import nn

from combat_main import read, write, sha256_file
from endgame_rollout import probabilities, digest
from endgame_train import counts, flat
from graph_torch import canonical
from team_data import collect, replay, development
from team_plan import HEADS, HORIZON, LR, PICKS, SEED, START, STEPS, TEMP, verify
from team_rollout import initial, restore


class TeamCritic(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(nn.Linear(18,48),nn.Tanh(),nn.Linear(48,24),nn.Tanh(),nn.Linear(24,1))
        nn.init.zeros_(self.layers[-1].weight)
        nn.init.zeros_(self.layers[-1].bias)

    def forward(self, x):
        return self.layers(x).squeeze(-1)


def targets(state, end, outcome):
    # Low-water health is monotone. The potential difference is bounded by
    # .4 in either direction and cannot reverse win > timeout > loss.
    team = torch.arange(len(end))
    phi = .4*(state[:,:,4]-state[:,:,12])
    result = outcome.float() + .2*(1-end.float()/480)*(outcome>0)
    return result + phi[end,team]-phi


def credit(target, value, end, ticks, games, horizon):
    """Mix Monte Carlo and a head-specific bootstrapped return at the true decision time."""
    stop = torch.minimum(ticks+horizon,end[games])
    full = target[ticks,games]
    # target(t)-target(stop) cancels all terminal/future rewards.
    partial = full - target[stop,games] + value[stop,games]
    short = torch.where(stop==end[games],full,partial)
    return .45*full + .55*short - value[ticks,games]


def policy(name, net, h, legal):
    if name=='combat':
        return probabilities(net(h),legal)
    if name=='space':
        diff = h.double() @ net.weight[0].double()
        raw = torch.stack((diff,torch.zeros_like(diff)),1)
    else:
        raw = net(h).double()
    return (raw/TEMP[name]).softmax(1)


def weights(name, role):
    if name=='command':
        if role.any():
            raise ValueError('command sampled on the attacking team')
        return torch.full_like(role,1./len(role),dtype=torch.double)
    if not role.any() or role.all():
        raise ValueError('missing role')
    return torch.where(role,.5/role.double().sum(),.5/(~role).double().sum())


@torch.no_grad()
def constrain(name, net, anchor, h, legal):
    if name=='space':
        # A common score bias cancels and is never optimized.
        net.weight.copy_(anchor.weight+(net.weight-anchor.weight).clamp(-.13,.13))
        return
    if name=='command':
        for p,q in zip(net.parameters(),anchor.parameters()):
            p.copy_(q+(p-q).clamp(-.016,.016))
        return
    base = policy(name,anchor,h,legal)
    for _ in range(26):
        p = policy(name,net,h,legal)
        if .5*(p-base).abs().sum(1).mean()<=.04 and p[:,0].mean()>=.8*base[:,0].mean():
            return
        for a,b in zip(net.parameters(),anchor.parameters()):
            a.lerp_(b,.12)
    raise ValueError('combat trust region')


def optimize(name, net, opt, anchor, h, legal, old, action, w, advantage):
    p = policy(name,net,h,legal)
    if not torch.allclose(p.detach(),old,atol=2e-5,rtol=2e-5):
        raise ValueError((name, 'sampling probability mismatch',float((p.detach()-old).abs().max())))
    picked = p[torch.arange(len(action)),action]
    if (picked<=0).any():
        raise ValueError('impossible action')
    scaled = advantage.double()/(w @ advantage.double().square()).sqrt().clamp_min(.05)
    logp = picked.log()
    base = policy(name,anchor,h,legal)
    kl = (base*(base.clamp_min(1e-25).log()-p.clamp_min(1e-25).log())).sum(1)
    loss = w @ (-scaled*logp+.015*kl)
    opt.zero_grad()
    loss.backward()
    gradient = torch.cat([q.grad.flatten() for q in net.parameters() if q.requires_grad])
    opt.step()
    constrain(name,net,anchor,h,legal)
    return gradient


def batch_data(samples):
    state = torch.from_numpy(np.concatenate([d['state'] for d in samples],axis=1))
    end = torch.from_numpy(np.concatenate([d['end'] for d in samples]))
    outcome = torch.from_numpy(np.concatenate([d['outcome'] for d in samples]))
    return state,end,targets(state,end,outcome)


def decisions(samples,name):
    items = [(i,d) for i,d in enumerate(samples) if name+'_game' in d]
    def get(key):
        return torch.from_numpy(np.concatenate([d[name+'_'+key] for _,d in items]))
    game = torch.from_numpy(np.concatenate([d[name+'_game']+i*len(d['end']) for i,d in items]))
    return game,get('tick'),get('h'),get('legal') if name=='combat' else None,get('p'),get('a')


class Joint:
    def __init__(self):
        torch.set_num_threads(1)
        torch.manual_seed(SEED)
        self.base = initial()
        cmd,space,cmb = restore(self.base)
        self.anchor = dict(command=cmd.logits,space=space.space_score,combat=cmb.logits)
        self.nets = deepcopy(self.anchor)
        self.opt = {}
        for k,head in self.nets.items():
            head.requires_grad_(True)
            if k=='space':
                head.bias.requires_grad_(False)
            self.opt[k] = torch.optim.Adam(head.parameters(),lr=LR[k])
        self.critic = TeamCritic()
        self.fit = torch.optim.Adam(self.critic.parameters(),lr=.004)

    def bundle(self,step):
        data = deepcopy(self.base)
        for name,layer in self.nets.items():
            if step<START[name]:
                continue
            if name=='space':
                data[name]['heads']['space']['score'][0][:-1] = layer.weight.detach()[0].tolist()
            else:
                data[name]['layers']['logits'] = torch.cat((layer.weight,layer.bias[:,None]),1).detach().tolist()
        return data

    def update(self,samples,step):
        state,end,y = batch_data(samples)
        # A batch cannot train the baseline used to score its own decisions.
        with torch.no_grad():
            value = self.critic(state)
        record = {}
        for name in HEADS:
            if step<START[name]:
                continue
            game,tick,h,legal,p,a = decisions(samples,name)
            if (tick>=end[game]).any():
                raise ValueError('inactive sample')
            role = state[tick,game,1].bool()
            w = weights(name,role)
            adv = credit(y,value,end,tick,game,HORIZON[name])
            net,opt,anchor = self.nets[name],self.opt[name],self.anchor[name]
            start = flat(net)
            args = anchor,h,legal,p,a,w
            no_v,other = deepcopy((net,opt))
            # Same observed transitions and bootstrap target, remove only V(t).
            alt_grad = optimize(name,no_v,other,*args,adv+value[tick,game])
            grad = optimize(name,net,opt,*args,adv)
            with torch.no_grad():
                current = policy(name,net,h,legal)
                alt = policy(name,no_v,h,legal)
                original = policy(name,anchor,h,legal)
                entry = dict(defense=int((~role).sum()),attack=int(role.sum()),grad=float(grad.norm()),
                             update=float((flat(net)-start).norm()),fromBase=float((flat(net)-flat(anchor)).norm()),
                             gradNoBaseline=float((grad-alt_grad).norm()),paramNoBaseline=float((flat(net)-flat(no_v)).norm()),
                             tvNoBaseline=float(.5*w@(current-alt).abs().sum(1)),
                             meanTV=float(.5*(current-original).abs().sum(1).mean()),
                             horizon=HORIZON[name],advStd=float(adv.std()),hash=digest(flat(net).numpy()))
                if name=='combat':
                    entry.update(hold=float(current[:,0].mean()),baseHold=float(original[:,0].mean()))
                record[name] = entry
        # Fit true team returns on live states, with no game-length padding.
        mask = torch.arange(len(state))[:,None]<end
        mask[1::4] = False
        mask[2::4] = False
        mask[3::4] = False
        x,target = state[mask],y[mask]
        old = flat(self.critic)
        for epoch in range(20):
            self.fit.zero_grad()
            loss = (self.critic(x)-target).square().mean()
            loss.backward()
            norm = nn.utils.clip_grad_norm_(self.critic.parameters(),3.,error_if_nonfinite=True)
            if not epoch:
                before,grad = float(loss.detach()),float(norm)
            self.fit.step()
        record['critic'] = dict(states=len(x),before=before,after=float((self.critic(x).detach()-target).square().mean()),
                                zero=float(target.square().mean()),grad=grad,update=float((flat(self.critic)-old).norm()),
                                hash=digest(flat(self.critic).numpy()))
        return record


def select(scores):
    return max(PICKS,key=lambda n:(scores[n]['wins'],-scores[n]['timeouts'],-n))


def hashes():
    names = ['team_plan','team_rollout','team_data','team_train','combat_main','combat_block','combat_intent',
             'intent_experiment','endgame_rollout','endgame_plan','endgame_train']
    return {k:sha256_file(Path(__file__).with_name(k+'.py')) for k in names}


def train(out,pool):
    cfg = verify(out)
    if (out/'training.json').exists() or (out/'locked.json').exists():
        raise FileExistsError('use a new directory')
    pinned = hashes()
    joint = Joint()
    records = []
    scores = {0:counts(read(out/'dev-00.json'))}
    for step in range(1,STEPS+1):
        samples = replay(out,1) if step==1 else collect(out,pool,cfg,step,joint.bundle(step-1))
        records.append(joint.update(samples,step))
        write(out/'training.json',records)
        print('Updated',step,{k:round(r['update'],5) for k,r in records[-1].items()},flush=True)
        if step in PICKS:
            bundle = joint.bundle(step)
            write(out/f'model-{step}.json',bundle)
            scores[step] = counts(development(out,pool,cfg,step,bundle))
            print('Development',scores,flush=True)
    selected = select(scores)
    verify(out)
    if pinned!=hashes():
        raise ValueError('training sources changed')
    write(out/'selection.json',dict(scores=scores,selected=selected))
    bundle = read(out/f'model-{selected}.json')
    restore(bundle)
    for k in HEADS:
        (out/(k+'.json')).write_bytes(canonical(bundle[k]))
    paths = ['plan.json','registered.json','equivalence.json','training.json','selection.json',
             *(k+'.json' for k in HEADS), *(f'model-{k}.json' for k in PICKS),
             *(f'dev-{k:02d}.json' for k in (0,*PICKS)),*(f'step-{k:02d}.json' for k in range(1,STEPS+1))]
    write(out/'locked.json',dict(code=pinned,hashes={k:sha256_file(out/k) for k in paths}))
    print('Locked',selected,flush=True)


if __name__=='__main__':
    with ProcessPoolExecutor(6) as pool:
        train(Path(sys.argv[1]),pool)
