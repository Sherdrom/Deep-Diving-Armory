"""Attack-only Hunter experiments. The observer never supplies policy inputs."""
from collections import Counter
from hashlib import sha256

import numpy as np
import torch

import selfplay_train as st
from combat_intent import Intent
from combat_main import checked_files, read
from domain_arena import apply_domain
from endgame_audit import require
from endgame_plan import BASE, EVAL, SOURCE
from endgame_report import measure
from endgame_rollout import opening
from graph_torch import Policy, canonical
from intent_experiment import frozen

# Exclude scene.covered and all paths from nodes.combatHeat, including mean pools
# and the neighbour reduction. Encode the same restriction in the native artifact.
BLOCK = dict(encoder1=[14,33,51,69], neighbor1=[17,51], actor=[113])
A, B = np.triu_indices(5,1)


def masked(raw):
    from copy import deepcopy
    obj = deepcopy(raw)
    require(obj['scene'][14]=='covered' and obj['nodes'][17]=='combatHeat','unknown ABI')
    for key,cols in BLOCK.items():
        for row in obj['layers'][key]:
            for col in cols:
                row[col] = 0.
    return obj


def initial():
    return masked(read(checked_files(SOURCE)['t1_g1']))


def model(base, theta):
    require(len(theta)==32 and np.isfinite(theta).all() and max(map(abs,theta))<=32,'score width')
    return dict(base,layers=dict(base['layers'],score=[list(theta)+[base['layers']['score'][0][-1]]]))


def network(obj):
    return Policy.restore(canonical(obj)).float().eval().requires_grad_(False)


def legal_choices(mask, keep):
    eligible = mask | keep
    return eligible, eligible.sum(1)>=2


def branch_pairs(at, origin, last, alive, tick):
    # Two actual G1 doorway crossings in the last four seconds, no following
    # on the same edge and no reward for distance, room count or reservations.
    recent = alive & (tick-last<=16)
    return (recent[:,A] & recent[:,B] & (at[:,A]!=at[:,B]) &
            (at[:,A]!=origin[:,B]) & (at[:,B]!=origin[:,A]))


