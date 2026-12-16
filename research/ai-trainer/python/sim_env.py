"""Vectorized room-level simulator. One batch shares a layout, never a policy state."""
import argparse
import json
from itertools import combinations
from time import perf_counter

import numpy as np

from graph_network import domain
from maps import ROOT, bfs

DATA = ROOT/"data"
DT = 0.25
HORIZON = int(90/DT)


def library(split):
    return [Layout(row) for row in json.loads((DATA/"maps.json").read_bytes())[split]]


class Layout:
    def __init__(self, row):
        self.name, self.ship = row["name"], row["ship"]
        self.ids, self.links = row["ids"], row["links"]
        self.n = n = len(self.ids)
        self.xy = np.array([r.get("target", r["center"]) for r in row["rooms"]])
        self.size = np.minimum(1, [[r["width"]/2000,r["height"]/500] for r in row["rooms"]])
        self.passages = np.array([(e["a"],e["b"]) for e in row["edges"]])
        self.adj = np.zeros((n,n))
        self.degree = np.minimum(1, np.array(list(map(len,self.links)))/5)
        self.hops = np.empty((n,n), int)
        self.cost = np.zeros((n,n))
        self.vertical = np.zeros((n,n), bool)
        for e in row["edges"]:
            a,b = e["a"],e["b"]
            self.vertical[a,b] = self.vertical[b,a] = bool(e["vertical"])
            self.cost[a,b] = self.cost[b,a] = max(1, e["length"]*(1.3 if e["vertical"] else 1))
        for i,near in enumerate(self.links):
            self.adj[i,near] = 1/len(near)
            d = bfs(self.links, i)
            self.hops[i] = [d[j] for j in range(n)]
            domain(self.ids, self.links, i)
        self.legal = (self.hops > 0) & (self.hops <= 6)
        self.inverse = self.legal/np.maximum(1,self.hops)
        # Shortest hop routes. Resolve ties by total travel cost, then room order.
        self.next = np.tile(np.arange(n)[:,None], (1,n))
        travel = np.zeros((n,n))
        for depth in range(1, self.hops.max()+1):
            for i,j in zip(*np.where(self.hops == depth)):
                travel[i,j], self.next[i,j] = min(
                    (self.cost[i,k]+travel[k,j],k) for k in self.links[i] if self.hops[k,j]==depth-1)

    def routes_without(self, passages):
        """One removed undirected edge per layout copy. -1 means no route.
        Only the movement referee may consult this table, after an attempted crossing.
        """
        n = self.n
        adjacent = np.broadcast_to(self.adj>0,(len(passages),n,n)).copy()
        idx = np.flatnonzero(passages[:,0]>=0)
        a,b = passages[idx].T
        adjacent[idx,a,b] = adjacent[idx,b,a] = False
        # Floyd-Warshall. Prefer fewest hops, then travel cost, as on the intact graph.
        weight = n*self.cost.max()+1
        dist = np.where(adjacent,weight+self.cost,np.inf)
        dist[:,np.arange(n),np.arange(n)] = 0
        first = np.where(adjacent,np.arange(n),-1)
        for k in range(n):
            via = dist[:,:,k,None]+dist[:,None,k,:]
            first = np.where(via<dist,first[:,:,k,None],first)
            np.minimum(dist,via,out=dist)
        return first


