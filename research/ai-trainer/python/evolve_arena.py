"""Isolated A reference and B/D attack roster. No changes to simulator physics."""
from collections import Counter
from copy import copy, deepcopy
from functools import lru_cache
from hashlib import sha256

import numpy as np
import torch

from combat_main import checked_files, read
from domain_arena import apply_domain
from endgame_audit import require
from endgame_plan import BASE, EVAL, SOURCE
from endgame_report import measure
from endgame_rollout import opening
from graph_torch import canonical, pin
from hunt_arena import HuntArena, initial, network
from intent_experiment import frozen
from league_arena import mount, policies
import selfplay_train as st


@lru_cache(maxsize=1)
def originals():
    files = checked_files(SOURCE)
    for key in ('cmb','tac','g2'):
        require(files['t0_'+key].read_bytes()==files['t1_'+key].read_bytes(),'unexpected original asymmetry')
    return dict(graph=read(files['t1_g1']),space=read(files['t1_g2']),combat=read(files['t1_cmb']))


@lru_cache(maxsize=1)
def defenses():
    return policies()


def sanitize(g1):
    """Common input exclusions serialized as zero coefficients for both runtimes."""
    pack = dict(graph=deepcopy(g1),space=deepcopy(originals()['space']),combat=read(BASE))
    heads = pack['space']['heads']
    cmb = pack['combat']
    require(heads['cooperation']['features'][7]=='covered' and
            heads['interaction']['features'][5]=='absDy' and
            [cmb['features'][k] for k in (13,14,16)]==['enemyClustered','enemyHpRatio','allyCountNorm'],
            'ABI changed')
    for k,j in [('cooperation',7),('interaction',5)]:
        for row in heads[k]['hidden']:
            row[96+j] = 0.
    for row in cmb['layers']['hidden']:
        for j in (13,14,16):
            row[64+j] = 0.
    return pack


def parameters(pack):
    s = pack['space']['heads']['space']['score'][0][:-1]
    t = pack['combat']['layers']['logits']
    require(len(s)==16 and np.shape(t)==(6,33),'unexpected action heads')
    return np.r_[s,np.ravel(t)]


def materialize(base,theta):
    require(len(theta)==214 and np.isfinite(theta).all() and np.max(np.abs(theta))<=32,'invalid vector')
    p = deepcopy(base)
    p['space']['heads']['space']['score'][0][:-1] = theta[:16].tolist()
    p['combat']['layers']['logits'] = theta[16:].reshape(6,33).tolist()
    return p


def fingerprint(pack):
    return {k:pin(canonical(v)) for k,v in pack.items()}


class JointArena(HuntArena):
    """Observe actual accepted point, movement, and post-intent combat separately."""
    def track(self):
        super().track()
        self.point = np.full_like(self.dest,-1)
        self.point_changed = np.zeros_like(self.dest,bool)
        self.active_point = np.zeros_like(self.dest,bool)
        self.count = {}
        self.point_trace = sha256()
        self.combat_trace = sha256()

    def add(self,key,mask):
        if key not in self.count:
            self.count[key] = np.zeros(self.b,dtype=np.int64)
        self.count[key] += mask.reshape(self.b,5).sum(1)

    def _store_g2(self,side,acts,k):
        if not side:
            return super()._store_g2(side,acts,k)
        idx,_,has,_,keep,due = self.pending
        task = idx.reshape(self.b,5)
        chosen = acts['slot'].reshape(self.b,5).copy()
        mask, ref = self.spatial
        rows = np.arange(self.b*5)
        require(np.array_equal(due,self.patrol_due(1)) and
                np.all(mask[rows,chosen.ravel()] | ~has.ravel()),'illegal G2 point')
        follow = has & keep & (task==self.goal[1])
        # In native ChoosePoint runs only for a new task. Preserve the issued
        # point on keep in BOTH arms, including the final settling lease.
        chosen[follow] = self.g2_slot[1][follow]
        fresh = has & ~follow & (task!=self.at[1])
        valid = fresh & (mask.sum(1).reshape(self.b,5)>1)
        require(np.all(mask[rows,chosen.ravel()] | ~has.ravel()),'invalid kept point')
        self.active_point &= follow | ~due
        self.active_point[fresh] = valid[fresh]
        self.point[fresh] = chosen[fresh]
        self.point_changed[fresh] = (chosen!=ref)[fresh] & valid[fresh]
        self.fresh = valid
        self.add('pointEligible',valid)
        self.add('pointChanged',valid & self.point_changed)
        self.add('pointKept',follow)
        super()._store_g2(side,dict(acts,slot=chosen.ravel()),k)
        require(np.array_equal(self.g2_slot[1][valid],chosen[valid]),'point not stored')
        self.point_trace.update(np.where(valid,chosen,-1).tobytes())

    def _commit(self,side,actions,now,issued,deadline,last_gap):
        super()._commit(side,actions,now,issued,deadline,last_gap)
        if side:
            self.active_point &= (self.goal[1]==self.dest) & (self.dest>=0)
            require(not (self.fresh & ~self.active_point).any(),'uncommitted G2 pick')
            self.add('pointCommit',self.fresh)
            self.engaged = (self.old_visual>=0) & self.active[:,None]
            self.add('combatContact',self.engaged)
            self.add('remContact',(self.old_visual>=0)&self.rem[:,None])

    def _shooting_move(self,side,u,room,melee):
        steer,dist = super()._shooting_move(side,u,room,melee)
        if side:
            self.walk[:,u] = dist
        return steer,dist

    def _advance_units(self,side,now):
        if side:
            self.walk = np.zeros((self.b,5))
        super()._advance_units(side,now)
        if side:
            reached = self.crossed & self.active_point & (self.at[1]==self.dest)
            require(np.array_equal(self.at_slot[1][reached],self.point[reached]),'point mismatch at entry')
            self.add('pointReached',reached)
            self.add('changedPointReached',reached & self.point_changed)
            self.active_point[reached] = False
            moved = self.engaged & (self.walk>0.)
            self.add('walkContact',moved)
            self.add('walkRem',moved & self.rem[:,None])
            self.add('contactRoomChange',self.engaged & (self.at[1]!=self.old_at))
            self.add('pushWalk',moved & (self.combat_act[1]==1) & ~self.melee[1])
            self.add('walkPixels',np.where(self.engaged,self.walk,0.).round().astype(int))
            self.add('remRoomChange',self.engaged & self.rem[:,None] & (self.at[1]!=self.old_at))

    def _set_combat(self,side,actions):
        super()._set_combat(side,actions)
        if side:
            valid = actions>=0
            require(np.array_equal(self.combat_act[1].ravel()[valid],actions[valid]),'combat rejected')
            self.combat_trace.update(actions.tobytes())
            self.add('combatIssued',valid)
            self.add('proposalChanged',self.raw_change)
            self.add('combatChanged',self.action_change)
            for a in range(6):
                self.add('action'+str(a),actions==a)

    def after(self):
        super().after()
        fired = self.engaged & (self.old_visual==self.aimed) & self.shot[1] & ~self.launched[1]
        self.add('visibleShot',fired)
        self.add('remShot',fired & self.rem[:,None])

    def finish(self):
        result = super().finish()
        for i,g in enumerate(result):
            g['actual'] = {k:int(v[i]) for k,v in self.count.items()}
        return result


