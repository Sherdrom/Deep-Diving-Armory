"""Observe the existing arena at dispatch/commit boundaries, without changing its transition rules."""
from collections import Counter

import numpy as np
import torch

from combat_intent import Intent
from combat_main import checked_files, read
from endgame_rollout import World, actor, combat, games, opening
from graph_torch import CommandHead, ModuleHeads, canonical
from guard_runtime import orders
from intent_experiment import frozen
import selfplay_train as st
from team_plan import BASE, BATCH, HEADS, SOURCE, START, TEMP, TRAIN


def initial():
    files = checked_files(SOURCE)
    return dict(command=read(files['t0_cmd']), space=read(files['t0_g2']), combat=read(BASE))


def restore(bundle):
    return (CommandHead.restore(canonical(bundle['command'])).float().requires_grad_(False),
            ModuleHeads.restore(canonical(bundle['space'])).float().requires_grad_(False),
            actor(bundle['combat']))


def rosters(original, updated, side):
    cmd, g2, cmb = original
    new_cmd, new_g2, new_cmb = updated
    if side not in (0, 1):
        raise ValueError('invalid learner side')
    return (cmd if side else new_cmd,
            (g2, new_g2) if side else (new_g2, g2),
            (cmb, new_cmb) if side else (new_cmb, cmb))


def distribution(scores, temp):
    z = scores.astype(float)/temp
    p = np.exp(z-z.max(axis=1, keepdims=True))
    return p / p.sum(axis=1, keepdims=True)


def draw(p, rng):
    return (rng.random((len(p),1)) >= p.cumsum(1)).sum(1).clip(max=p.shape[1]-1)


def dispatch_options(e, leader):
    """Resolve all four directives BEFORE drawing, including legitimate no-orders."""
    now = e.t*e.dt
    # Mirror step's release pass. A newly released ordinary has a .75 s cooldown.
    expired = (e.until[0] > 0) & (((e.at[0] == e.goal[0]) & (e.watch[0] < 0)) | (now >= e.until[0]))
    idle = (e.linked[0,:,0] & ~e.in_contact[0] & ~expired & (now >= e.until[0])
            & (now >= e.order_ready[0]))
    idle[:, 0] = False
    direct = (e.visual[0,:,0] >= 0) & (now >= e.next_command)
    due = e.live & e.awake[0,:,0] & (direct | e.patrol_due(0)[:,0])
    forced = e.last_seen_t[0,:,0] == now
    options = {}
    for b in np.flatnonzero(due & ~forced & idle.any(1)):
        target = int(e.clue[0,b])
        if target < 0:
            target = int(leader[b])
            if target == e.at[0,b,0] and e.final_t[0,b,0] <= 0:
                target = -1
        choices = []
        for d in range(4):
            assigned = orders(e.map, d, target, e.core[b], e.at[0,b], np.flatnonzero(idle[b]),
                              e.roles[0] == 1, e.retry[0,b] > now,
                              lambda t,c: e._pick_overwatch(b,t,c),
                              lambda t,c: e._pick_dry_choke(b,t,c,e.core[b]))
            # Directive 1 also designates the runner even if the destination matches.
            choices.append((tuple(sorted(assigned)), assigned[-1][0] if d==1 and assigned else -1))
        if len(set(choices)) > 1:
            options[b] = choices
    return options, int((due & forced).sum())


def valid_space(e, side, task, mask):
    # Called *after* orders, before _commit. A point in a rejected/wait room
    # is not a spatial choice, nor is a point taken over by a fresh directive.
    team = (side, slice(None), slice(0,5))
    rows = np.arange(5*e.b)
    due = e.patrol_due(side).ravel()
    ready = e.retry[team].reshape(-1,e.n)[rows,task] <= e.t*e.dt
    valid = (task >= 0) & ready & ((task != e.at[team].ravel()) | (e.final_t[team].ravel()>0))
    # Exclude settling in the current room and continuing an existing
    # reservation. The game only chooses a new point for a new task.
    return due & valid & (task!=e.at[team].ravel()) & (task!=e.goal[team].ravel()) & (mask.sum(1)>1)