class HuntArena(st.PolicyArena):
    def track(self):
        self.counts = Counter()
        self.audit = sha256()
        self.dest = np.full((self.b,5),-1)
        self.first_step = np.zeros_like(self.dest,bool)
        self.diverged = np.zeros_like(self.dest,bool)
        self.last_cross = np.full_like(self.dest,-1000)
        self.origin = self.last_cross.copy()
        self.split_tick = np.full((self.b,len(A)),-1000)
        self.events = {k:np.full(self.b,-1) for k in
                       ('sight','attackSight','search','reacquire','routeReacquire','split','jointSight',
                        'jointFire','remnant','engagedRem','blindRem','freeRem','blindFreeRem',
                        'favored','freeFavored','movedRem','firstMove','firstChoice','clueMove')}
        self.blind_since = np.zeros(self.b,int)
        self.prior_sight = np.zeros(self.b,bool)
        self.live_ticks = np.zeros(self.b,int)
        self.blind_ticks = np.zeros(self.b,int)
        self.free_ticks = np.zeros(self.b,int)
        self.low_attack = np.full(self.b,5)
        self.free_rows = np.zeros(self.b,int)
        self.committed_rows = np.zeros(self.b,int)
        self.moves = np.zeros(self.b,int)
        self.last_sight = np.zeros(self.b,bool)

    def mark(self, name, condition):
        v = self.events[name]
        v[(v<0)&condition] = self.t

    def inspect(self, task, reference, mask, keep):
        valid, free = legal_choices(mask,keep)
        idx = np.arange(len(task))
        has = valid.any(1)
        require(np.all(valid[idx,task] | ~has) and np.all(valid[idx,reference] | ~has) and
                np.all((task==reference) | free), 'masked or forced choice changed')
        self.pending = (task.copy(), (task!=reference).reshape(self.b,5), has.reshape(self.b,5),
                        free.reshape(self.b,5), keep.any(1).reshape(self.b,5), self.patrol_due(1).copy())
        self.audit.update(np.stack([idx[free], task[free],reference[free]]).tobytes())

    def _commit(self,side,actions,now,issued,deadline,last_gap):
        if side==0:
            return super()._commit(side,actions,now,issued,deadline,last_gap)
        task,delta,has,free,keep,due = self.pending
        require(np.array_equal(actions.ravel(),task) and np.array_equal(self.patrol_due(1),due)
                and not (has&~due).any() and not (due&self.in_contact[1]).any(), 'wrong dispatch')
        before = self.goal[1].copy()
        super()._commit(side,actions,now,issued,deadline,last_gap)
        actual = self.goal[1]
        require(not (has & (actual!=actions)).any(), 'unaccepted patrol')
        starts = has & (~keep | (actual!=before))
        self.counts.update(due=int(due.sum()),wait=int((due&~has).sum()),forced=int((has&~free).sum()),
                           free=int(free.sum()),keep=int((has&~starts).sum()),commits=int(starts.sum()),
                           changed=int(delta.sum()),changedCommit=int((delta&starts).sum()),
                           clueChoices=int((free & (self.personal_clue[1]>=0)).sum()))
        self.free_rows += free.sum(1)
        self.committed_rows += starts.sum(1)
        self.dest[actual!=self.dest] = -1
        self.dest[starts] = actual[starts]
        self.first_step[starts] = True
        self.diverged[starts] = delta[starts]
        self.mark('firstChoice',free.any(1))
        self.observe_before(free.any(1))
        self.route = ((self.dest>=0) & (self.dest==actual) & ~self.in_contact[1] &
                      (self.escape_until[1]<=now) & self.awake[1] & self.live[:,None])
        self.clued = self.personal_clue[1]>=0
        self.old_at = self.at[1].copy()
        self.old_visual = self.visual[1].copy()
        self.aimed = self.aim_target[1].copy()
        self.audit.update(actual.tobytes())

    def observe_before(self, free):
        live = self.live.copy()
        self.active = live
        see = (self.visual[1]>=0)
        contact = see.any(1)
        self.last_sight[live] = contact[live]
        self.mark('sight',live & (self.visual>=0).any((0,2)))
        self.mark('attackSight',live & contact)
        self.blind_since[self.prior_sight & ~contact & live] = self.t
        again = live & contact & ~self.prior_sight & (self.events['attackSight']<self.t)
        again &= self.t-self.blind_since>=12
        recent = self.t-self.last_cross<=32
        self.mark('reacquire',again)
        self.mark('routeReacquire',again & (see & recent & (self.last_cross>self.blind_since[:,None])).any(1))
        early = (self.events['attackSight']==self.t) & (self.t<=160) & (self.low_attack>=4)
        self.mark('search',early & (see&recent).any(1))
        self.prior_sight = contact
        d,a = self.alive.sum(2)
        self.rem = live & (np.minimum(d,a)<=2) & (np.minimum(d,a)>0)
        fav = self.rem & (a>d)
        for key, mask in (('remnant',self.rem), ('engagedRem',self.rem & contact),
                          ('blindRem',self.rem & ~contact), ('freeRem',self.rem & free),
                          ('blindFreeRem',self.rem & ~contact & free), ('favored',fav),
                          ('freeFavored',fav & free)):
            self.mark(key,mask)
        self.live_ticks += self.rem
        self.blind_ticks += self.rem & ~contact
        self.free_ticks += self.rem & free
        shared = (see[:,A] & (self.visual[1][:,A]==self.visual[1][:,B]) &
                  (self.t-self.split_tick<=32) & live[:,None])
        self.paired = shared
        self.mark('jointSight',shared.any(1))

    def _advance_units(self, side, now):
        super()._advance_units(side, now)
        if side==1:
            # Capture actual edge traversal before sensing can clear a valid
            # target on contact. Reject escape, failure, reassignment and cover.
            self.crossed = (self.route & (self.at[1]!=self.old_at) & (self.goal[1]==self.dest)
                            & (self.escape_until[1]<=now) & ~self.in_contact[1])

    def after(self):
        at = self.at[1]
        crossed = self.crossed
        cleared = crossed & (self.goal[1]!=self.dest)
        self.counts.update(crossings=int(crossed.sum()),clearedAfter=int(cleared.sum()),
                           contactAfter=int((cleared&self.in_contact[1]).sum()))
        self.last_cross[(at!=self.old_at)&~crossed] = -1000
        self.moves += crossed.sum(1)
        self.mark('firstMove',crossed.any(1))
        self.mark('clueMove',(crossed&self.clued).any(1))
        self.mark('movedRem',self.rem & crossed.any(1))
        reached = crossed & (at==self.dest)
        first = crossed & self.first_step
        self.counts.update(moved=int(first.sum()),changedMoved=int((first&self.diverged).sum()),
                           reached=int(reached.sum()),changedReached=int((reached&self.diverged).sum()))
        self.first_step[crossed] = False
        self.dest[reached] = -1
        self.last_cross[crossed] = self.t
        self.origin[crossed] = self.old_at[crossed]
        self.low_attack = np.minimum(self.low_attack,self.alive[1].sum(1))
        pairs = branch_pairs(at,self.origin,self.last_cross,self.alive[1],self.t)
        pairs &= (crossed[:,A] | crossed[:,B]) & self.active[:,None]
        self.split_tick[pairs] = self.t
        self.mark('split',pairs.any(1))
        # Both had the same visible target before this step and expended ammo.
        # This does not establish two hits or a geometric encirclement.
        fired = (self.shot[1] & ~self.launched[1] & (self.aimed==self.old_visual))
        self.mark('jointFire',(self.paired & fired[:,A] & fired[:,B]).any(1))
        self.audit.update(at.tobytes())

    def finish(self):
        result = []
        for i in range(self.b):
            facts = {k:None if t[i]<0 else float(t[i]*self.dt) for k,t in self.events.items()}
            result.append(dict(game=i,alive0=int(self.alive[0,i].sum()),alive1=int(self.alive[1,i].sum()),
                               outcome=-int(self.winner[i]),seconds=float(self.elapsed[i]),**facts,
                               firstRemnant=facts["remnant"],lastSight=bool(self.last_sight[i]),lowAttack=int(self.low_attack[i]),
                               freeRows=int(self.free_rows[i]),commits=int(self.committed_rows[i]),
                               crossings=int(self.moves[i]),remTicks=int(self.live_ticks[i]),
                               blindTicks=int(self.blind_ticks[i]),freeTicks=int(self.free_ticks[i])))
        return result