def alter_gate(intent,e,raw,f,legal):
    # Re-score from the same BEFORE state, including the existing commitment.
    shadow = copy(intent)
    shadow.stats = Counter()
    shadow.samples = None
    return shadow.decide(e,1,raw,f,legal)


@torch.no_grad()
def battle(job):
    spec,pack,base = job
    (defender,_,_,_,_,tactics),maps = frozen(SOURCE)
    m = maps[spec['layout']]
    joint = base is not None
    attacker = network(pack['graph'])
    opponent = defenses()[spec.get('opponent','g78')]
    players = [mount(opponent,0,EVAL),mount(pack,1,EVAL)]
    saved = []
    if joint:
        ref = mount(base,1,EVAL)
        reference = network(base['graph']).score
        def capture(module,args):
            saved[:] = [args[0]]
        hook = attacker.score.register_forward_pre_hook(capture)
    arena = JointArena if joint else HuntArena
    e = arena(m,EVAL,spec['seed'],atk_archetype='neural',tactics0=tactics,tactics1=tactics,
              n0=5,n1=5,sparring=True,seconds=120,tier=7)
    start = opening(e)
    applied = apply_domain(e,spec['domain'])
    e.track()
    adj = torch.as_tensor(m.adj,dtype=torch.float32)
    idx = torch.arange(5*EVAL)
    while e.live.any():
        orders,points,actions = [],[],[]
        for side,net in enumerate((defender,attacker)):
            p = players[side]
            obs = e.observe_attacker() if side else e.observe_defender()
            x,loc,extra,mask = st.tensors(obs,'cpu')
            out = net(x,adj,loc,extra,p.memory)
            p.memory = st.next_memory(p.memory,out.hidden,loc,mask)
            patrol = st.patrol_decide(e,side,out.scores,x,loc,mask)
            task,node = patrol.numpy(),out.g[idx,patrol]
            if side:
                # The G1 trials change only score weights. When probing later
                # layers this is the reference readout on the current encoding.
                comparison = (st.patrol_decide(e,1,reference(saved[0]).squeeze(-1),x,loc,mask).numpy()
                              if joint else task)
                e.inspect(task,comparison,mask.numpy(),x[:,:,9].bool().numpy())
            else:
                feats = torch.as_tensor(e.defender_cmd_features(task[::5]),dtype=torch.float32)
                command = p.command(out.fused[::5],node[::5],feats).argmax(1).numpy()
            orders.append(task)
            point,_,features = st.g2_decide(p.space,out.fused,node,obs,task,env=e,side=side)
            points.append(point)
            if side and joint:
                sp,valid = features[:2]
                n = sp.shape[1]
                score = ref.space.score_head('space',out.fused[:,None,:].expand(-1,n,-1),
                                             node[:,None,:].expand(-1,n,-1),sp).masked_fill(~valid,-1e9)
                e.spatial = valid.numpy(),score.argmax(1).numpy().reshape(EVAL,5)
            f,legal,_ = e.policy_features(side,p.combat)
            raw = st.combat_decide(p.combat,p.memory,f,legal,env=e,side=side)[0]
            if side and joint:
                alt = st.combat_decide(ref.combat,p.memory,f,legal,env=e,side=side)[0]
                other = alter_gate(p.gate,e,alt,f,legal)
                e.raw_change = alt!=raw
            action = p.gate.decide(e,side,raw,f,legal)
            if side and joint:
                e.action_change = action!=other
            actions.append(action)
        e.step(orders[0],command,orders[1],*points,*actions)
        e.after()
    r = dict(spec,side=1,opening=start,applied=applied,games=e.finish(),stats=dict(players[1].gate.stats),
             route=dict(e.counts),trace=e.audit.hexdigest(),score=pack['graph']['layers']['score'][0][:-1],
             attack=fingerprint(pack),defense=fingerprint(opponent),opponentStats=dict(players[0].gate.stats))
    if joint:
        hook.remove()
        r.update(pointTrace=e.point_trace.hexdigest(),combatTrace=e.combat_trace.hexdigest(),
                 totals={k:int(v.sum()) for k,v in e.count.items()})
    measure(r)
    return r
