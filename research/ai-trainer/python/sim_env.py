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
        self.centers = np.array([r["center"] for r in row["rooms"]], float)
        self.size = np.minimum(1, [[r["width"]/2000,r["height"]/500] for r in row["rooms"]])
        self.widths = np.array([r["width"] for r in row["rooms"]], float)
        self.heights = np.array([r["height"] for r in row["rooms"]], float)
        self.wide = self.widths >= 550.0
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

        # Authentic .sub interior pixel waypoints per room (padded to K_SPACE=12 with pt_valid mask)
        self.k_space = 12
        self.pt_xy = np.zeros((n, self.k_space, 2), dtype=np.float32)
        self.pt_u = np.zeros((n, self.k_space), dtype=np.float32)
        self.pt_v = np.zeros((n, self.k_space), dtype=np.float32)
        self.pt_deg = np.zeros((n, self.k_space), dtype=np.float32)
        self.pt_ihops = np.zeros((n, self.k_space), dtype=np.float32)
        self.pt_door_dist = np.zeros((n, self.k_space), dtype=np.float32)
        self.pt_valid = np.zeros((n, self.k_space), dtype=bool)
        self.pt_count = np.ones(n, dtype=int)
        for i, rm in enumerate(row["rooms"]):
            cx, cy = float(self.centers[i, 0]), float(self.centers[i, 1])
            rw, rh = max(1.0, float(self.widths[i])), max(1.0, float(self.heights[i]))
            raw_pts = rm.get("points") or [[float(self.xy[i, 0]), float(self.xy[i, 1]), 1, 0, 120.0]]
            raw_pts = raw_pts[:self.k_space]
            self.pt_count[i] = len(raw_pts)
            for k, pt in enumerate(raw_pts):
                px, py, deg, ih, dd = float(pt[0]), float(pt[1]), float(pt[2]), float(pt[3]), float(pt[4])
                self.pt_xy[i, k, 0] = px
                self.pt_xy[i, k, 1] = py
                self.pt_u[i, k] = np.clip(2.0 * (px - cx) / rw, -1.0, 1.0)
                self.pt_v[i, k] = np.clip(2.0 * (py - cy) / rh, -1.0, 1.0)
                self.pt_deg[i, k] = min(1.0, deg / 4.0)
                self.pt_ihops[i, k] = ih
                self.pt_door_dist[i, k] = dd
                self.pt_valid[i, k] = True
            # Fill unused padded slots with slot 0 coordinates so indexing never produces NaNs
            for k in range(len(raw_pts), self.k_space):
                self.pt_xy[i, k] = self.pt_xy[i, 0]
        self.pt_abs_u = np.abs(self.pt_u)
        self.pt_abs_v = np.abs(self.pt_v)
        self.pt_clear = (1.0 - np.maximum(self.pt_abs_u, self.pt_abs_v)).astype(np.float32)
        if "wpHops" in row:
            self.wp_hops = np.asarray(row["wpHops"], dtype=np.float32)
        else:
            self.wp_hops = (self.hops * 3.0).astype(np.float32)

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
        if mode not in ("hunt","sector") or agents not in ((2,) if mode=="hunt" else (1,2,3)):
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
                                      "switches","newTasks","hazardExposure"),0.)
        if mode=="hunt":
            self.metrics.update(lockBlocked=0.,detour=0.)
        else:
            self.metrics.update(cmdHold=0.,cmdPush=0.,cmdConverge=0.,cmdOverwatch=0.,ordReports=0.,overwatchCross=0.)
        # Hunt squads usually spawn co-located in the same room (matching Probe/campaign);
        # sector elites anchor around the defended sector core with 2 ordinary garrison troopers.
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
        self.radius = np.full(batch*agents, 3, int) if mode=="sector" else r.integers(2,5,size=batch*agents)
        # Ordinary garrison troopers (rule-driven, radio uplink + elite tactical directives).
        self.ord_n = 2 if mode=="sector" else 0
        if self.ord_n:
            ord_near = np.argsort(r.random(d.shape) + np.where(d<=1, 0, 2), axis=1)[:,:self.ord_n]
            self.ord_at = ord_near.copy()
            self.ord_seg = ord_near.copy()
            self.ord_goal = np.full((batch, self.ord_n), -1, int)
            self.ord_until = np.zeros((batch, self.ord_n))
            self.ord_travel = np.zeros((batch, self.ord_n))
            self.ord_stall = np.zeros((batch, self.ord_n))
            self.ord_report_at = np.full((batch, self.ord_n), -np.inf)
            self.ord_speed = (c["signedSpeed"]["mean"] if inertia else c["positiveSpeed"]["median"]) * r.uniform(.82, 1.05, size=(batch, self.ord_n))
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
        if self.ord_n:
            for k in range(self.ord_n):
                for s_idx in range(agents):
                    self.peer[self.episodes*agents + s_idx, self.ord_at[:,k]] = 0.0
        self.maximum = c["maximum"]["median"]
        self.vitality = r.uniform(c["vitality"]["p10"],self.maximum,len(self.rows))
        self.oxygen = c["oxygen"]["median"]
        # Dynamic hazards (water, fire, breach/pressure, decaying combat heat) & personal role/ammo state.
        self.water = np.zeros((batch, n))
        self.fire = np.zeros((batch, n))
        self.breach_haz = np.zeros((batch, n))
        self.heat = np.zeros((batch, n))
        haz_rng = np.random.default_rng([seed, 2026])
        has_haz = haz_rng.random(batch) < 0.55
        for b_idx in np.flatnonzero(has_haz):
            k_rooms = int(haz_rng.integers(1, min(3, max(2, n // 4)) + 1))
            picks = haz_rng.choice(n, size=min(k_rooms, n), replace=False)
            for rm in picks:
                if rm == self.core[b_idx] and haz_rng.random() < 0.7:
                    continue
                kind = int(haz_rng.integers(3))
                val = float(haz_rng.uniform(0.55, 1.0))
                if kind == 0:
                    self.water[b_idx, rm] = val
                elif kind == 1:
                    self.fire[b_idx, rm] = val
                else:
                    self.breach_haz[b_idx, rm] = val
        self.ammo = r.uniform(0.60, 1.0, len(self.rows))
        self.is_sniper = (r.random(len(self.rows)) < (0.20 if mode == "sector" else 0.15)).astype(float)
        self.is_heavy = np.where(self.is_sniper > 0, 0.0, (r.random(len(self.rows)) < 0.30).astype(float))
        self.water_safe = (r.random(len(self.rows)) < (0.35 if mode == "sector" else 0.55)).astype(float)
        if self.ord_n:
            self.ord_is_sniper = np.array([k == 0 for k in range(self.ord_n)], bool)
            self.ord_watch = np.full((batch, self.ord_n), -1, int)
            self.ord_mode = np.zeros((batch, self.ord_n), int)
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
        # Ordinary garrison radio uplink: ordinary troopers spot/hear intruders and radio the elite.
        ord_alert = np.zeros(len(self.rows), bool)
        if self.ord_n:
            ord_d = m.hops[self.ord_at, self.prey[:,None]]
            ord_see = (ord_d == 0)
            ord_hear = (ord_d == 1) & (r.random((self.b, self.ord_n)) < np.where(prey_active[:,None], 0.30, 0.05))
            ord_hit = (ord_see | ord_hear) & (now - self.ord_report_at >= 1.25)
            self.ord_report_at = np.where(ord_hit, now, self.ord_report_at)
            ep_rep = ord_hit.any(1)
            self.metrics["ordReports"] += float((ep_rep & self.live).sum())
            ord_alert = ep_rep[ep] & m.legal[self.at, prey_room]
            heard |= ord_alert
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
        conf_new = (dist <= 2) | ord_alert | (u[1] < 0.65)
        self.confirmed = np.where(new_clue, conf_new, np.where(same_clue, self.confirmed | conf_new, self.confirmed & alive_clue))
        # Covered if a teammate or ordinary trooper is already at/adjacent to the clue or targeting it.
        if self.ord_n:
            clue_ep = np.maximum(0, self.clue)
            ord_at_ep = self.ord_at[ep]
            ord_goal_ep = self.ord_goal[ep]
            ord_near = ((ord_goal_ep == self.clue[:,None]) | (m.hops[ord_at_ep, clue_ep[:,None]] <= 1)).any(1)
            self.covered = alive_clue & (ord_near | (u[2] < 0.02))
        elif self.a == 2:
            mate = self.rows ^ 1
            mate_near = (self.goal[mate] == self.clue) | (m.hops[self.at[mate], np.maximum(0, self.clue)] <= 1)
            self.covered = alive_clue & (mate_near | (u[2] < 0.02))
        else:
            self.covered = alive_clue & (u[2] < self.cal["covered"])

    def cmd_features(self, action):
        """12 local features for sector-command/2, matching C# GuardNeuralBrain."""
        m, now = self.map, self.t * DT
        feat = np.zeros((len(self.rows), 12), dtype=np.float32)
        if not self.ord_n:
            return feat
        ep = self.rows // self.a
        idle = self.ord_goal < 0  # [B, ord_n]
        idle_cnt = idle.sum(1)    # [B]
        has_idle = idle_cnt > 0
        target = np.where(self.clue >= 0, self.clue, action)  # [B*A]
        d_goal = m.hops[self.ord_at[ep], target[:,None]]      # [B*A, ord_n]
        d_home = m.hops[self.ord_at[ep], self.home[:,None]]   # [B*A, ord_n]
        idle_row = idle[ep]
        best_goal = np.where(idle_row, d_goal, 99).min(1)
        best_home = np.where(idle_row, d_home, 99).min(1)
        feat[:,0] = has_idle[ep]
        feat[:,1] = np.minimum(1.0, idle_cnt[ep] / 4.0)
        feat[:,2] = np.where((best_goal > 0) & (best_goal < 99), 1.0 / np.maximum(1, best_goal), np.where(best_goal == 0, 1.0, 0.0))
        feat[:,3] = np.where(best_home < 99, 1.0 / (1.0 + best_home), 0.0)
        feat[:,4] = (self.clue >= 0)
        feat[:,5] = self.confirmed
        feat[:,6] = np.minimum(1.0, m.hops[self.at, self.home] / 4.0)
        feat[:,7] = ((now - self.ord_report_at) < 4.0).any(1)[ep]
        feat[:,8] = (idle[:, 0] if self.ord_n else np.zeros(self.b, bool))[ep]
        feat[:,9] = np.maximum(np.maximum(self.water[ep, target], self.fire[ep, target]), self.breach_haz[ep, target])
        feat[:,10] = np.clip(1.0 - np.minimum(self.ammo, self.vitality / self.maximum), 0.0, 1.0)
        feat[:,11] = self.heat[ep, target]
        return feat

    def observe(self):
        m, now, rows = self.map, self.t*DT, self.rows
        ep = rows // self.a
        goal, at = self.goal, self.at
        final = self.final_left > 0
        keep = (goal>=0) | final
        legal = m.legal[at]
        x = np.zeros((len(rows),m.n,18))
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
        x[:,:,14] = self.water[ep]
        x[:,:,15] = self.fire[ep]
        x[:,:,16] = self.breach_haz[ep]
        x[:,:,17] = self.heat[ep]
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
        extra = np.ones((len(rows),13))
        extra[:,0] = np.clip(self.vitality/self.maximum,0,1)
        extra[:,2] = np.clip(self.oxygen/100,0,1)
        extra[:,4] = legal.sum(1)/64
        extra[:,5] = fresh.any(1)
        extra[:,6] = np.clip(self.ammo,0,1)
        extra[:,7] = self.is_sniper
        extra[:,8] = self.is_heavy
        extra[:,9] = 0.0
        extra[:,10] = 0.0
        extra[:,11] = ((self.is_sniper < 0.5) & (self.is_heavy < 0.5)).astype(float)
        extra[:,12] = self.water_safe
        # During final in-room lease, all new targets are masked (only keep is legal, matching GuardNeuralBrain).
        mask = legal & (x[:,:,9]==0) & ~final[:,None]
        if self.mode=="hunt":
            # Do not reassign a recently failed goal while a fresh choice exists.
            allowed = mask & (self.retry<=self.t)
            mask = np.where(allowed.any(1,keepdims=True),allowed,mask)
        else:
            # Wave 1 Outpost Elite: stay within 3-hop sector (+1 hop on confirmed clue).
            d_home = m.hops[self.home]
            in_sector = d_home <= self.radius[:,None]
            clue_ok = (x[:,:,10] == 1) & self.confirmed[:,None] & (d_home <= self.radius[:,None] + 1)
            allowed = mask & (in_sector | clue_ok)
            mask = np.where(allowed.any(1,keepdims=True), allowed, mask)
        return x,s,extra,mask

    def view(self, obs, i):
        x,s,e,mask = obs
        m = self.map
        legal = np.flatnonzero(m.legal[self.at[i]])
        return dict(ids=m.ids, links=m.links, at=int(self.at[i]),
                    goal=None if self.goal[i]<0 else int(self.goal[i]), x=x[i].tolist(),
                    scene=s[i].tolist(), extra=e[i].tolist(), legal=[m.ids[j] for j in legal],
                    mask=mask[i,legal].tolist(), vitality=float(self.vitality[i]),
                    maximum=self.maximum, oxygen=self.oxygen,
                    ammoRatio=float(self.ammo[i]), isSniper=float(self.is_sniper[i]),
                    isHeavy=float(self.is_heavy[i]), isGrenadier=0.0, isMedic=0.0,
                    isAssault=float(1.0 if self.is_sniper[i] < 0.5 and self.is_heavy[i] < 0.5 else 0.0),
                    waterSafe=float(self.water_safe[i]))

    def _opponent(self, start):
        m,r,p = self.map, self.rng, self.prey
        u = r.random((3,self.b))
        noise = r.random((self.b,m.n))
        threat = m.hops[start].min(1)
        if self.mode=="sector":
            # Realistic CQB attacker mix (matches Probe/players):
            # 0: direct assault toward core, 1: skirmish/hold 1-2 hops out, 2: flank perimeter 2-3 hops out, 3: cautious probe
            d_core = m.hops[self.core]
            target_ring = np.where(self.style==0, 0, np.where(self.style==1, 1, np.where(self.style==2, 2, 1)))[:,None]
            score = noise - np.abs(d_core - target_ring) * (u[0,:,None] < .80)
            # Attacker pauses to hold angles once inside its skirmish ring, so passive core-camping times out.
            at_ring = (d_core[self.episodes, p] == target_ring[:,0])
            pause = (at_ring & (u[1] < .75)) | (u[1] < .20)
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

    def _step_ordinary(self, action, cmd, active, now):
        """Dispatch idle ordinary troopers from elite directive and advance them physically."""
        m, r = self.map, self.rng
        # Primary elite's directive drives squad dispatch per episode (indices 0, a, 2a, ...).
        lead = np.arange(self.b) * self.a
        if cmd is None:
            # Rule fallback (used by handwritten/untrained baselines): HoldCover unless confirmed clue -> PushProbe.
            directive = np.where((self.clue[lead] >= 0) & self.confirmed[lead], 1, 0)
        else:
            directive = cmd[lead]
        self.metrics["cmdHold"] += float(((directive == 0) & active).sum())
        self.metrics["cmdPush"] += float(((directive == 1) & active).sum())
        self.metrics["cmdConverge"] += float(((directive == 2) & active).sum())
        self.metrics["cmdOverwatch"] += float(((directive == 3) & active).sum())

        # Expire finished/timed-out ordinary orders (sniper holds overwatch perch until timeout).
        done = (self.ord_goal >= 0) & (
            ((self.ord_at == self.ord_goal) & (self.ord_watch < 0)) | (now >= self.ord_until)
        )
        self.ord_goal = np.where(done, -1, self.ord_goal)
        self.ord_watch = np.where(done, -1, self.ord_watch)

        # Target room for push/converge/overwatch: elite's clue if known, else elite's chosen destination.
        clue_room = self.clue[lead]
        act_room = action[lead]
        target = np.where(clue_room >= 0, clue_room, act_room)

        def pick_overwatch(b_idx, tgt, cur):
            d_t = m.hops[tgt]
            haz = np.maximum(np.maximum(self.water[b_idx], self.fire[b_idx]), self.breach_haz[b_idx])
            best, best_key = -1, None
            for j in range(m.n):
                if not (1 <= d_t[j] <= 2 and m.wide[j]):
                    continue
                key = (haz[j] > 0.25, m.hops[cur, j], d_t[j], -m.widths[j])
                if best_key is None or key < best_key:
                    best, best_key = j, key
            return best

        def pick_dry_choke(b_idx, tgt, cur):
            d_t = m.hops[tgt]
            haz = np.maximum(np.maximum(self.water[b_idx], self.fire[b_idx]), self.breach_haz[b_idx])
            cands = [j for j in range(m.n) if 1 <= d_t[j] <= 2 and haz[j] < 0.25]
            if not cands:
                return int(self.core[b_idx])
            return min(cands, key=lambda j: (d_t[j], m.hops[cur, j]))

        # Dispatch idle ordinary troopers from 4 tactical directives.
        for b_idx in np.flatnonzero(active):
            d = int(directive[b_idx])
            idle_slots = np.flatnonzero(self.ord_goal[b_idx] < 0)
            if len(idle_slots) == 0:
                continue
            if d == 0:
                # HoldCover: move nearest idle trooper not already at core back to core choke room.
                away = [k for k in idle_slots if self.ord_at[b_idx, k] != self.core[b_idx]]
                if away:
                    k = min(away, key=lambda j: m.hops[self.ord_at[b_idx, j], self.core[b_idx]])
                    self.ord_goal[b_idx, k] = self.core[b_idx]
                    self.ord_watch[b_idx, k] = -1
                    self.ord_mode[b_idx, k] = 0
                    self.ord_until[b_idx, k] = now + 10.0
            elif d == 1:
                # PushProbe (stealth flank): prefer non-sniper assault to flank/probe alternate route.
                if clue_room[b_idx] >= 0:
                    tgt = int(clue_room[b_idx])
                else:
                    d_c = m.hops[self.core[b_idx]]
                    cands = [j for j in range(m.n) if 1 <= d_c[j] <= 2 and j != int(act_room[b_idx])]
                    tgt = min(cands, key=lambda j: self.peer[lead[b_idx], j]) if cands else int(act_room[b_idx])
                k = min(idle_slots, key=lambda j: (self.ord_is_sniper[j], m.hops[self.ord_at[b_idx, j], tgt]))
                if self.ord_at[b_idx, k] != tgt:
                    self.ord_goal[b_idx, k] = tgt
                    self.ord_watch[b_idx, k] = -1
                    self.ord_mode[b_idx, k] = 1
                    self.ord_until[b_idx, k] = now + 10.0
            elif d == 2:
                # Converge (breach): assault pushes target; sniper automatically takes 1-2 hop wide overwatch perch.
                tgt = int(target[b_idx])
                for k in idle_slots[:2]:
                    if self.ord_is_sniper[k]:
                        perch = pick_overwatch(b_idx, tgt, int(self.ord_at[b_idx, k]))
                        goal_k = perch if perch >= 0 else tgt
                        self.ord_goal[b_idx, k] = goal_k
                        self.ord_watch[b_idx, k] = tgt if perch >= 0 else -1
                        self.ord_mode[b_idx, k] = 2
                        self.ord_until[b_idx, k] = now + 10.0
                    elif self.ord_at[b_idx, k] != tgt:
                        self.ord_goal[b_idx, k] = tgt
                        self.ord_watch[b_idx, k] = -1
                        self.ord_mode[b_idx, k] = 2
                        self.ord_until[b_idx, k] = now + 10.0
            else:
                # OverwatchRegroup (directive 3): sniper locks wide dry perch, assault holds safe dry choke.
                tgt = int(target[b_idx])
                for k in idle_slots[:2]:
                    if self.ord_is_sniper[k]:
                        perch = pick_overwatch(b_idx, tgt, int(self.ord_at[b_idx, k]))
                        goal_k = perch if perch >= 0 else pick_dry_choke(b_idx, tgt, int(self.ord_at[b_idx, k]))
                        self.ord_goal[b_idx, k] = goal_k
                        self.ord_watch[b_idx, k] = tgt
                        self.ord_mode[b_idx, k] = 3
                        self.ord_until[b_idx, k] = now + 10.0
                    else:
                        choke = pick_dry_choke(b_idx, tgt, int(self.ord_at[b_idx, k]))
                        self.ord_goal[b_idx, k] = choke
                        self.ord_watch[b_idx, k] = -1
                        self.ord_mode[b_idx, k] = 3
                        self.ord_until[b_idx, k] = now + 8.0

        # Physical movement of ordinary troopers + radio ReportPatrol uplink to all elites in episode.
        has_goal = self.ord_goal >= 0
        nxt = np.where(has_goal, m.next[self.ord_at, np.maximum(0, self.ord_goal)], self.ord_at)
        stalled = self.ord_stall > 0
        self.ord_stall = np.maximum(0.0, self.ord_stall - DT)
        v = r.random((self.b, self.ord_n))
        budget = self.ord_speed * DT * (0.75 + 0.50 * v) * has_goal * (~stalled)
        same = self.ord_seg == nxt
        prog = np.where(same, self.ord_travel, -self.ord_travel) + budget
        self.ord_seg = np.where(~has_goal, self.ord_at, np.where(prog < 0, self.ord_seg, nxt))
        self.ord_travel = np.where(~has_goal, 0.0, np.abs(prog))
        arr = has_goal & (self.ord_travel >= m.cost[self.ord_at, self.ord_seg])
        vert = arr & m.vertical[self.ord_at, self.ord_seg]
        self.ord_at = np.where(arr, self.ord_seg, self.ord_at)
        self.ord_travel[arr] = 0.0
        if self.inertia:
            self.ord_stall = np.where(vert, np.maximum(self.ord_stall, 1.00),
                             np.where(arr, np.maximum(self.ord_stall, 0.50), self.ord_stall))
        # Broadcast ordinary positions & assigned target claims to elites (~1 Hz or on arrival/dispatch).
        send = (r.random((self.b, self.ord_n)) < 1 - np.exp(-DT * self.cal["peerHz"])) | arr | has_goal
        end = (self.t + 1) * DT
        for k in range(self.ord_n):
            idx = self.episodes[send[:, k]]
            if len(idx) == 0:
                continue
            g_idx = self.episodes[send[:, k] & (self.ord_goal[:, k] >= 0)]
            for s_idx in range(self.a):
                self.peer[idx * self.a + s_idx, self.ord_at[idx, k]] = end
                if len(g_idx):
                    self.claim[g_idx * self.a + s_idx, self.ord_goal[g_idx, k]] = end

    def step(self, action, cmd=None):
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
        else:
            reserved = (self.t*DT-self.claim[rows,action] < 5).reshape(start.shape)
        self._radio(action,start)
        now = self.t*DT
        if self.ord_n:
            self._step_ordinary(action, cmd, active, now)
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
        ep = rows // self.a
        cur_water = self.water[ep, old]
        cur_fire = self.fire[ep, old]
        cur_breach = self.breach_haz[ep, old]
        haz_slow = np.where((cur_fire > 0.25) | (cur_breach > 0.25), 0.70,
                   np.where((cur_water > 0.25) & (self.water_safe < 0.5), 0.62, 1.0))
        budget = self.speed*DT*(.75+.50*v) * haz_slow * (~self.blocked) * (~stalled) * (~in_final)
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
        if self.pairs:
            for i,j in self.pairs:
                d = m.hops[pos[:,i],pos[:,j]]
                same_room += (d==0)
                same_goal += (goals[:,i]==goals[:,j])
                separation += d
                cross |= nearby[:,i] & nearby[:,j] & (d>0)
            same_room /= len(self.pairs)
            same_goal /= len(self.pairs)
            separation /= len(self.pairs)
        elif self.ord_n:
            # Single-elite squad: measure spacing & flanking crossfire against ordinary garrison troopers.
            for k in range(self.ord_n):
                d = m.hops[pos[:,0], self.ord_at[:,k]]
                same_room += (d == 0)
                same_goal += (goals[:,0] == self.ord_goal[:,k])
                separation += d
            same_room /= self.ord_n
            same_goal /= self.ord_n
            separation /= self.ord_n
        hit = contact.any(1)
        # Update combat heat (decays over 8s; spikes on live contact) & personal ammo/vitality under hazards.
        self.heat = np.maximum(0.0, self.heat - DT / 8.0)
        ep_all = rows // self.a
        pos_water = self.water[ep_all, self.at]
        pos_fire = self.fire[ep_all, self.at]
        pos_breach = self.breach_haz[ep_all, self.at]
        haz_harm = np.maximum(np.maximum(pos_fire, pos_breach), pos_water * (1.0 - self.water_safe))
        self.vitality = np.clip(self.vitality - 3.5 * haz_harm * DT * 4.0, 0.1 * self.maximum, self.maximum)
        in_contact = contact.flatten()
        self.ammo = np.clip(np.where(in_contact, self.ammo - 0.030, self.ammo + 0.012), 0.05, 1.0)
        water_flank = ((pos_water > 0.25) & (self.water_safe >= 0.5) & (m.hops[self.at, prey[ep_all]] <= 2)).reshape(pos.shape)
        self.metrics["hazardExposure"] += float(haz_harm.reshape(pos.shape)[active].mean(1).sum())
        ammo_eff = np.where(self.ammo < 0.25, 0.60, 1.0).reshape(pos.shape)
        role_eff = np.where(self.is_heavy >= 0.5, 1.20, 1.0).reshape(pos.shape)
        sniper_mask = (self.is_sniper >= 0.5).reshape(pos.shape)
        d_prey = m.hops[pos, prey[:, None]]
        sniper_perch = sniper_mask & (d_prey >= 1) & (d_prey <= 2) & m.wide[pos] & (haz_harm.reshape(pos.shape) < 0.25)
        spill = np.maximum(0,m.hops[self.home,self.at]-self.radius).reshape(self.b,self.a)
        if self.mode=="hunt":
            # Native games take ~3-5s after co-location to finish combat (faster with 2-hunter pinch/crossfire).
            for b_i in np.flatnonzero(hit & active):
                self.heat[b_i, prey[b_i]] = 1.0
            if self.inertia:
                rate = (contact * ammo_eff * role_eff).sum(1) * DT + 0.5 * cross * DT + 0.35 * sniper_perch.any(1) * hit * DT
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
            reward -= scale*(.11*haz_harm.reshape(pos.shape) + .05*(self.ammo.reshape(pos.shape) < 0.25)*contact)
            reward += scale*(.05*water_flank + .08*sniper_perch*hit[:,None])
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
            # Wave 1 Outpost CQB: N6-N7 elite(s) + sniper/assault garrison repel intruder via crossfire, overwatch & hazard avoidance.
            ord_contact = (self.ord_at == prey[:,None]) if self.ord_n else np.zeros((self.b, 1), bool)
            ord_nearby = (m.hops[self.ord_at, prey[:,None]] <= 1) if self.ord_n else np.zeros((self.b, 1), bool)
            ord_hit = ord_contact.any(1)
            ord_haz = np.zeros((self.b, max(1, self.ord_n)))
            ord_overwatch = np.zeros(self.b, bool)
            if self.ord_n:
                for k in range(self.ord_n):
                    ok = self.ord_at[:, k]
                    ord_haz[:, k] = np.maximum(np.maximum(self.water[self.episodes, ok], self.fire[self.episodes, ok]), self.breach_haz[self.episodes, ok])
                    if self.ord_is_sniper[k]:
                        dk = m.hops[ok, prey]
                        ord_overwatch |= (dk >= 1) & (dk <= 2) & m.wide[ok] & (ord_haz[:, k] < 0.25)
                for i in range(self.a):
                    for k in range(self.ord_n):
                        d_eo = m.hops[pos[:,i], self.ord_at[:,k]]
                        cross |= (nearby[:,i] & ord_nearby[:,k] & (d_eo > 0) & (hit | ord_hit))
            any_hit = hit | ord_hit
            for b_i in np.flatnonzero(any_hit & active):
                self.heat[b_i, prey[b_i]] = 1.0
            ow_fire = any_hit & (ord_overwatch | sniper_perch.any(1))
            self.metrics["overwatchCross"] += float((ow_fire & active).sum())
            rate = (contact * ammo_eff * role_eff).sum(1)*DT + 0.65*ord_contact.sum(1)*DT + 0.70*cross*DT + 0.55*ow_fire*DT
            self.engage = np.where(any_hit, self.engage + rate, np.maximum(0.0, self.engage - 0.25*DT))
            # Uncontested core breach counts up; defender presence in core contests it.
            core_defended = (pos == self.core[:,None]).any(1) | ((self.ord_at == self.core[:,None]).any(1) if self.ord_n else False)
            uncontested = (prey == self.core) & ~core_defended
            self.breach = np.where(uncontested, self.breach + 1, np.maximum(0, self.breach - 1))
            won = self.engage >= 4.0
            lost = (self.breach >= int(5.0 / DT)) & ~won
            crowd = ~(any_hit | cross)
            ord_haz_pen = ord_haz.mean(1) if self.ord_n else 0.0
            team = ((3.+1.5*(1-self.t/HORIZON))*won - 2.0*lost
                    + scale*(.25*any_hit + .40*cross + .22*ow_fire - .06*uncontested - .09*crowd*same_room - .05*crowd*same_goal - .09*ord_haz_pen))
            reward = team[:,None] + scale*.30*contact + .40*contact*won[:,None] - scale*.12*spill
            reward -= scale*(.11*haz_harm.reshape(pos.shape) + .06*(self.ammo.reshape(pos.shape) < 0.25)*contact)
            reward += scale*(.05*water_flank + .08*sniper_perch*any_hit[:,None])
            reward -= scale*.12*(reserved & crowd[:,None])
            churn = mid_switch & ~was_blocked & ~((action == self.clue) & self.confirmed)
            reward -= .035*churn.reshape(pos.shape)
            hit = any_hit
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
