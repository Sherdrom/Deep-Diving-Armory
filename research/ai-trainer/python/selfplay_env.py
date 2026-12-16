"""5v5 Combined-Arms Symmetric Self-Play Simulator (patrol-graph/3 + sector-command/2).

Team 0 (Defenders, 5 roles): Leader (Sector GNN + 4-action CommandHead), Sniper, Heavy, Grenadier, Soldier.
Team 1 (Attackers, 5 roles): Leader + Grenadier (Hunter GNN or 4 Human-Like Archetypes), Sniper, Heavy, Soldier.
"""
import json
from pathlib import Path
import numpy as np

from sim_env import DATA, Layout, library

DT = 0.5
SUBSTEPS = 3
DECISION_DT = DT * SUBSTEPS  # 1.5s neural decision cadence matching sim_env.py & GuardDutyController.cs
HORIZON = int(120 / DT)      # 240 substeps = 80 neural decisions = 120s matching ArenaProbe maxFrames=7200
HUMAN_ARCHETYPES = ("rush_breach", "stealth_flank", "grenade_siege", "sniper_poke")
# Role slot indices: 0=Leader, 1=Sniper, 2=Heavy, 3=Grenadier, 4=Soldier
ROLE_NAMES = ("Leader", "Sniper", "Heavy", "Grenadier", "Soldier")


def load_arena_cal():
    p = DATA / "arena_calibration.json"
    if p.is_file():
        return json.loads(p.read_bytes())
    return dict(roles={
        "Assault": dict(hopsPerSec=0.12, hpDrainPerEngSec=0.05, ammoBurnPerEngSec=0.015),
        "Sniper": dict(hopsPerSec=0.09, hpDrainPerEngSec=0.05, ammoBurnPerEngSec=0.012),
        "Heavy": dict(hopsPerSec=0.10, hpDrainPerEngSec=0.04, ammoBurnPerEngSec=0.015),
        "Grenadier": dict(hopsPerSec=0.13, hpDrainPerEngSec=0.05, ammoBurnPerEngSec=0.025),
    })