@torch.no_grad()
def play(job):
    spec, weights = job
    (defender,cmd,_,g2,combat,tactics),maps = frozen(SOURCE)
    base = initial()
    attacker = network(model(base,weights))
    hidden = []
    def features(layer,args):
        hidden[:] = [args[0]]
    hook = attacker.score.register_forward_pre_hook(features)
    baseline = network(base).score
    m = maps[spec['layout']]
    e = HuntArena(m,EVAL,spec['seed'],atk_archetype='neural',tactics0=tactics,tactics1=tactics,
                  n0=5,n1=5,sparring=True,seconds=120,tier=7)
    start = opening(e)
    applied = apply_domain(e,spec['domain'])
    e.track()
    intent = Intent(5*EVAL,read(BASE)['movementIntent'])
    adj = torch.as_tensor(m.adj,dtype=torch.float32)
    mem = [torch.zeros((EVAL*5,64)) for _ in range(2)]
    idx = torch.arange(5*EVAL)
    while e.live.any():
        orders, points, actions = [],[],[]
        for s,net in enumerate((defender,attacker)):
            obs = e.observe_attacker() if s else e.observe_defender()
            x,loc,extra,mask = st.tensors(obs,'cpu')
            out = net(x,adj,loc,extra,mem[s])
            mem[s] = st.next_memory(mem[s],out.hidden,loc,mask)
            patrol = st.patrol_decide(e,s,out.scores,x,loc,mask)
            task = patrol.numpy()
            if s:
                alt = st.patrol_decide(e,s,baseline(hidden[0]).squeeze(-1),x,loc,mask)
                e.inspect(task,alt.numpy(),mask.numpy(),x[:,:,9].bool().numpy())
            else:
                feats = torch.as_tensor(e.defender_cmd_features(task[::5]),dtype=torch.float32)
                command = cmd(out.fused[::5],out.g[idx[::5],patrol[::5]],feats).argmax(1).numpy()
            orders.append(task)
            points.append(st.g2_decide(g2,out.fused,out.g[idx,patrol],obs,task,env=e,side=s)[0])
            f,legal,_ = e.policy_features(s,combat)
            raw = st.combat_decide(combat,mem[s],f,legal,env=e,side=s)[0]
            actions.append(intent.decide(e,s,raw,f,legal) if s else raw)
        e.step(orders[0],command,orders[1],*points,*actions)
        e.after()
    hook.remove()
    row = dict(spec,side=1,opening=start,applied=applied,games=e.finish(),stats=dict(intent.stats),
               route=dict(e.counts),trace=e.audit.hexdigest(),score=weights)
    measure(row)
    return row