class TeamArena(st.PolicyArena):
    """Read the actual post-dispatch mask. Only the learner's legal slot proposal may change."""
    def prepare(self, side, step, policy):
        self.learner, self.training_step = side, step
        self.trace = {name:[] for name in HEADS}
        self.used = Counter()
        self.pending = None
        self.cmd_expect = {}
        self.proposal = policy
        self.follow = np.full(self.b*5, -1)
        self.point = np.full(self.b*5, -1)
        self.altered = np.zeros(self.b*5,bool)

    def learning(self, key):
        return self.training_step >= START[key]

    def command(self, cmd, fused, node, local, task, anchor):
        h = torch.tanh(cmd.hidden(torch.cat((fused,node,local),1)))
        raw = cmd.logits(h)
        selected = raw.argmax(1).numpy()
        if self.learner:
            return selected
        options, forced = dispatch_options(self, task)
        self.used['forcedCommands'] += forced
        self.before_until = self.until[0].copy()
        self.cmd_expect = {}
        if options:
            ids = np.array(list(options))
            best = anchor.logits(h).argmax(1).numpy()
            if self.learning('command'):
                p = distribution(raw.numpy()[ids], TEMP['command'])
                selected[ids] = draw(p, self.proposal)
                self.trace['command'].append((ids, np.zeros_like(ids), np.full(len(ids),self.t),
                                              h.numpy()[ids], selected[ids], p))
            for b in ids:
                choice = options[b][selected[b]]
                self.cmd_expect[b] = choice
                self.used['commands'] += 1
                self.used['changedCommands'] += int(choice != options[b][best[b]])
                self.used['waits'] += int(not choice[0])
                self.used['assigned'] += len(choice[0])
                self.used[f'cmd{selected[b]}'] += 1
        return selected

    def observe_dispatch(self):
        # Changes to until also cover completions (which reset it to zero).
        changed = (self.until[0] > self.t*self.dt) & (self.until[0] != self.before_until)
        for b,(expected,runner) in self.cmd_expect.items():
            got = tuple((u,self.goal[0,b,u],self.watch[0,b,u]) for u in np.flatnonzero(changed[b]))
            if got != expected or (runner>=0 and self.cmd_probe_u[b] != runner):
                raise ValueError(('command not executed',self.t,b,expected,got))
        self.used['dispatchedPeers'] += int(changed.sum())

    def _store_g2(self, side, acts, k):
        if side != self.learner:
            return super()._store_g2(side,acts,k)
        if not side:
            self.observe_dispatch()
        task, mask, h, scores, anchor = self.pending
        rows = np.flatnonzero(valid_space(self, side, task, mask))
        self.slot_rows = rows
        due = self.patrol_due(side).ravel()
        # A renewal of the same waypoint preserves its pending arrival.
        self.follow[due & ((self.point!=acts['slot']) | (self.follow!=task))] = -1
        self.used['overriddenPatrol'] += int((self.before_due & ~due).sum())
        if len(rows):
            eligible = mask[rows]
            best = acts['slot'][rows]
            rank = np.where(eligible,scores[rows],-np.inf)
            if not np.array_equal(rank.argmax(1), best):
                raise ValueError('G2 argmax mismatch')
            ref = np.where(eligible,anchor(h[rows]).squeeze(-1).numpy(),-np.inf).argmax(1)
            if self.learning('space'):
                # The same top pair is held fixed for this on-policy gradient.
                # At deployment the complete legal set is ranked by the new scores.
                rank[np.arange(len(rows)),best] = -np.inf
                other = rank.argmax(1)
                pair = np.stack((best,other),1)
                p = distribution(scores[rows[:,None],pair],TEMP['space'])
                sample = draw(p,self.proposal)
                chosen = pair[np.arange(len(rows)),sample]
                acts['slot'][rows] = chosen
                delta = h[rows,best] - h[rows,other]
                self.trace['space'].append((rows//5, rows%5, np.full(len(rows),self.t),
                                            delta.numpy(), sample, p))
            chosen = acts['slot'][rows]
            if not mask[rows,chosen].all():
                raise ValueError('invalid slot')
            self.used['space'] += len(rows)
            self.used['changedSpace'] += int((chosen!=ref).sum())
            self.follow[rows] = task[rows]
            self.point[rows] = chosen
            self.altered[rows] = chosen != ref
        super()._store_g2(side,acts,k)
        if not np.array_equal(self.g2_slot[side].ravel()[rows],self.point[rows]):
            raise ValueError('slot not stored')

    def _commit(self,side,actions,now,issued,deadline,last_gap):
        super()._commit(side,actions,now,issued,deadline,last_gap)
        if side == self.learner:
            rows = self.slot_rows
            if not np.array_equal(self.goal[side].ravel()[rows],self.follow[rows]):
                raise ValueError('space proposal displaced at commit')
            self.used['committed'] += len(rows)
            self.follow[self.goal[side].ravel()!=self.follow] = -1

    def _set_combat(self, side, actions):
        super()._set_combat(side, actions)
        if side == self.learner:
            submitted = actions >= 0
            if not np.array_equal(self.combat_act[side].ravel()[submitted], actions[submitted]):
                raise ValueError('proposal not accepted by arena')

    def arrived(self, before):
        s = self.learner
        at = self.at[s].ravel()
        arrived = (at != before) & (at == self.follow) & (self.at_slot[s].ravel()==self.point)
        self.used['reachedPoints'] += int(arrived.sum())
        self.used['changedReached'] += int((arrived & self.altered).sum())
        self.follow[arrived] = -1