class Batch:
    """All stochastic inputs are drawn for every game at each tick, even after termination."""
    def __init__(self, layout, batch, seed, mode="hunt", agents=2, lock_rate=.5, inertia=True):
        if mode not in ("hunt","sector") or agents not in ((2,) if mode=="hunt" else (2,3)):
            raise ValueError("mode/team size")
        self.map, self.mode, self.b, self.a, self.inertia = layout, mode, batch, agents, inertia
        self.cal = c = json.loads((DATA/"calibration.json").read_bytes())
        self.rng = r = np.random.default_rng(seed)
        n = layout.n
        self.rows = np.arange(batch*agents)
        self.episodes = np.arange(batch)
        self.pairs = list(combinations(range(agents),2))
        # Separate RNG keeps paired openings and the transient noise stream unchanged.
        if not 0<=lock_rate<=1:
            raise ValueError("lock rate")
        self.locked = np.full((batch,2),-1)
        self.known = np.zeros(len(self.rows),bool)
        self.retry = np.zeros((len(self.rows),n),int)
        self.routes = None
        if mode=="hunt" and lock_rate:
            locks = np.random.default_rng([seed, 122])
            selected = locks.random(batch)<lock_rate
            self.locked[selected] = layout.passages[locks.integers(len(layout.passages),size=selected.sum())]
        self.t = 0
        self.live = np.ones(batch, bool)
        self.win = np.zeros(batch, bool)
        self.steps = np.zeros(batch, int)
        self.metrics = dict.fromkeys(("sameRoom","sameGoal","separation","crossfire","outside","contact",
                                      "switches","newTasks"),0.)
        if mode=="hunt":
            self.metrics.update(lockBlocked=0.,detour=0.)
        # Hunt squads usually spawn co-located in the same room (matching Probe/campaign);
        # sector garrisons start at separated posts around the defended core.
        self.core = r.integers(n,size=batch)
        d = layout.hops[self.core]
        starts = np.argsort(r.random(d.shape) + np.where((d>0)&(d<=2),0,2),axis=1)[:,:agents]
        starts[:,0] = self.core
        if mode=="hunt" and inertia:
            co = r.random(batch) < 0.75
            starts[:,1] = np.where(co, self.core, starts[:,1])
        self.at = self.home = starts.flatten()
        # Small physical spawn offset (like Probe -70/-30) breaks exact tie symmetry at tick 0.
        self.offset = np.zeros((len(self.rows), 2))
        if inertia:
            slot = self.rows % agents
            self.offset[:,0] = (slot - 0.5*(agents-1)) * 40.0
        self.radius = r.integers(2,5,size=batch*agents)
        far = layout.hops[starts].min(1)
        cut = np.minimum(far.max(1), max(2,min(6,n//7)))
        self.prey = (r.random(far.shape) + (far>=cut[:,None])*2).argmax(1)
        self.prev_prey = self.prey.copy()
        self.prior = self.prey.copy()
        self.style = r.integers(4,size=batch)
        self.wait = np.zeros(batch)
        self.destination = self.prey.copy()
        self.hits = np.zeros(batch, int)
        self.breach = np.zeros(batch,int)
        self.hit_cd = np.zeros(batch, int)
        self.breach_cd = np.zeros(batch, int)
        self.engage = np.zeros(batch)
        base_speed = c["signedSpeed"]["mean"] if inertia else c["positiveSpeed"]["median"]
        self.speed = base_speed * r.uniform(.86,1.14,size=len(self.rows))
        self.goal = np.full_like(self.at,-1)
        self.segment = self.at.copy()
        self.travel = np.zeros(len(self.rows))
        self.stall = np.zeros(len(self.rows))
        self.final_left = np.zeros(len(self.rows), int)
        self.issued = np.zeros_like(self.travel)
        self.deadline = np.zeros_like(self.travel)
        self.last_gap = np.zeros_like(self.travel)
        self.blocked = np.zeros(len(self.rows),bool)
        self.unknown = self.blocked.copy()
        self.own, self.peer, self.claim = np.full((3,len(self.rows),n),-np.inf)
        self.own[self.rows,self.at] = 0
        self.maximum = c["maximum"]["median"]
        self.vitality = r.uniform(c["vitality"]["p10"],self.maximum,len(self.rows))
        self.oxygen = c["oxygen"]["median"]
        self.clue = np.full(len(self.rows), -1, int)
        self.clue_at = np.full(len(self.rows), -np.inf)
        self.clue_since = np.full(len(self.rows), -np.inf)
        self.age = np.zeros(len(self.rows))
        self.duration = np.zeros(len(self.rows))
        self.confirmed = np.zeros(len(self.rows), bool)
        self.covered = np.zeros(len(self.rows), bool)
        self.history = [self.prey.copy()]
        self._sense(prey_active=np.zeros(batch, bool))

    def _sense(self, prey_active):
        r, m, now = self.rng, self.map, self.t*DT
        ep = self.rows // self.a
        prey_room = self.prey[ep]
        dist = m.hops[self.at, prey_room]
        moving = prey_active[ep]
        # Range-limited persistent clues: footsteps 1-2 hops, rare loud report 3-4 hops,
        # no magic 6-hop radar on silent stationary targets.
        p = np.where(dist==1, np.where(moving, 0.24, 0.03),
            np.where(dist==2, np.where(moving, 0.08, 0.005),
            np.where((dist==3)|(dist==4), np.where(moving, 0.02, 0.0), 0.0)))
        u = r.random((3, len(self.rows)))
        heard = (u[0] < p) & m.legal[self.at, prey_room]
        same_clue = heard & (self.clue == prey_room) & ((now - self.clue_at) < 4.0)
        new_clue = heard & ~same_clue
        self.clue = np.where(heard, prey_room, self.clue)
        self.clue_at = np.where(heard, now, self.clue_at)
        self.clue_since = np.where(new_clue, now, self.clue_since)
        # Expire stale or out-of-domain clues (>4s matches GuardDutyController fresh window).
        alive_clue = (self.clue >= 0) & ((now - self.clue_at) < 4.0) & m.legal[self.at, np.maximum(0, self.clue)]
        self.clue = np.where(alive_clue, self.clue, -1)
        self.age = np.where(alive_clue, np.maximum(0.0, now - self.clue_at), 0.0)
        self.duration = np.where(alive_clue, np.maximum(0.0, now - self.clue_since), 0.0)
        conf_new = (dist <= 2) | (u[1] < 0.65)
        self.confirmed = np.where(new_clue, conf_new, np.where(same_clue, self.confirmed | conf_new, self.confirmed & alive_clue))
        # Covered if a teammate is already at/adjacent to the clue or targeting it.
        if self.a == 2:
            mate = self.rows ^ 1
            mate_near = (self.goal[mate] == self.clue) | (m.hops[self.at[mate], np.maximum(0, self.clue)] <= 1)
            self.covered = alive_clue & (mate_near | (u[2] < 0.02))
        else:
            self.covered = alive_clue & (u[2] < self.cal["covered"])

    def observe(self):
        m, now, rows = self.map, self.t*DT, self.rows
        goal, at = self.goal, self.at
        final = self.final_left > 0
        keep = (goal>=0) | final
        legal = m.legal[at]
        x = np.zeros((len(rows),m.n,14))
        for col, table, scale in ((0,self.own,24),(2,self.peer,24),(4,self.claim,5)):
            x[:,:,col] = np.minimum(1,(now-table)/scale)
            x[:,:,col+1] = np.isfinite(table)
        x[:,:,6] = m.inverse[at]
        x[:,:,7] = m.degree
        x[rows,at,8] = 1
        x[rows,np.maximum(0,goal),9] = keep
        x[rows,np.maximum(0,self.clue),10] = self.clue>=0
        x[:,:,11:13] = m.size
        alpha = self.travel / np.maximum(1,m.cost[at,self.segment])
        xy = m.xy[at]+self.offset+alpha[:,None]*(m.xy[self.segment]-m.xy[at])
        dx = xy[:,None,:] - m.xy
        self.gaps = np.hypot(dx[:,:,0],dx[:,:,1])
        x[:,:,13] = np.minimum(1,self.gaps/1500)
        s = np.zeros((len(rows),16))
        s[:,0] = s[:,15] = keep
        s[:,1] = keep*np.clip((self.deadline-now)/6,0,1)
        s[:,2] = keep*np.clip((now-self.issued)/6,0,1)
        s[:,3] = keep*x[rows,np.maximum(0,goal),13]
        s[:,4] = keep
        s[:,5] = keep*np.clip((self.last_gap-self.gaps[rows,np.maximum(0,goal)])/375,-1,1)
        s[:,6] = keep & ~self.unknown
        s[:,7] = keep & self.blocked
        s[:,8] = final
        s[:,9] = min(1,now,DT)
        s[:,10] = self.clue>=0
        s[:,11] = np.minimum(1,self.age/4)
        s[:,12] = np.minimum(1,self.duration)
        s[:,13],s[:,14] = self.confirmed, self.covered
        fresh = (x[:,:,4]<1) & (legal | (x[:,:,8]==1))
        extra = np.ones((len(rows),6))
        extra[:,0] = np.clip(self.vitality/self.maximum,0,1)
        extra[:,2] = np.clip(self.oxygen/100,0,1)
        extra[:,4] = legal.sum(1)/64
        extra[:,5] = fresh.any(1)
        # During final in-room lease, all new targets are masked (only keep is legal, matching GuardNeuralBrain).
        mask = legal & (x[:,:,9]==0) & ~final[:,None]
        if self.mode=="hunt":
            # Do not reassign a recently failed goal while a fresh choice exists.
            allowed = mask & (self.retry<=self.t)
            mask = np.where(allowed.any(1,keepdims=True),allowed,mask)
        return x,s,extra,mask

    def view(self, obs, i):
        x,s,e,mask = obs
        m = self.map
        legal = np.flatnonzero(m.legal[self.at[i]])
        return dict(ids=m.ids, links=m.links, at=int(self.at[i]),
                    goal=None if self.goal[i]<0 else int(self.goal[i]), x=x[i].tolist(),
                    scene=s[i].tolist(), extra=e[i].tolist(), legal=[m.ids[j] for j in legal],
                    mask=mask[i,legal].tolist(), vitality=float(self.vitality[i]),
                    maximum=self.maximum, oxygen=self.oxygen)

    def _opponent(self, start):
        m,r,p = self.map, self.rng, self.prey
        u = r.random((3,self.b))
        noise = r.random((self.b,m.n))
        threat = m.hops[start].min(1)
        if self.mode=="sector":
            score = noise - m.hops[self.core]*(u[0,:,None]<.82)
            pause = (u[1]<.17) | (p==self.core)
        else:
            # Random walk, flee nearby noise, avoid doubling back, or camp/ambush in a distant room.
            flee = (self.style==1) & (threat[self.episodes,p]<=3)
            score = noise + flee[:,None]*threat
            score[self.episodes,self.prior] -= 2*(self.style==2)
            pause = (self.style==3) & (u[1]<.88) & (self.wait>-4*DT)
        move = (self.wait<=0) & ~pause
        exits = m.adj[p]>0
        a,b = self.locked.T
        at_gate = (p==a)|(p==b)
        exits[at_gate,np.where(p==a,b,a)[at_gate]] = False
        move &= exits.any(1)
        choice = np.where(exits,score,-np.inf).argmax(1)
        self.destination = np.where(move, choice, self.destination)
        speed = self.cal["positiveSpeed"]["median"]*(.65+.35*u[2])
        self.wait = np.where(move,m.cost[p,self.destination]/speed + (.5 if self.inertia else 0.),self.wait)-DT
        arrived = (self.wait<=0) & (self.destination!=p)
        self.prior = np.where(arrived,p,self.prior)
        active = move | arrived | ((self.destination!=p) & (self.wait>0))
        return np.where(arrived,self.destination,p), active

    def _radio(self, action, start):
        r, c, now = self.rng, self.cal, self.t*DT
        # Outgoing positions and intentions are committed simultaneously, after ranking.
        sent = r.random((self.b,self.a)) < 1-np.exp(-DT*c["peerHz"])
        # Always broadcast when starting a brand new task (matches HunterPatrol.Broadcast room/dest change).
        changed = (action != self.goal).reshape(self.b, self.a)
        sent |= changed
        claimed = sent & (r.random(sent.shape)<min(1,c["claimHz"]/c["peerHz"]))
        goals = action.reshape(self.b,self.a)
        for src in range(self.a):
            for dst in range(self.a):
                if src == dst:
                    continue
                for valid,table,values in ((sent,self.peer,start),(claimed,self.claim,goals)):
                    i = self.episodes[valid[:,src]]
                    table[i*self.a+dst,values[i,src]] = now

    def _route(self, action):
        m, old = self.map, self.at
        first = m.next[old,action]
        a,b = self.locked[self.rows//self.a].T
        attempt = ((old==a)&(first==b)) | ((old==b)&(first==a))
        # Discover a lock by trying it, independently for each hunter. On later
        # ticks take a real alternate path if one exists, even for the same goal.
        if not (attempt | self.known).any():
            return first, attempt, self.known.copy()
        if self.routes is None:
            edges, self.route_index = np.unique(self.locked,axis=0,return_inverse=True)
            self.routes = m.routes_without(edges)
        alt = self.routes[self.route_index[self.rows//self.a],old,action]
        failed = (attempt & ~self.known) | (self.known & (alt<0))
        detour = self.known & (alt>=0) & (alt!=first)
        self.known |= attempt
        return np.where(detour,alt,first), failed, detour

    def step(self, action):
        m, r, rows, active = self.map, self.rng, self.rows, self.live.copy()
        in_final = self.final_left > 0
        valid_act = np.where(in_final, action == self.at, (action >= 0) & m.legal[self.at, np.maximum(0, action)])
        if not np.all(valid_act):
            raise ValueError("illegal action")
        old = self.at
        start = old.reshape(self.b,self.a)
        prey, prey_active = self._opponent(start)
        if self.mode=="hunt":
            # Only penalize reservations visible when the actor ranked this action.
            reserved = (self.t*DT-self.claim[rows,action] < 5).reshape(start.shape)
            trailing = (self.t*DT-self.peer[rows,action] < 8) & (action!=self.clue)
        self._radio(action,start)
        now = self.t*DT
        had_goal = (self.goal >= 0) & ~in_final
        changed = (action != self.goal) & ~in_final
        mid_switch = had_goal & changed
        was_blocked = self.blocked.copy()
        self.issued = np.where(changed,now,self.issued)
        self.last_gap = self.gaps[rows,action]
        nxt, locked, detour = self._route(action)
        locked &= ~in_final
        detour &= ~in_final
        self.retry[rows[locked],action[locked]] = self.t+1+int(30/DT)
        u,v = r.random((2,len(rows)))
        # Transient path unknowns/blocks occur primarily on fresh path searches, not randomly every 0.25s.
        p_block = np.where(changed, self.cal["activeBlocked"], self.cal["activeBlocked"]*0.15)
        p_unk = np.where(changed, self.cal["activeUnknown"], self.cal["activeUnknown"]*0.15)
        self.blocked = (~in_final) & (locked | (u < p_block))
        self.unknown = (~in_final) & (~self.blocked & (u < p_block + p_unk))
        # Physical switching inertia: turning/replanning stalls movement, just like IndoorsSteeringManager.
        if self.inertia:
            turn_switch = mid_switch & (nxt != self.segment)
            same_dir_switch = mid_switch & (nxt == self.segment)
            new_start = (~had_goal) & changed
            self.stall = np.where(turn_switch, np.maximum(self.stall, 1.25),
                         np.where(same_dir_switch, np.maximum(self.stall, 0.75),
                         np.where(new_start, np.maximum(self.stall, 0.25), self.stall)))
        stalled = self.stall > 0
        self.stall = np.maximum(0.0, self.stall - DT)
        # Continuing along the same edge preserves partial travel. Turning back costs distance.
        budget = self.speed*DT*(.75+.50*v) * (~self.blocked) * (~stalled) * (~in_final)
        same = self.segment==nxt
        progress = np.where(in_final, 0.0, np.where(same,self.travel,-self.travel)+budget)
        self.segment = np.where(in_final, old, np.where(progress<0,self.segment,nxt))
        self.travel = np.where(in_final, 0.0, np.abs(progress))
        arrived = (~in_final) & (self.travel >= m.cost[old,self.segment])
        crossed_vert = arrived & m.vertical[old, self.segment]
        self.at = np.where(arrived,self.segment,old)
        self.travel[arrived] = 0
        # Door / hatch / ladder crossing pause produces authentic zero-progress ticks on real crossings.
        if self.inertia:
            self.stall = np.where(crossed_vert, np.maximum(self.stall, 1.00),
                         np.where(arrived, np.maximum(self.stall, 0.50), self.stall))
        self.t += 1
        end = self.t*DT
        # Decrement active final lease, or enter final lease upon arriving at target room.
        enter_final = self.inertia & arrived & (self.at == action)
        final_ticks = r.integers(2, 7, size=len(rows))
        self.final_left = np.where(in_final, self.final_left - 1, np.where(enter_final, final_ticks, 0))
        still_final = self.final_left > 0
        self.deadline = np.where(arrived,end+6,np.where(changed,now+6,self.deadline))
        keep_next = still_final | ((self.deadline>end) & m.legal[self.at,action] & ~in_final)
        self.goal = np.where(keep_next, np.where(still_final, self.at, action), -1)
        scale = DT / 1.5
        if self.mode=="hunt":
            self.metrics["lockBlocked"] += float(locked.reshape(start.shape)[active].sum()/self.a)
            self.metrics["detour"] += float(detour.reshape(start.shape)[active].sum()/self.a)
            # The other row of each hunter pair is its teammate.
            first_visit = arrived & ~np.isfinite(self.own[rows,self.at]) & ~np.isfinite(self.own[rows ^ 1,self.at])
        self.metrics["switches"] += float(mid_switch.reshape(start.shape)[active].sum()/self.a)
        self.metrics["newTasks"] += float(changed.reshape(start.shape)[active].sum()/self.a)
        self.own[rows,self.at] = end
        pos = self.at.reshape(self.b,self.a)
        goals = action.reshape(self.b,self.a)
        contact = (pos==prey[:,None]) | ((start==prey[:,None]) & (pos==self.prey[:,None]))
        nearby = m.hops[pos,prey[:,None]]<=1
        same_room = np.zeros(self.b)
        same_goal = np.zeros(self.b)
        separation = np.zeros(self.b)
        cross = np.zeros(self.b,bool)
        for i,j in self.pairs:
            d = m.hops[pos[:,i],pos[:,j]]
            same_room += (d==0)
            same_goal += (goals[:,i]==goals[:,j])
            separation += d
            cross |= nearby[:,i] & nearby[:,j] & (d>0)
        same_room /= len(self.pairs)
        same_goal /= len(self.pairs)
        separation /= len(self.pairs)
        hit = contact.any(1)
        spill = np.maximum(0,m.hops[self.home,self.at]-self.radius).reshape(self.b,self.a)
        if self.mode=="hunt":
            # Native games take ~3-5s after co-location to finish combat (faster with 2-hunter pinch/crossfire).
            if self.inertia:
                rate = contact.sum(1) * DT + 0.5 * cross * DT
                self.engage = np.where(hit, self.engage + rate, np.maximum(0.0, self.engage - 0.25*DT))
                won = self.engage >= 3.5
            else:
                won = hit
            lost = np.zeros_like(hit)
            # A short coordinated intercept is useful. Pay for distinct approaches,
            # never for increasing raw distance between the hunters.
            crowd = ~(hit | cross)
            together = start[:,0]==start[:,1]
            team = (3.+1.5*(1-self.t/HORIZON))*won + scale*(-.045 + .10*cross)
            team -= scale*crowd*(.10*same_goal + (.08+.08*together)*same_room)
            reward = team[:,None] + scale*.55*contact + .55*contact*won[:,None]
            # A stale reservation alone must not override a fresh pursuit.
            conflict = reserved & (same_goal[:,None]>0)
            reward -= scale*(.15*conflict + .075*trailing.reshape(pos.shape))*crowd[:,None]
            reward += .075*first_visit.reshape(pos.shape)*(same_room==0)[:,None]
            approach = m.next[prey[:,None],pos]
            flank = ((approach[:,0]!=approach[:,1]) & ~hit &
                     (m.hops[pos,prey[:,None]]<=3).all(1))
            reward += .07*flank[:,None]*(m.hops[pos,prey[:,None]] < m.hops[start,prey[:,None]])
            # Penalize unnecessary mid-transit target churn (excluding blocked reroutes and fresh confirmed clues).
            churn = mid_switch & ~was_blocked & ~((action == self.clue) & self.confirmed)
            reward -= .035*churn.reshape(pos.shape)
        else:
            # Two contacts, or support from another doorway, repel the probe (cooldown matches 1.5s cadence).
            hit_evt = (hit | cross) & (self.hit_cd <= 0)
            breach_evt = (prey == self.core) & (self.breach_cd <= 0)
            self.hits += (hit & (self.hit_cd <= 0)).astype(int) + (cross & (self.hit_cd <= 0)).astype(int)
            self.breach += breach_evt.astype(int)
            self.hit_cd = np.where(hit_evt, int(1.5/DT), np.maximum(0, self.hit_cd - 1))
            self.breach_cd = np.where(breach_evt, int(1.5/DT), np.maximum(0, self.breach_cd - 1))
            won = self.hits>=2
            lost = (self.breach>=2) & ~won
            team = 3.*won - 2.*lost + .55*(hit & hit_evt) + .42*(cross & hit_evt) - scale*(.09*same_room + .04*same_goal)
            reward = team[:,None] + .22*(contact & hit_evt[:,None]) - scale*.12*spill
        # Dense credit for investigating reported rooms and closing distance. The referee
        # uses actual post-action distances only in rewards, never in the observation.
        before = m.hops[start,self.prey[:,None]]
        after = m.hops[pos,self.prey[:,None]]
        if self.mode=="hunt":
            # Credit the lead hunter for reducing the team's remaining distance.
            lead = before==before.min(1,keepdims=True)
            reward += .18*lead*(before-after)
        reward += .14*(before-after)
        reward += scale*.18*((action==self.clue)&(self.clue>=0)&~in_final).reshape(pos.shape)
        if self.mode=="hunt":
            # Keeping a dead end must cost more than the report-following bonus.
            reward -= (.25*locked + .35*(locked & ~changed)).reshape(pos.shape)
        for key,val in zip(("sameRoom","sameGoal","separation","crossfire","outside","contact"),
                           (same_room,same_goal,separation,cross,(spill>0).mean(1),hit)):
            self.metrics[key] += float(val[active].sum())
        self.steps += active
        self.win |= active & won
        self.live &= ~(won | lost) & (self.t<HORIZON)
        reward -= ((self.t==HORIZON) & ~won & ~lost)[:,None]
        self.prev_prey = self.prey.copy()
        self.prey = prey
        self.history = self.history[-3:]+[prey]
        self._sense(prey_active)
        return (reward*active[:,None]).flatten()

    def result(self):
        return dict(games=self.b,wins=int(self.win.sum()),steps=int(self.steps.sum()),
                    winSeconds=float(self.steps[self.win].sum()*DT),**self.metrics)


def handwritten_follow(obs):
    x,s,_,mask = obs
    claim = (x[:,:,4]<1)
    available = mask & ~claim
    fresh = (x[:,:,10]==1) & (s[:,11:12]<1) & available
    # Unvisited first, then nearest by hops. Keep unless a different confirmed report arrives.
    rank = np.minimum(x[:,:,0],x[:,:,2])*10+x[:,:,6]
    score = np.where(mask,rank+20*available+50*fresh,-np.inf)
    keep = (s[:,8]>0) | ((s[:,0]>0) & ~(fresh.any(1) & (s[:,13]>0)))
    return np.where(keep,x[:,:,9].argmax(1),score.argmax(1))


def summarize(results, elapsed):
    totals = {k:sum(row[k] for row in results) for k in results[0]}
    games, wins, steps = totals["games"], totals["wins"], totals["steps"]
    metrics = {k:totals[k]/steps for k in list(totals)[4:]}
    return dict(games=games,wins=wins,steps=steps,winRate=wins/games,
                winTime=totals["winSeconds"]/wins if wins else None,
                seconds=elapsed,episodesPerMinute=games*60/elapsed,stepsPerSecond=steps/elapsed,**metrics)


def benchmark(mode, batch, rounds, seed):
    layouts = library("train")
    results = []
    started = perf_counter()
    for i in range(rounds):
        env = Batch(layouts[i%len(layouts)],batch,seed+i,mode,3 if mode=="sector" else 2)
        while env.live.any():
            env.step(handwritten_follow(env.observe()))
        results.append(env.result())
    return summarize(results,perf_counter()-started)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode",choices=["hunt","sector"],default="hunt")
    p.add_argument("--batch",type=int,default=96)
    p.add_argument("--rounds",type=int,default=18)
    p.add_argument("--seed",type=int,default=101)
    args = p.parse_args()
    summary = json.dumps(benchmark(**vars(args)),indent=2)
    (ROOT/"runs").mkdir(exist_ok=True)
    (ROOT/f"runs/{args.mode}_sim.json").write_text(summary+"\n")
    print(summary)