class Arena5v5:
    """Vectorized 5v5 combined-arms simulator for defender vs attacker co-evolution."""

    def __init__(self, layout: Layout, batch: int, seed: int, atk_archetype: str = "neural"):
        self.map = layout
        self.b = batch
        self.atk_archetype = atk_archetype
        self.rng = r = np.random.default_rng(seed)
        self.cal = json.loads((DATA / "calibration.json").read_bytes())
        self.acal = load_arena_cal()
        n = layout.n
        self.n = n
        self.ep = np.arange(batch)
        self.t = 0
        self.live = np.ones(batch, bool)
        self.winner = np.zeros(batch, int)  # 0=timeout, 1=team0, -1=team1
        self.steps = np.zeros(batch, int)

        # Spawn Team0 at core, Team1 at a distant entry room (>= 2 hops).
        self.core = r.integers(n, size=batch)
        d_core = layout.hops[self.core]
        far_cut = np.minimum(d_core.max(1), max(2, min(5, n // 5)))
        self.entry = (r.random(d_core.shape) + (d_core >= far_cut[:, None]) * 2.0).argmax(1)

        # Per-team 5-unit state: shape [B, 5]
        self.at = np.zeros((2, batch, 5), int)
        self.at[0] = self.core[:, None]
        self.at[1] = self.entry[:, None]
        self.seg = self.at.copy()
        self.goal = np.full((2, batch, 5), -1, int)
        self.watch = np.full((2, batch, 5), -1, int)
        self.until = np.zeros((2, batch, 5))
        self.travel = np.zeros((2, batch, 5))
        self.stall = np.zeros((2, batch, 5))

        # Durability, firepower, movement calibrated by role (driven by arena_calibration.json)
        roles_cal = self.acal.get("roles", {})
        ref_hop = max(0.05, float(roles_cal.get("Assault", {}).get("hopsPerSec", 0.12)))
        def _rel_spd(name, default):
            v = float(roles_cal.get(name, {}).get("hopsPerSec", ref_hop * default))
            return float(np.clip(v / ref_hop, 0.65, 1.25))
        def _ammo_burn(name, default):
            v = float(roles_cal.get(name, {}).get("ammoBurnPerEngSec", default))
            return float(np.clip(v * DT, 0.004, 0.04))

        role_hp = np.array([1.20, 0.90, 1.45, 1.05, 1.00])     # Leader, Sniper, Heavy, Grenadier, Soldier
        role_dps = np.array([1.10, 0.95, 1.15, 1.20, 0.95])
        role_spd = np.array([
            1.00,
            _rel_spd("Sniper", 0.85),
            _rel_spd("Heavy", 0.85),
            _rel_spd("Grenadier", 1.08),
            1.00,
        ])
        self.ammo_burn = np.array([
            _ammo_burn("Assault", 0.015),
            _ammo_burn("Sniper", 0.012),
            _ammo_burn("Heavy", 0.015),
            _ammo_burn("Grenadier", 0.026),
            _ammo_burn("Assault", 0.015),
        ])
        self.max_hp = np.broadcast_to(role_hp, (2, batch, 5)).copy()
        self.hp = self.max_hp.copy()
        self.dps = np.broadcast_to(role_dps, (2, batch, 5)).copy()
        base_spd = self.cal["signedSpeed"]["mean"]
        self.speed = base_spd * role_spd[None, None, :] * r.uniform(0.88, 1.12, (2, batch, 5))
        self.ammo = np.ones((2, batch, 5))
        self.water_safe = np.zeros((2, batch, 5))
        self.water_safe[:, :, 0] = (r.random((2, batch)) < 0.45).astype(float)
        self.water_safe[:, :, 2] = (r.random((2, batch)) < 0.55).astype(float)
        self.alive = np.ones((2, batch, 5), bool)

        # Dynamic hazards [B, N]
        self.water = np.zeros((batch, n))
        self.fire = np.zeros((batch, n))
        self.breach = np.zeros((batch, n))
        self.heat = np.zeros((batch, n))
        has_haz = r.random(batch) < 0.50
        for b_i in np.flatnonzero(has_haz):
            k = int(r.integers(1, min(3, max(2, n // 5)) + 1))
            for rm in r.choice(n, size=min(k, n), replace=False):
                if rm in (self.core[b_i], self.entry[b_i]) and r.random() < 0.65:
                    continue
                kind = int(r.integers(3))
                val = float(r.uniform(0.55, 1.0))
                if kind == 0:
                    self.water[b_i, rm] = val
                elif kind == 1:
                    self.fire[b_i, rm] = val
                else:
                    self.breach[b_i, rm] = val

        # Locked doors (25% of episodes have 1 locked edge)
        self.locked = np.full((batch, 2), -1, int)
        has_lock = r.random(batch) < 0.25
        if has_lock.any() and len(layout.passages) > 0:
            self.locked[has_lock] = layout.passages[r.integers(len(layout.passages), size=int(has_lock.sum()))]

        # Neural memory tables for Team0 Leader [B, N] and Team1 2 Hunters [2*B, N]
        self.own0 = np.full((batch, n), -np.inf)
        self.peer0 = np.full((batch, n), -np.inf)
        self.claim0 = np.full((batch, n), -np.inf)
        self.own0[self.ep, self.core] = 0.0
        self.peer0[self.ep, self.core] = 0.0

        self.own1 = np.full((2 * batch, n), -np.inf)
        self.peer1 = np.full((2 * batch, n), -np.inf)
        self.claim1 = np.full((2 * batch, n), -np.inf)
        rows1 = np.arange(2 * batch)
        self.own1[rows1, self.entry[rows1 // 2]] = 0.0
        self.peer1[rows1, self.entry[rows1 // 2]] = 0.0

        # Clues per team [B]
        self.clue = np.full((2, batch), -1, int)
        self.clue_at = np.full((2, batch), -np.inf)
        self.clue_since = np.full((2, batch), -np.inf)
        self.confirmed = np.zeros((2, batch), bool)
        self.ord_report_at = np.full((2, batch), -np.inf)

        # Neural task tracking
        self.issued0 = np.zeros(batch)
        self.deadline0 = np.zeros(batch)
        self.last_gap0 = np.zeros(batch)
        self.blocked0 = np.zeros(batch, bool)

        self.issued1 = np.zeros(2 * batch)
        self.deadline1 = np.zeros(2 * batch)
        self.last_gap1 = np.zeros(2 * batch)
        self.blocked1 = np.zeros(2 * batch, bool)

        self.metrics = dict(
            defWins=0, atkWins=0, timeouts=0,
            defAlive=0.0, atkAlive=0.0,
            cmdHold=0, cmdPush=0, cmdConverge=0, cmdOverwatch=0,
            owCross0=0.0, owCross1=0.0, haz0=0.0, haz1=0.0,
            flank0=0.0, flank1=0.0,
        )
        self._sense_both()

    def _sense_both(self):
        m, r, now = self.map, self.rng, self.t * DT
        for side in (0, 1):
            opp = 1 - side
            stealth = (opp == 1 and self.atk_archetype == "stealth_flank")
            # Minimum hop distance from any living unit on `side` to any living enemy on `opp`
            best_d = np.full(self.b, 99, int)
            best_room = np.full(self.b, -1, int)
            for u in range(5):
                u_alive = self.alive[side, :, u]
                for v in range(5):
                    v_alive = self.alive[opp, :, v]
                    both = u_alive & v_alive
                    d = np.where(both, m.hops[self.at[side, :, u], self.at[opp, :, v]], 99)
                    better = d < best_d
                    best_d = np.where(better, d, best_d)
                    best_room = np.where(better, self.at[opp, :, v], best_room)
            p_hear = np.where(best_d == 0, 1.0,
                     np.where(best_d == 1, 0.22 if stealth else 0.48,
                     np.where(best_d == 2, 0.04 if stealth else 0.14, 0.0)))
            heard = (r.random(self.b) < p_hear) & (best_room >= 0)
            same = heard & (self.clue[side] == best_room) & ((now - self.clue_at[side]) < 4.0)
            fresh_new = heard & ~same
            self.clue[side] = np.where(heard, best_room, self.clue[side])
            self.clue_at[side] = np.where(heard, now, self.clue_at[side])
            self.clue_since[side] = np.where(fresh_new, now, self.clue_since[side])
            alive_clue = (self.clue[side] >= 0) & ((now - self.clue_at[side]) < 4.0)
            self.clue[side] = np.where(alive_clue, self.clue[side], -1)
            conf_now = (best_d == 0) | ((best_d == 1) & (r.random(self.b) < 0.55))
            self.confirmed[side] = np.where(fresh_new, conf_now,
                                   np.where(same, self.confirmed[side] | conf_now, self.confirmed[side] & alive_clue))
            if side == 0:
                self.ord_report_at[0] = np.where(heard & (best_d <= 1), now, self.ord_report_at[0])

    def _build_obs(self, side: int):
        m, now = self.map, self.t * DT
        if side == 0:
            rows = self.ep
            ep_idx = self.ep
            at = self.at[0, :, 0]
            goal = self.goal[0, :, 0]
            own, peer, claim = self.own0, self.peer0, self.claim0
            issued, deadline, last_gap, blocked = self.issued0, self.deadline0, self.last_gap0, self.blocked0
            hp = self.hp[0, :, 0] / self.max_hp[0, :, 0]
            ammo = self.ammo[0, :, 0]
            is_sniper = np.zeros(self.b)
            is_heavy = np.zeros(self.b)
            water_safe = self.water_safe[0, :, 0]
            sector_mode = True
        else:
            # 2 Attacker Hunters: slot 0 (Leader) and slot 3 (Grenadier)
            rows = np.arange(2 * self.b)
            ep_idx = rows // 2
            slot_idx = np.where(rows % 2 == 0, 0, 3)
            at = self.at[1, ep_idx, slot_idx]
            goal = self.goal[1, ep_idx, slot_idx]
            own, peer, claim = self.own1, self.peer1, self.claim1
            issued, deadline, last_gap, blocked = self.issued1, self.deadline1, self.last_gap1, self.blocked1
            hp = self.hp[1, ep_idx, slot_idx] / self.max_hp[1, ep_idx, slot_idx]
            ammo = self.ammo[1, ep_idx, slot_idx]
            is_sniper = np.zeros(len(rows))
            is_heavy = (slot_idx == 3).astype(float)
            water_safe = self.water_safe[1, ep_idx, slot_idx]
            sector_mode = False

        B = len(rows)
        legal = m.legal[at]
        clue = self.clue[side, ep_idx]
        clue_ok = (clue >= 0) & legal[rows, np.maximum(0, clue)]
        clue = np.where(clue_ok, clue, -1)
        keep = (goal >= 0) & legal[rows, np.maximum(0, goal)]

        x = np.zeros((B, self.n, 18), dtype=np.float32)
        for col, tbl, scale in ((0, own, 24.0), (2, peer, 24.0), (4, claim, 5.0)):
            x[:, :, col] = np.minimum(1.0, (now - tbl) / scale)
            x[:, :, col + 1] = np.isfinite(tbl)
        x[:, :, 6] = m.inverse[at]
        x[:, :, 7] = m.degree
        x[rows, at, 8] = 1.0
        x[rows, np.maximum(0, goal), 9] = keep
        x[rows, np.maximum(0, clue), 10] = (clue >= 0)
        x[:, :, 11:13] = m.size
        dx = m.xy[at][:, None, :] - m.xy[None, :, :]
        gaps = np.hypot(dx[:, :, 0], dx[:, :, 1])
        x[:, :, 13] = np.minimum(1.0, gaps / 1500.0)
        x[:, :, 14] = self.water[ep_idx]
        x[:, :, 15] = self.fire[ep_idx]
        x[:, :, 16] = self.breach[ep_idx]
        x[:, :, 17] = self.heat[ep_idx]

        s = np.zeros((B, 16), dtype=np.float32)
        s[:, 0] = s[:, 15] = keep
        s[:, 1] = keep * np.clip((deadline - now) / 6.0, 0.0, 1.0)
        s[:, 2] = keep * np.clip((now - issued) / 6.0, 0.0, 1.0)
        s[:, 3] = keep * x[rows, np.maximum(0, goal), 13]
        s[:, 4] = keep
        s[:, 5] = keep * np.clip((last_gap - gaps[rows, np.maximum(0, goal)]) / 375.0, -1.0, 1.0)
        s[:, 6] = keep
        s[:, 7] = keep & blocked
        s[:, 9] = min(1.0, DECISION_DT)
        s[:, 10] = (clue >= 0)
        s[:, 11] = np.where(clue >= 0, np.minimum(1.0, (now - self.clue_at[side, ep_idx]) / 4.0), 0.0)
        s[:, 12] = np.where(clue >= 0, np.minimum(1.0, now - self.clue_since[side, ep_idx]), 0.0)
        s[:, 13] = (clue >= 0) & self.confirmed[side, ep_idx]

        fresh = (x[:, :, 4] < 1.0) & (legal | (x[:, :, 8] == 1.0))
        extra = np.ones((B, 10), dtype=np.float32)
        extra[:, 0] = np.clip(hp, 0.0, 1.0)
        extra[:, 2] = 1.0
        extra[:, 4] = legal.sum(1) / 64.0
        extra[:, 5] = fresh.any(1)
        extra[:, 6] = np.clip(ammo, 0.0, 1.0)
        extra[:, 7] = is_sniper
        extra[:, 8] = is_heavy
        extra[:, 9] = water_safe

        mask = legal & (x[:, :, 9] == 0)
        if sector_mode:
            d_home = m.hops[self.core]
            in_sec = (d_home <= 3) | ((x[:, :, 10] == 1) & (s[:, 13:14] > 0.5) & (d_home <= 4))
            allowed = mask & in_sec
            mask = np.where(allowed.any(1, keepdims=True), allowed, mask)
        return x, s, extra, mask

    def observe_defender(self):
        return self._build_obs(0)

    def observe_attacker(self):
        return self._build_obs(1)

    def defender_cmd_features(self, def_action):
        m, now = self.map, self.t * DT
        feat = np.zeros((self.b, 12), dtype=np.float32)
        idle = (self.goal[0, :, 1:5] < 0) & self.alive[0, :, 1:5]  # [B, 4]
        idle_cnt = idle.sum(1)
        target = np.where(self.clue[0] >= 0, self.clue[0], def_action)
        d_goal = m.hops[self.at[0, :, 1:5], target[:, None]]
        d_home = m.hops[self.at[0, :, 1:5], self.core[:, None]]
        best_g = np.where(idle, d_goal, 99).min(1)
        best_h = np.where(idle, d_home, 99).min(1)
        feat[:, 0] = idle_cnt > 0
        feat[:, 1] = np.minimum(1.0, idle_cnt / 4.0)
        feat[:, 2] = np.where((best_g > 0) & (best_g < 99), 1.0 / np.maximum(1, best_g), np.where(best_g == 0, 1.0, 0.0))
        feat[:, 3] = np.where(best_h < 99, 1.0 / (1.0 + best_h), 0.0)
        feat[:, 4] = self.clue[0] >= 0
        feat[:, 5] = (self.clue[0] >= 0) & self.confirmed[0]
        feat[:, 6] = np.minimum(1.0, m.hops[self.at[0, :, 0], self.core] / 4.0)
        feat[:, 7] = (now - self.ord_report_at[0]) < 4.0
        feat[:, 8] = idle[:, 0]  # Sniper idle & alive
        feat[:, 9] = np.maximum(np.maximum(self.water[self.ep, target], self.fire[self.ep, target]), self.breach[self.ep, target])
        readiness = np.minimum(self.ammo[0, :, 0], self.hp[0, :, 0] / self.max_hp[0, :, 0])
        feat[:, 10] = np.clip(1.0 - readiness, 0.0, 1.0)
        feat[:, 11] = self.heat[self.ep, target]
        return feat

    def _pick_overwatch(self, b_i, tgt, cur):
        m = self.map
        d_t = m.hops[tgt]
        haz = np.maximum(np.maximum(self.water[b_i], self.fire[b_i]), self.breach[b_i])
        best, key_best = -1, None
        for j in range(self.n):
            if not (1 <= d_t[j] <= 2 and m.wide[j]):
                continue
            key = (haz[j] > 0.25, int(m.hops[cur, j]), int(d_t[j]), -float(m.widths[j]))
            if key_best is None or key < key_best:
                best, key_best = j, key
        return best

    def _pick_dry_choke(self, b_i, tgt, cur, fallback):
        m = self.map
        d_t = m.hops[tgt]
        haz = np.maximum(np.maximum(self.water[b_i], self.fire[b_i]), self.breach[b_i])
        cands = [j for j in range(self.n) if 1 <= d_t[j] <= 2 and haz[j] < 0.25]
        return min(cands, key=lambda j: (int(d_t[j]), int(m.hops[cur, j]))) if cands else int(fallback)

    def _human_attacker_goals(self, now):
        """Generate goals for 4 human-like player archetypes (rush_breach, stealth_flank, grenade_siege, sniper_poke)."""
        m = self.map
        arch = self.atk_archetype
        for b_i in np.flatnonzero(self.live):
            tgt = int(self.clue[1, b_i]) if self.clue[1, b_i] >= 0 else int(self.core[b_i])
            if arch == "rush_breach":
                # Split into 2 aggressive doors into target/core
                adj = [j for j in m.links[tgt]]
                for u in range(5):
                    if not self.alive[1, b_i, u]:
                        continue
                    if u == 1:  # Sniper takes overwatch
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    elif u in (0, 2) or not adj:
                        self.goal[1, b_i, u] = tgt
                    else:
                        # Grenadier + Soldier approach via alternate neighbor if far, then push in
                        cur = int(self.at[1, b_i, u])
                        self.goal[1, b_i, u] = tgt if m.hops[cur, tgt] <= 1 else adj[u % len(adj)]
            elif arch == "stealth_flank":
                # Quietly circle to rear of core / target defender sniper
                sniper_room = int(self.at[0, b_i, 1]) if self.alive[0, b_i, 1] else tgt
                for u in range(5):
                    if not self.alive[1, b_i, u]:
                        continue
                    if u in (0, 3):
                        self.goal[1, b_i, u] = sniper_room
                    elif u == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = tgt
            elif arch == "grenade_siege":
                # Hold 1 hop outside core & bombard with grenades before pushing
                adj = [j for j in m.links[tgt]]
                for u in range(5):
                    if not self.alive[1, b_i, u]:
                        continue
                    if u in (0, 3) and adj and self.t < int(75 / DT):
                        self.goal[1, b_i, u] = adj[u % len(adj)]
                    elif u == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = tgt
            else:  # sniper_poke
                for u in range(5):
                    if not self.alive[1, b_i, u]:
                        continue
                    if u in (0, 1):
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = self._pick_dry_choke(b_i, tgt, int(self.at[1, b_i, u]), tgt) if self.t < int(65 / DT) else tgt

    def _advance_units(self, side: int, now: float):
        m, r = self.map, self.rng
        for u in range(5):
            active = self.live & self.alive[side, :, u] & (self.goal[side, :, u] >= 0) & (self.at[side, :, u] != self.goal[side, :, u])
            old = self.at[side, :, u]
            g = np.maximum(0, self.goal[side, :, u])
            nxt = np.where(active, m.next[old, g], old)
            # Check locked edge
            la, lb = self.locked[:, 0], self.locked[:, 1]
            hit_lock = active & (((old == la) & (nxt == lb)) | ((old == lb) & (nxt == la)))
            w = self.water[self.ep, old]
            f = self.fire[self.ep, old]
            br = self.breach[self.ep, old]
            slow = np.where((f > 0.25) | (br > 0.25), 0.70,
                   np.where((w > 0.25) & (self.water_safe[side, :, u] < 0.5), 0.62, 1.0))
            stalled = self.stall[side, :, u] > 0
            self.stall[side, :, u] = np.maximum(0.0, self.stall[side, :, u] - DT)
            budget = self.speed[side, :, u] * DT * r.uniform(0.80, 1.20, self.b) * slow * active * (~stalled) * (~hit_lock)
            same = self.seg[side, :, u] == nxt
            prog = np.where(same, self.travel[side, :, u], -self.travel[side, :, u]) + budget
            self.seg[side, :, u] = np.where(~active, old, np.where(prog < 0, self.seg[side, :, u], nxt))
            self.travel[side, :, u] = np.where(~active, 0.0, np.abs(prog))
            arr = active & (self.travel[side, :, u] >= m.cost[old, self.seg[side, :, u]])
            vert = arr & m.vertical[old, self.seg[side, :, u]]
            self.at[side, :, u] = np.where(arr, self.seg[side, :, u], old)
            self.travel[side, :, u] = np.where(arr, 0.0, self.travel[side, :, u])
            self.stall[side, :, u] = np.where(vert, np.maximum(self.stall[side, :, u], 1.0),
                                     np.where(arr, np.maximum(self.stall[side, :, u], 0.5), self.stall[side, :, u]))
            if side == 0 and u == 0:
                self.blocked0 = hit_lock
            elif side == 1 and u in (0, 3):
                idx = np.arange(self.b) * 2 + (0 if u == 0 else 1)
                self.blocked1[idx] = hit_lock

    def step(self, def_action, def_cmd, atk_action=None):
        """Advance one 1.5s neural decision tick (3 x 0.5s physics/combat substeps). Returns (def_reward[B], atk_reward[2*B])."""
        m, r, now = self.map, self.rng, self.t * DT
        tick_active = self.live.copy()

        # 1. Commit Team0 Leader goal & dispatch 4 specialist ordinaries from def_cmd
        changed0 = def_action != self.goal[0, :, 0]
        self.issued0 = np.where(changed0, now, self.issued0)
        self.deadline0 = np.where(changed0 | (self.at[0, :, 0] == def_action), now + 6.0, self.deadline0)
        self.goal[0, :, 0] = np.where(self.alive[0, :, 0], def_action, -1)
        dx0 = m.xy[self.at[0, :, 0]] - m.xy[np.maximum(0, def_action)]
        self.last_gap0 = np.hypot(dx0[:, 0], dx0[:, 1])

        done0 = (self.goal[0, :, 1:5] >= 0) & (
            ((self.at[0, :, 1:5] == self.goal[0, :, 1:5]) & (self.watch[0, :, 1:5] < 0)) | (now >= self.until[0, :, 1:5])
        )
        self.goal[0, :, 1:5] = np.where(done0, -1, self.goal[0, :, 1:5])
        self.watch[0, :, 1:5] = np.where(done0, -1, self.watch[0, :, 1:5])

        if def_cmd is None:
            def_cmd = np.where((self.clue[0] >= 0) & self.confirmed[0], 2, 0)
        self.metrics["cmdHold"] += int(((def_cmd == 0) & tick_active).sum())
        self.metrics["cmdPush"] += int(((def_cmd == 1) & tick_active).sum())
        self.metrics["cmdConverge"] += int(((def_cmd == 2) & tick_active).sum())
        self.metrics["cmdOverwatch"] += int(((def_cmd == 3) & tick_active).sum())

        for b_i in np.flatnonzero(tick_active):
            if not self.alive[0, b_i, 0]:
                fb = int(self.clue[0, b_i]) if self.clue[0, b_i] >= 0 else int(self.core[b_i])
                for u in range(1, 5):
                    if self.alive[0, b_i, u] and self.goal[0, b_i, u] < 0:
                        self.goal[0, b_i, u] = fb
                        self.until[0, b_i, u] = now + 8.0
                continue
            d = int(def_cmd[b_i])
            idle = [u for u in range(1, 5) if self.alive[0, b_i, u] and self.goal[0, b_i, u] < 0]
            if not idle:
                continue
            tgt = int(self.clue[0, b_i]) if self.clue[0, b_i] >= 0 else int(def_action[b_i])
            if d == 0:
                away = [u for u in idle if self.at[0, b_i, u] != self.core[b_i]]
                if away:
                    u = min(away, key=lambda j: int(m.hops[self.at[0, b_i, j], self.core[b_i]]))
                    self.goal[0, b_i, u] = self.core[b_i]
                    self.watch[0, b_i, u] = -1
                    self.until[0, b_i, u] = now + 10.0
            elif d == 1:
                u = min(idle, key=lambda j: (j == 1, int(m.hops[self.at[0, b_i, j], tgt])))
                self.goal[0, b_i, u] = tgt
                self.watch[0, b_i, u] = -1
                self.until[0, b_i, u] = now + 10.0
            elif d == 2:
                for u in idle[:2]:
                    if u == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[0, b_i, u]))
                        self.goal[0, b_i, u] = p if p >= 0 else tgt
                        self.watch[0, b_i, u] = tgt if p >= 0 else -1
                    else:
                        self.goal[0, b_i, u] = tgt
                        self.watch[0, b_i, u] = -1
                    self.until[0, b_i, u] = now + 10.0
            else:  # 3: overwatch_regroup
                for u in idle[:2]:
                    if u == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[0, b_i, u]))
                        self.goal[0, b_i, u] = p if p >= 0 else self._pick_dry_choke(b_i, tgt, int(self.at[0, b_i, u]), self.core[b_i])
                        self.watch[0, b_i, u] = tgt
                    else:
                        self.goal[0, b_i, u] = self._pick_dry_choke(b_i, tgt, int(self.at[0, b_i, u]), self.core[b_i])
                        self.watch[0, b_i, u] = -1
                    self.until[0, b_i, u] = now + 10.0

        # 2. Commit Team1 Attacker goals (neural 2-hunter + 3 support OR human archetype)
        if self.atk_archetype == "neural" and atk_action is not None:
            a0, a3 = atk_action[0::2], atk_action[1::2]
            for slot, act_arr, off in ((0, a0, 0), (3, a3, 1)):
                idx = np.arange(self.b) * 2 + off
                ch = act_arr != self.goal[1, :, slot]
                self.issued1[idx] = np.where(ch, now, self.issued1[idx])
                self.deadline1[idx] = np.where(ch | (self.at[1, :, slot] == act_arr), now + 6.0, self.deadline1[idx])
                self.goal[1, :, slot] = np.where(self.alive[1, :, slot], act_arr, -1)
                dx1 = m.xy[self.at[1, :, slot]] - m.xy[np.maximum(0, act_arr)]
                self.last_gap1[idx] = np.hypot(dx1[:, 0], dx1[:, 1])
            for b_i in np.flatnonzero(tick_active):
                if self.clue[1, b_i] >= 0:
                    tgt = int(self.clue[1, b_i])
                elif self.alive[1, b_i, 0] and self.goal[1, b_i, 0] >= 0:
                    tgt = int(self.goal[1, b_i, 0])
                elif self.alive[1, b_i, 3] and self.goal[1, b_i, 3] >= 0:
                    tgt = int(self.goal[1, b_i, 3])
                else:
                    tgt = int(self.at[1, b_i, 0])
                if self.alive[1, b_i, 1]:
                    p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, 1]))
                    self.goal[1, b_i, 1] = p if p >= 0 else tgt
                if self.alive[1, b_i, 2]:
                    self.goal[1, b_i, 2] = tgt
                if self.alive[1, b_i, 4]:
                    self.goal[1, b_i, 4] = tgt
        else:
            self._human_attacker_goals(now)

        # 3. Run SUBSTEPS physics/combat substeps (3 x 0.5s = 1.5s per decision tick)
        def_r_sum = np.zeros(self.b, dtype=np.float32)
        atk_r_sum = np.zeros(2 * self.b, dtype=np.float32)
        for _ in range(SUBSTEPS):
            if not self.live.any():
                break
            dr, ar = self._substep()
            def_r_sum += dr
            atk_r_sum += ar

        self.steps += tick_active
        return def_r_sum, atk_r_sum

    def _substep(self):
        m, r, now = self.map, self.rng, self.t * DT
        active = self.live.copy()
        prev_alive0 = self.alive[0].copy()
        prev_alive1 = self.alive[1].copy()
        prev_hp0 = self.hp[0].copy()
        prev_hp1 = self.hp[1].copy()

        # Advance physics for both teams
        self._advance_units(0, now)
        self._advance_units(1, now)
        self.t += 1
        end = self.t * DT

        # Update memory tables
        self.own0[self.ep, self.at[0, :, 0]] = end
        for u in range(1, 5):
            al = self.alive[0, :, u]
            self.peer0[self.ep[al], self.at[0, al, u]] = end
            hg = al & (self.goal[0, :, u] >= 0)
            self.claim0[self.ep[hg], self.goal[0, hg, u]] = end
        for slot, off in ((0, 0), (3, 1)):
            idx = np.arange(self.b) * 2 + off
            mate_idx = np.arange(self.b) * 2 + (1 - off)
            self.own1[idx, self.at[1, :, slot]] = end
            self.peer1[mate_idx, self.at[1, :, slot]] = end
            hg = self.alive[1, :, slot] & (self.goal[1, :, slot] >= 0)
            self.claim1[mate_idx[hg], self.goal[1, hg, slot]] = end

        # 4. Resolve 5v5 combined-arms combat, Sniper Overwatch, Grenadier splash, Soldier heal, Hazards
        self.heat = np.maximum(0.0, self.heat - DT / 8.0)
        base_dmg = 0.14 * DT  # calibrated ~14-20s decisive N7 room firefight
        ow_cross0 = np.zeros(self.b)
        ow_cross1 = np.zeros(self.b)
        flank0 = np.zeros(self.b)
        flank1 = np.zeros(self.b)

        for b_i in np.flatnonzero(active):
            # Per-room firepower & target lists
            rooms0 = {}
            rooms1 = {}
            for u in range(5):
                if self.alive[0, b_i, u]:
                    rooms0.setdefault(int(self.at[0, b_i, u]), []).append(u)
                if self.alive[1, b_i, u]:
                    rooms1.setdefault(int(self.at[1, b_i, u]), []).append(u)
            engaged0 = [False] * 5
            engaged1 = [False] * 5

            for rm in set(rooms0) & set(rooms1):
                u0s, u1s = rooms0[rm], rooms1[rm]
                self.heat[b_i, rm] = 1.0
                # Same-room mutual fire + double-stack bonus when 2+ fight together
                pwr0 = sum(self.dps[0, b_i, u] * (0.65 if self.ammo[0, b_i, u] < 0.25 else 1.0) for u in u0s)
                pwr1 = sum(self.dps[1, b_i, u] * (0.65 if self.ammo[1, b_i, u] < 0.25 else 1.0) for u in u1s)
                if len(u0s) >= 2:
                    pwr0 *= 1.15
                if len(u1s) >= 2:
                    pwr1 *= 1.15
                # Sniper Overwatch fire from 1-2 hop wide dry room
                if self.alive[0, b_i, 1] and 1 <= m.hops[self.at[0, b_i, 1], rm] <= 2 and m.wide[self.at[0, b_i, 1]]:
                    pwr0 += 0.65
                    ow_cross0[b_i] = 1.0
                    engaged0[1] = True
                if self.alive[1, b_i, 1] and 1 <= m.hops[self.at[1, b_i, 1], rm] <= 2 and m.wide[self.at[1, b_i, 1]]:
                    pwr1 += 0.65
                    ow_cross1[b_i] = 1.0
                    engaged1[1] = True
                # Grenadier AoE splash bonus if enemies clumped >= 2
                if 3 in u0s and len(u1s) >= 2:
                    pwr0 += 0.35
                if 3 in u1s and len(u0s) >= 2:
                    pwr1 += 0.35

                # Distribute damage (focus-fire bias toward weakest/front target + noise)
                t1 = min(u1s, key=lambda j: self.hp[1, b_i, j])
                t0 = min(u0s, key=lambda j: self.hp[0, b_i, j])
                self.hp[1, b_i, t1] -= base_dmg * pwr0 * float(r.uniform(0.75, 1.25))
                self.hp[0, b_i, t0] -= base_dmg * pwr1 * float(r.uniform(0.75, 1.25))
                for u in u0s:
                    engaged0[u] = True
                    self.ammo[0, b_i, u] = max(0.05, self.ammo[0, b_i, u] - self.ammo_burn[u])
                for u in u1s:
                    engaged1[u] = True
                    self.ammo[1, b_i, u] = max(0.05, self.ammo[1, b_i, u] - self.ammo_burn[u])

            # Grenade-siege archetype splash pressure from 1 hop outside core
            if self.atk_archetype == "grenade_siege" and self.alive[1, b_i, 3] and m.hops[self.at[1, b_i, 3], self.core[b_i]] == 1:
                c_defs = rooms0.get(int(self.core[b_i]), [])
                if c_defs and r.random() < 0.25:
                    for u in c_defs:
                        self.hp[0, b_i, u] -= 0.05
                    self.heat[b_i, self.core[b_i]] = 1.0

            # Multi-room flanking credit when units threaten from >= 2 distinct rooms near enemy
            if rooms1:
                e_rm = next(iter(rooms1))
                near0 = {int(self.at[0, b_i, u]) for u in range(5) if self.alive[0, b_i, u] and m.hops[self.at[0, b_i, u], e_rm] <= 1}
                if len(near0) >= 2:
                    flank0[b_i] = 1.0
            if rooms0:
                d_rm = next(iter(rooms0))
                near1 = {int(self.at[1, b_i, u]) for u in range(5) if self.alive[1, b_i, u] and m.hops[self.at[1, b_i, u], d_rm] <= 1}
                if len(near1) >= 2:
                    flank1[b_i] = 1.0

            # Out-of-combat self-heal & reload recovery
            for u in range(5):
                if self.alive[0, b_i, u] and not engaged0[u]:
                    self.ammo[0, b_i, u] = min(1.0, self.ammo[0, b_i, u] + 0.015)
                    if self.hp[0, b_i, u] < 0.65 * self.max_hp[0, b_i, u]:
                        self.hp[0, b_i, u] = min(self.max_hp[0, b_i, u], self.hp[0, b_i, u] + 0.025)
                if self.alive[1, b_i, u] and not engaged1[u]:
                    self.ammo[1, b_i, u] = min(1.0, self.ammo[1, b_i, u] + 0.015)
                    if self.hp[1, b_i, u] < 0.65 * self.max_hp[1, b_i, u]:
                        self.hp[1, b_i, u] = min(self.max_hp[1, b_i, u], self.hp[1, b_i, u] + 0.025)

        # Dynamic hazard damage
        haz_team = np.zeros((2, self.b, 5))
        for side in (0, 1):
            for u in range(5):
                rm = self.at[side, :, u]
                w = self.water[self.ep, rm] * (1.0 - self.water_safe[side, :, u])
                f = self.fire[self.ep, rm]
                br = self.breach[self.ep, rm]
                h = np.maximum(np.maximum(f, br), w) * self.alive[side, :, u]
                haz_team[side, :, u] = h
                self.hp[side, :, u] -= 0.04 * h * DT * 2.0

        self.alive = self.hp > 0.0
        alive0_cnt = self.alive[0].sum(1)
        alive1_cnt = self.alive[1].sum(1)
        kills0 = (prev_alive1 & ~self.alive[1]).sum(1)
        kills1 = (prev_alive0 & ~self.alive[0]).sum(1)
        dmg0 = np.maximum(0.0, prev_hp1 - np.maximum(0.0, self.hp[1])).sum(1)
        dmg1 = np.maximum(0.0, prev_hp0 - np.maximum(0.0, self.hp[0])).sum(1)

        def_won = active & (alive1_cnt == 0) & (alive0_cnt > 0)
        atk_won = active & (alive0_cnt == 0) & (alive1_cnt > 0)
        timeout = active & (self.t >= HORIZON) & ~def_won & ~atk_won

        # Rewards: decisive wins strongly rewarded, timeouts penalized for BOTH sides (anti-turtle!)
        scale = DT / 1.5
        def_r = (
            (4.5 + 1.5 * (1.0 - self.t / HORIZON) + 0.4 * alive0_cnt / 5.0) * def_won
            - 3.5 * atk_won
            + (-1.2 + 0.35 * (alive0_cnt - alive1_cnt) / 5.0) * timeout
            + 0.70 * kills0 - 0.55 * kills1
            + 0.35 * dmg0 - 0.25 * dmg1
            + scale * (0.14 * ow_cross0 + 0.08 * flank0 - 0.10 * haz_team[0].mean(1))
        ) * active

        atk_team_r = (
            (4.5 + 1.5 * (1.0 - self.t / HORIZON) + 0.4 * alive1_cnt / 5.0) * atk_won
            - 3.5 * def_won
            + (-1.2 + 0.35 * (alive1_cnt - alive0_cnt) / 5.0) * timeout
            + 0.70 * kills1 - 0.55 * kills0
            + 0.35 * dmg1 - 0.25 * dmg0
            + scale * (0.14 * ow_cross1 + 0.08 * flank1 - 0.10 * haz_team[1].mean(1))
        ) * active
        atk_r = np.repeat(atk_team_r, 2)

        self.winner = np.where(def_won, 1, np.where(atk_won, -1, self.winner))
        self.live &= ~(def_won | atk_won | timeout)

        self.metrics["owCross0"] += float(ow_cross0[active].sum())
        self.metrics["owCross1"] += float(ow_cross1[active].sum())
        self.metrics["haz0"] += float(haz_team[0].mean(1)[active].sum())
        self.metrics["haz1"] += float(haz_team[1].mean(1)[active].sum())
        self.metrics["flank0"] += float(flank0[active].sum())
        self.metrics["flank1"] += float(flank1[active].sum())
        if not self.live.any():
            self.metrics["defWins"] = int((self.winner == 1).sum())
            self.metrics["atkWins"] = int((self.winner == -1).sum())
            self.metrics["timeouts"] = int((self.winner == 0).sum())
            self.metrics["defAlive"] = float(alive0_cnt.mean())
            self.metrics["atkAlive"] = float(alive1_cnt.mean())

        self._sense_both()
        return def_r.astype(np.float32), atk_r.astype(np.float32)