def central(w, side):
    """Training-only team state, before either side acts. No outcome or chosen action."""
    e = w.env
    cols = [np.full(e.b,e.t/e.horizon),np.full(e.b,side)]
    for s in (side,1-side):
        alive = e.alive[s]
        hp = np.clip(e.hp[s]/np.maximum(e.max_hp[s],1e-6),0.,1.)
        cols.extend((alive.mean(1),(alive*hp).mean(1),w.low[s].mean(1),
                     ((e.visual[s]>=0)&alive).mean(1),(e.in_contact[s]&alive).mean(1),
                     (alive*e.ammo[s]).mean(1),(alive&(e.until[s]>e.t*e.dt)).mean(1),
                     (alive&e.linked[s,:,0]).mean(1)))
    return np.stack(cols,axis=1).astype(np.float32)


def capture(module, args, output):
    module.trace_hidden = args[0]
    module.trace_scores = output.squeeze(-1).numpy()


def pack(e, states):
    records = {}
    for name in HEADS:
        if e.trace[name]:
            columns = ('game','slot','tick','h','local','legal','a','p','ctx') if name=='combat' else (
                'game','slot','tick','h','a','p')
            for k,parts in zip(columns,zip(*e.trace[name]),strict=True):
                if k not in ('local','ctx'):
                    records[name+'_'+k] = np.concatenate(parts)
    # Time-major state path, ending at the true terminal tick of each lane.
    path = np.stack(states)
    records['state'] = np.pad(path,((0,e.horizon+1-len(path)),(0,0),(0,0)),mode='edge')
    records['end'] = np.rint(e.elapsed/e.dt).astype(int)
    records['outcome'] = e.winner*(1-2*e.learner)
    return records


@torch.no_grad()
def play(job):
    layout,seed,side,bundle,step,mode,batch = job
    (defender,cmd0,attacker,g2ref,cmb0,tactics),maps = frozen(SOURCE)
    cmd,g2,heads = rosters((cmd0,g2ref,cmb0),restore(bundle),side)
    model = g2[side].space_score
    hook = model.register_forward_hook(capture)
    size = TRAIN if step else BATCH
    m = maps[layout]
    e = TeamArena(m,size,seed,atk_archetype='neural',tactics0=tactics,tactics1=tactics,
                  n0=5,n1=5,sparring=True,seconds=120,tier=7)
    e.prepare(side,step,np.random.default_rng([seed,193]))
    w = World(e,[torch.zeros((size*5,64)) for _ in (0,1)],Intent(5*size,bundle['combat']['movementIntent']),
              np.random.default_rng([seed,741]),st.CombatCredit._health(e),np.full(size,-1))
    w.observe()
    start = opening(e)
    adj = torch.as_tensor(m.adj,dtype=torch.float32)
    idx = torch.arange(5*size)
    lead = idx[::5]
    path = []
    while e.live.any():
        if step:
            path.append(central(w,side))
        patrols,actions,g2s = [],[],[]
        for s,policy in enumerate((defender,attacker)):
            obs = e.observe_attacker() if s else e.observe_defender()
            x,loc,extra,mask = st.tensors(obs,'cpu')
            out = policy(x,adj,loc,extra,w.memory[s])
            w.memory[s] = st.next_memory(w.memory[s],out.hidden,loc,mask)
            patrol = st.patrol_decide(e,s,out.scores,x,loc,mask)
            task = patrol.numpy()
            patrols.append(task)
            node = out.g[idx,patrol]
            if not s:
                local = torch.as_tensor(e.defender_cmd_features(task[::5]),dtype=torch.float32)
                c = e.command(cmd,out.fused[lead],node[lead],local,task[::5],cmd0)
            move,_,features = st.g2_decide(g2[s],out.fused,node,obs,task,env=e,side=s)
            g2s.append(move)
            if s==side:
                e.pending = task,features[1].numpy(),model.trace_hidden,model.trace_scores,g2ref.space_score
                e.before_due = e.patrol_due(side).ravel().copy()
                take = np.ones(size,bool) if e.learning('combat') else None
                act = combat(w,s,heads[s],take,e.trace['combat'],None)
                e.used['executedCombat'] += int((act>=0).sum())
                for a,n in enumerate(np.bincount(act[act>=0], minlength=6)):
                    e.used[f'combat{a}'] += int(n)
            else:
                f,legal,_ = e.policy_features(s,heads[s])
                act = st.combat_decide(heads[s],w.memory[s],f,legal,env=e,side=s)[0]
            actions.append(act)
        prev = e.at[side].ravel().copy()
        e.step(patrols[0],c,patrols[1],*g2s,*actions)
        e.arrived(prev)
        w.observe()
    if step:
        path.append(central(w,side))
    if e.used['committed'] != e.used['space'] or e.used['executedCombat'] != w.intent.stats['decisions']:
        raise ValueError('invalid trace')
    row = dict(layout=layout,seed=seed,side=side,opening=start,batch=batch,mode=mode,
               games=games(w,side,np.ones(size,bool)),stats=dict(w.intent.stats),used=dict(e.used))
    hook.remove()
    return row,pack(e,path) if step else None
