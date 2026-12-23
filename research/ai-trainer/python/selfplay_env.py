"""Variable-Size Combined-Arms Symmetric Self-Play Simulator (patrol-graph/3 + sector-command/2 + patrol-modules/1).

Supports full-roster shared-weight neural brains with independent GRU(64) memory and real per-role features
across arbitrary squad sizes (default 5v5, plus asymmetric large-outpost raids such as 8v4 / 7v5 / 3v4).
"""
import json
import numpy as np

from sim_env import DATA, Layout
from ballistics import (NPC_IMPACTS_PER_PELLET, ROUNDS_PER_CONTACT_SECOND, carries_knife, field_kit,
                        grenade_profile, grenades, knife_profile, loaded_launcher, loadout, passive_multiplier)
from guard_runtime import ArenaAmmunition, IdlePatrol, Progress, Radio, edge_xy, footsteps, orders, weapon_scale

DT = .25  # N6/7 physics and CombatHead clock
HORIZON = int(120 / DT)
REMNANT_PENALTY = .8
BASE_ARCHETYPES = ("rush_breach", "stealth_flank", "grenade_siege", "sniper_poke")
VETERAN_ARCHETYPES = ("airlock_bait", "weld_flank", "smoke_kite", "hull_breach_backdoor")
HUMAN_ARCHETYPES = BASE_ARCHETYPES + VETERAN_ARCHETYPES
REPLAY_DIR = DATA / "player_replays"
# Role IDs: 0=Leader, 1=Sniper, 2=Heavy, 3=Grenadier, 4=Soldier
ROLE_NAMES = ("Leader", "Sniper", "Heavy", "Grenadier", "Soldier")
ROLE_CYCLE = (0, 1, 2, 3, 4, 4, 2, 1)


def load_player_replays(replay_dir=REPLAY_DIR) -> list[dict]:
    """Only direct children are training inputs. Validation recordings live separately."""
    records = {}
    for path in sorted(replay_dir.glob("*.jsonl")):
        for line_no, line in enumerate(path.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if rec["schema"] != "dda-player-replay/1" or not rec["events"] or rec.get("truncated"):
                    raise ValueError("incomplete raid or unsupported schema")
                prev = 0.
                for ev in rec["events"]:
                    t = float(ev["t"])
                    if (not np.isfinite(t) or t < prev or not 0 <= float(ev["progress"]) <= 1
                            or ev["kind"] not in ("gunshot", "move", "smoke", "door_open", "door_close")
                            or int(ev.get("actor", 0)) < 0 or int(ev["hull"]) <= 0):
                        raise ValueError("invalid event")
                    prev = t
                records.setdefault(replay_key(rec), rec)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{path}:{line_no}: invalid replay: {exc}") from exc
    return list(records.values())


def replay_key(rec):
    # Ignore metadata, formatting and outcomes when detecting duplicate timelines.
    return tuple((float(e["t"]), e["kind"], int(e["hull"]), float(e["progress"])) for e in rec["events"])


def replay_partitions(root=REPLAY_DIR):
    train = load_player_replays(root)
    validation = load_player_replays(root / "validation")
    if set(map(replay_key, train)).intersection(map(replay_key, validation)):
        raise ValueError("duplicate replay in training and validation")
    return train, validation


# Exact same fairness-clamped bounds as C# GuardTacticsConfig (Weights/tactics.json).
TACTICS_BOUNDS = dict(
    grenadeMinSafeDist=(220.0, 320.0),
    grenadeMaxThrowDist=(750.0, 1100.0),
    lowHealthRatio=(0.30, 0.55),
    heavyBleedThreshold=(15.0, 35.0),
    reloadCoverDuration=(1.8, 4.0),
    doubleStackMaxDist=(180.0, 300.0),
    suppressWindow=(0.8, 1.8),
    bloodRushHpRatio=(0.35, 0.55),
    bloodRushSelfMinHp=(0.45, 0.70),
    healHpThreshold=(0.55, 0.75),
)

DEFAULT_TACTICS = dict(
    schema="guard-tactics/1",
    grenadeMinSafeDist=260.0,
    grenadeMaxThrowDist=950.0,
    lowHealthRatio=0.45,
    heavyBleedThreshold=25.0,
    reloadCoverDuration=3.0,
    doubleStackMaxDist=240.0,
    suppressWindow=1.2,
    bloodRushHpRatio=0.45,
    bloodRushSelfMinHp=0.55,
    healHpThreshold=0.65,
)


def clamp_tactics(cfg: dict) -> dict:
    out = dict(schema="guard-tactics/1")
    for k, (lo, hi) in TACTICS_BOUNDS.items():
        v = float(cfg.get(k, DEFAULT_TACTICS[k]))
        out[k] = round(float(np.clip(v, lo, hi)), 4)
    return out


K_SPACE = 64


def g2_local_features(obs, act_idx: np.ndarray, env=None, side: int = 0, *, actors=None):
    """Build exact 8-dim local feature vectors for all 4 G2 heads using real .sub pixel waypoints."""
    x, s, e, _ = obs
    rows = np.arange(len(act_idx))
    node = x[rows, act_idx]
    B = len(act_idx)
    if env is not None:
        m = env.map
        cur_xy, at_rooms = env.unit_world_xy(side)
        k = env.n0 if side == 0 else env.n1
        if actors is not None:
            cur_xy, at_rooms = cur_xy[actors], at_rooms[actors]
            rows = actors
        ep_idx = rows // k
        slot_idx = rows % k
        u_ihops = m.pt_ihops[at_rooms, env.at_slot[side, ep_idx, slot_idx]][:, None]
        tgt_xy = m.pt_xy[act_idx]  # [B, K_SPACE, 2] real .sub pixel coordinates
        d_xy = tgt_xy - cur_xy[:, None, :]
        travel = np.minimum(1.0, np.hypot(d_xy[:, :, 0], d_xy[:, :, 1]) / 1500.0).astype(np.float32)
        same_rm = (at_rooms == act_idx)[:, None]
        raw_hops = np.where(same_rm, np.abs(m.pt_ihops[act_idx] - u_ihops),
                            m.wp_hops[at_rooms, act_idx][:, None] + m.pt_ihops[act_idx])
        wp_hops = np.minimum(1.0, raw_hops / 24.0).astype(np.float32)
        sp = np.stack([
            m.pt_u[act_idx], m.pt_v[act_idx], m.pt_abs_u[act_idx], m.pt_abs_v[act_idx],
            travel, m.pt_deg[act_idx], wp_hops, m.pt_clear[act_idx],
        ], axis=-1).astype(np.float32)
        sp_mask = m.pt_valid[act_idx]
    else:
        # Fallback geometry when called without an Arena5v5 instance
        sp = np.zeros((B, K_SPACE, 8), dtype=np.float32)
        sp_mask = np.zeros((B, K_SPACE), dtype=bool)
        sp_mask[:, 0] = True
        rm_hops = np.where(node[:, 6] > 1e-4, np.round(1.0 / np.maximum(1e-4, node[:, 6])), 0.0)
        sp[:, 0] = np.stack([
            np.zeros(B), np.zeros(B), np.zeros(B), np.zeros(B),
            node[:, 13], np.full(B, 0.50), np.minimum(1.0, rm_hops * 3.0 / 24.0), np.ones(B),
        ], -1)
    coop = np.stack([node[:, 0], node[:, 2], node[:, 3], node[:, 4], node[:, 5], node[:, 6], s[:, 13], s[:, 14]], -1)
    state = np.stack([e[:, 0], np.ones(B, np.float32), e[:, 2], np.ones(B, np.float32), node[:, 13], node[:, 6], s[:, 7], s[:, 13]], -1)
    haz = np.maximum(np.maximum(node[:, 14], node[:, 15]), node[:, 16])
    inter = np.stack([e[:, 0], np.ones(B, np.float32), e[:, 2], np.ones(B, np.float32),
                      np.full(B, 0.35, np.float32), np.maximum(haz, node[:, 17]), np.ones(B, np.float32), s[:, 5]], -1)
    breach = np.stack([e[:, 0], np.ones(B, np.float32), e[:, 2], np.ones(B, np.float32),
                       e[:, 6], np.maximum(s[:, 7], 0.5 * s[:, 13]), np.full(B, -1.0, np.float32), s[:, 13]], -1)
    return sp, sp_mask, coop.astype(np.float32), state.astype(np.float32), inter.astype(np.float32), breach.astype(np.float32)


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


def domain_scales(seed):
    """One symmetric perturbation per training batch, independent of opening and combat RNG."""
    draw = np.random.default_rng([seed, 300]).integers(16)
    variants = ((.9, 1.), (1.1, 1.), (1., .88), (1., 1.12))
    return variants[draw] if draw < len(variants) else (1., 1.)


class Arena5v5:
    """Vectorized variable-size combined-arms simulator (full-roster shared-weight neural brains)."""

    def __init__(self, layout: Layout, batch: int, seed: int, atk_archetype: str = "neural",
                 tactics0: dict | None = None, tactics1: dict | None = None,
                 n0: int = 5, n1: int = 5, replays: list[dict] | None = None,
                 sparring: bool = True, openings=None, seconds=HORIZON * DT, factions=None, tier=7, opening_units=None,
                 simple_physics=None, domain_randomization=False, domain_seed=None):
        self.tier = tier
        self.dt = .05 if tier >= 8 else DT  # resolve both .20s patrols and .25s combat
        self.map = layout
        self.sparring = sparring
        self.horizon = round(seconds / self.dt)
        if self.horizon < 1 or not np.isclose(self.horizon * self.dt, seconds):
            raise ValueError("arena duration")
        self.b = batch
        self.n0 = int(n0)
        self.n1 = int(n1)
        self.m = max(self.n0, self.n1)
        self.atk_archetype = atk_archetype
        self.replays = replays if replays is not None else []
        self.tac = (clamp_tactics(tactics0 or DEFAULT_TACTICS), clamp_tactics(tactics1 or DEFAULT_TACTICS))
        # Per-unit G2 specialist outputs [2, B, m] (no team-average collapse)
        self.g2_slot = np.zeros((2, batch, self.m), dtype=int)
        self.g2_claim = np.ones((2, batch, self.m), dtype=np.float32)
        self.g2_run = np.zeros((2, batch, self.m), dtype=np.float32)
        self.g2_seal = np.ones((2, batch, self.m), dtype=np.float32)
        self.g2_breach = np.ones((2, batch, self.m), dtype=np.float32)
        # Enter through the waypoint nearest the approach. Slot zero is often
        # the leftmost point, even for a team entering from the right.
        self.entry_slot = np.zeros((layout.n, layout.n), dtype=int)
        for a, links in enumerate(layout.links):
            for b in links:
                delta = layout.pt_xy[b, :layout.pt_count[b]] - layout.xy[a]
                self.entry_slot[a, b] = (delta**2).sum(1).argmin()
        self.at_slot = np.zeros((2, batch, self.m), dtype=int)
        self.local_x = np.zeros_like(self.at_slot, dtype=float)
        self.local_y = np.zeros_like(self.local_x)
        self.final_t = np.zeros((2, batch, self.m), dtype=np.float32)
        self.has_issued = np.zeros((2, batch, self.m), dtype=bool)
        self.claimed_by = np.zeros((2, batch, layout.n), dtype=np.int16)
        self.rng = r = np.random.default_rng(seed)
        self.cal = json.loads((DATA / "calibration.json").read_bytes())
        self.acal = load_arena_cal()
        # Native contact exposure includes periods of cover, aim, reload and misses.
        # Use it to estimate impacts per round, independently of the integrator tick.
        self.hit_chance = self.acal.get("hitsPerContactSecond", .29251) / self.acal.get("roundsPerContactSecond", ROUNDS_PER_CONTACT_SECOND)
        # Dedicated mirror arenas have no nearby player. Player replays keep limb fixtures.
        self.simple_physics = (atk_archetype == "neural") if simple_physics is None else simple_physics
        if self.simple_physics:
            self.hit_chance = NPC_IMPACTS_PER_PELLET
        self.burst_length = 1.25
        self.ballistic_scale = weapon_scale(self.acal)
        self.move_chance = np.clip(self.acal.get("movesPerContactSecond", 0.) * self.dt, 0., 1.)
        self.combat_rng = np.random.default_rng([seed, 297])
        self.shot_rng = np.random.default_rng([seed, 298])
        self.cover_room = np.full((2, batch, self.m), -1, int)
        topo = self.acal.get("topology", {})
        self.vert_spd_ratio = float(np.clip(topo.get("verticalSpeedRatio", 0.90), 0.55, 1.05))
        self.narrow_dmg_mult = float(np.clip(topo.get("narrowDmgMult", 0.92), 0.80, 1.35))
        self.hub_dmg_mult = float(np.clip(topo.get("hubDmgMult", 1.18), 0.85, 1.40))
        n = layout.n
        self.n = n
        self.ep = np.arange(batch)
        self.t = 0
        self.live = np.ones(batch, bool)
        self.winner = np.zeros(batch, int)  # 0=timeout, 1=team0, -1=team1
        self.remnant_timeout = np.zeros(batch, bool)
        self.steps = np.zeros(batch, int)
        self.elapsed = np.zeros(batch)

        # Role IDs per team slot (length m; slots >= n0/n1 are padded inactive)
        self.roles = [
            np.array([ROLE_CYCLE[u % len(ROLE_CYCLE)] for u in range(self.m)], dtype=int),
            np.array([ROLE_CYCLE[u % len(ROLE_CYCLE)] for u in range(self.m)], dtype=int),
        ]

        if opening_units is not None:
            if batch != 1 or len(opening_units) != self.n0 + self.n1:
                raise ValueError("expected one opening with the full roster")
            for pos, unit in enumerate(opening_units):
                side = int(pos >= self.n0)
                u = pos - side * self.n0
                if "role" in unit:
                    self.roles[side][u] = {"Assault": 0 if u == 0 else 4, "Heavy": 2,
                                           "Grenadier": 3, "Sniper": 1}[unit["role"]]

        # Spawn Team0 at core, Team1 at a distant entry room (>= 2 hops).
        self.core = r.choice(layout.spawn, size=batch)
        d_core = np.where(layout.reachable[self.core], layout.hops[self.core], -1)
        far_cut = np.minimum(d_core.max(1), max(2, min(5, n // 5)))
        if atk_archetype == "hull_breach_backdoor":
            # Backdoor hull breachers prefer low-degree exterior/leaf rooms far from core.
            deg_bonus = (np.array([len(layout.links[i]) for i in range(n)]) <= 2).astype(float) * 1.5
            self.entry = (r.random(d_core.shape) + (d_core >= far_cut[:, None]) * 2.0 + deg_bonus[None, :]).argmax(1)
        else:
            self.entry = (r.random(d_core.shape) + (d_core >= far_cut[:, None]) * 2.0).argmax(1)

        if openings is not None:
            # Explicit native hull IDs for paired evaluation. No outcomes or frames are inputs.
            if len(openings) != batch:
                raise ValueError("one opening per game")
            self.core, self.entry = np.array([[layout.ids.index(h) for h in pair] for pair in openings]).T

        # Per-team variable-size unit state: shape [2, B, m]
        self.at = np.zeros((2, batch, self.m), int)
        self.at[0] = self.core[:, None]
        self.at[1] = self.entry[:, None]
        # Spread initial spawn positions across authentic .sub waypoints in core/entry rooms
        u_idx = np.arange(self.m)[None, :]
        self.at_slot[0] = u_idx % layout.pt_count[self.core][:, None]
        self.at_slot[1] = u_idx % layout.pt_count[self.entry][:, None]
        self.g2_slot[:] = self.at_slot
        self.prev_room = self.at.copy()
        self.seg = self.at.copy()
        self.goal = np.full((2, batch, self.m), -1, int)
        self.watch = np.full((2, batch, self.m), -1, int)
        self.until = np.zeros((2, batch, self.m))
        self.travel = np.zeros((2, batch, self.m))
        self.interrupted_to = np.full_like(self.at, -1)
        self.interrupted_leg = np.zeros((*self.at.shape, 3))
        self.stall = np.zeros((2, batch, self.m))

        # Native vitality is normalized. Keep the measured movement rates by role.
        roles_cal = self.acal.get("roles", {})
        ref_hop = max(0.05, float(roles_cal.get("Assault", {}).get("hopsPerSec", 0.12)))
        def _rel_spd(name, default):
            v = float(roles_cal.get(name, {}).get("hopsPerSec", ref_hop * default))
            return float(np.clip(v / ref_hop, 0.65, 1.25))

        role_spd_tbl = np.array([1.00, _rel_spd("Sniper", 0.85), _rel_spd("Heavy", 0.85), _rel_spd("Grenadier", 1.08), 1.00])

        self.max_hp = np.zeros((2, batch, self.m))
        self.speed = np.zeros((2, batch, self.m))
        self.water_safe = np.zeros((2, batch, self.m))
        self.has_thermal = np.zeros((2, batch, self.m), bool)
        self.hidden_heat = np.zeros_like(self.has_thermal)
        self.alive = np.zeros((2, batch, self.m), bool)
        base_spd = self.cal["signedSpeed"]["mean"]
        for side, cnt in ((0, self.n0), (1, self.n1)):
            rids = self.roles[side][:cnt]
            self.max_hp[side, :, :cnt] = 1.
            self.speed[side, :, :cnt] = base_spd * role_spd_tbl[rids][None, :] * r.uniform(0.88, 1.12, (batch, cnt))
            self.alive[side, :, :cnt] = True
        if domain_randomization:
            speed_scale, hit_scale = domain_scales(seed if domain_seed is None else domain_seed)
            self.speed *= speed_scale
            self.hit_chance = min(1., self.hit_chance * hit_scale)
        self.hp = self.max_hp.copy()
        # Use only the job factions, never the trajectory or outcome as input.
        if factions is None:
            co = (seed + np.arange(batch)) % 2 == 1
            coalition = np.stack((co, ~co))
        else:
            if len(factions) != 2 or any(f not in ("co", "sep", "ghost", "grizzly") for f in factions):
                raise ValueError("unknown arena faction")
            if not opening_units and any(f in ("ghost", "grizzly") for f in factions):
                raise ValueError("high-tier faction requires a native opening")
            coalition = (np.asarray(factions) == "co")[:, None]
        slots = np.asarray(self.roles)[:, None, :]
        self.mag = ArenaAmmunition(coalition[:, :, None], slots, self.alive)
        self.has_thermal[:] = self.alive & (slots == 0) & ~coalition[:, :, None]
        self.water_safe.fill(0.)
        self.ammo = self.mag.ratio
        # Inventory and charging are per actor. Room cooldown starts on release.
        self.frags = (self.alive & ((slots == 0) | (slots == 3))).astype(int)
        self.smokes = (self.alive & (slots == 1) & coalition[:, :, None]).astype(int)
        self.throw_stun = np.zeros((2, batch, self.m), dtype=np.float32)
        self.grenades = np.empty(self.at.shape, object)
        self.throw_charge = np.zeros((*self.at.shape, 2))
        self.charging = np.zeros_like(self.throw_charge, bool)
        self.live_grenades = []
        self.launcher = np.full(self.at.shape, None, object)
        self.launched = np.zeros_like(self.alive)
        self.escape_room = np.full_like(self.at, -1)
        self.escape_until = np.zeros_like(self.travel)
        self.frag_cd = np.full((2, batch, n), -99.0)
        self.smoke_cd = np.full((2, batch, n), -99.0)
        self.last_dmg_t = np.full((2, batch, self.m), -99.0)
        self.last_seen_t = np.full((2, batch, self.m), -99.0)
        self.suppressed_t = np.zeros((2, batch, self.m), dtype=np.float32)
        self.high_pen_layers = np.zeros_like(self.at)
        self.armament = np.empty(self.at.shape, object)
        self.armor = np.empty_like(self.armament)
        self.next_round = np.zeros_like(self.travel)
        self.burst_end = np.zeros_like(self.travel)
        self.knife = np.zeros_like(self.alive)
        self.knife_before_backup = np.zeros_like(self.alive)
        self.melee = np.zeros_like(self.alive)
        self.follow_contact = np.zeros_like(self.alive)
        self.movement_intents = [None, None]
        self.melee_reachable = np.zeros_like(self.alive)
        self.close_melee = np.zeros_like(self.alive)
        self.check_weapon = np.zeros_like(self.travel)
        self.knife_power = np.ones_like(self.travel)
        self.knife_at = np.zeros_like(self.travel)
        self.weapon_loss = np.zeros_like(self.travel)
        self.weapon_bleed = np.zeros_like(self.travel)
        self.recovering = set()
        self.combat_act = np.full(self.at.shape, -1, int)
        self.visual = np.full_like(self.at, -1)
        self.thermal_room = np.full_like(self.at, -1)
        self.thermal_xy = np.zeros((*self.at.shape, 2))
        self.aim_xy = np.zeros_like(self.thermal_xy)
        self.last_room = np.full_like(self.at, -1)
        self.last_xy = np.zeros((*self.at.shape, 2))
        self.lost_at = np.full(self.at.shape, -np.inf)
        self.burst_at = np.full(self.at.shape, np.inf)
        self.aim_room = np.full_like(self.at, -1)
        self.aim_target = np.full_like(self.at, -1)
        self.aim_heat = np.zeros_like(self.alive)
        self.has_combat_head = [False, False]
        self.weapon_control = np.zeros_like(self.alive)
        self.switch_ready = np.zeros_like(self.travel)
        self.cmd_probe_u = np.full(batch, -1, dtype=int)

        # Dynamic hazards [B, N] + Smoke clouds [B, N] (seconds remaining)
        self.water = np.zeros((batch, n))
        self.fire = np.zeros((batch, n))
        self.breach = np.zeros((batch, n))
        self.heat = np.zeros((batch, n))
        self.smoke = np.zeros((batch, n))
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
        if atk_archetype == "hull_breach_backdoor":
            # Backdoor entry floods/breaches the perimeter entry room slightly.
            self.water[self.ep, self.entry] = np.maximum(self.water[self.ep, self.entry], 0.45)
            self.breach[self.ep, self.entry] = np.maximum(self.breach[self.ep, self.entry], 0.55)

        # Static and temporary locks are separate from normal door state.
        self.locked = np.full((batch, 2), -1, int)
        has_lock = r.random(batch) < 0.25
        doors = np.argwhere(np.triu(layout.operable))
        if has_lock.any() and len(doors):
            self.locked[has_lock] = doors[r.integers(len(doors), size=int(has_lock.sum()))]
        self.dyn_lock_a = np.full(batch, -1, int)
        self.dyn_lock_b = np.full(batch, -1, int)
        self.dyn_lock_t = np.zeros(batch)
        # A passage is transparent only when the map describes a window.
        self.trans_wall = np.broadcast_to(layout.windows, (batch, n, n)).copy()
        self.light = np.broadcast_to(layout.light, (batch, n)).copy()
        self.door_open = np.broadcast_to(layout.opened, (batch, n, n)).copy()
        self.door_broken = np.zeros_like(self.door_open)
        if openings is not None:
            # Native arena jobs start without randomized training hazards or welded doors.
            self.water.fill(0.)
            self.breach.fill(0.)
            self.fire.fill(0.)
            self.locked.fill(-1)
        # Pre-assign player replay timelines if atk_archetype == "player_replay" and recordings exist
        self.ep_replay = None
        if atk_archetype == "player_replay":
            if not self.replays:
                raise ValueError("player_replay requires a recording")
            self.replay_cursor = np.zeros(batch, dtype=int)
            self.replay_goals = np.broadcast_to(self.entry[:, None], (batch, self.n1)).copy()
            self.replay_actors = np.zeros((batch, self.n1), bool)
            self.replay_shots = np.zeros((batch, self.n1), dtype=int)
            self.ep_replay = [self.replays[int(r.integers(len(self.replays)))] for _ in range(batch)]
            self._id_to_idx = {int(hid): idx for idx, hid in enumerate(layout.ids)}

        # Full-roster independent neural memory tables: [n0*B, N] and [n1*B, N]
        self.own0 = np.full((self.n0 * batch, n), -np.inf)
        self.peer0 = np.full((self.n0 * batch, n), -np.inf)
        self.claim0 = np.full((self.n0 * batch, n), -np.inf)
        rows0 = np.arange(self.n0 * batch)
        self.own0[rows0, self.core[rows0 // self.n0]] = 0.0

        self.own1 = np.full((self.n1 * batch, n), -np.inf)
        self.peer1 = np.full((self.n1 * batch, n), -np.inf)
        self.claim1 = np.full((self.n1 * batch, n), -np.inf)
        rows1 = np.arange(self.n1 * batch)
        self.own1[rows1, self.entry[rows1 // self.n1]] = 0.0

        # Perception and patrol memory belong to the recipient. Command sees only slot zero.
        self.personal_clue = np.full_like(self.at, -1)
        self.heard_at = np.full(self.at.shape, -np.inf)
        self.cue_since = self.heard_at.copy()
        self.cue_confirmed = np.zeros_like(self.alive)
        self.clue, self.clue_at = self.personal_clue[:, :, 0], self.heard_at[:, :, 0]
        self.clue_since, self.confirmed = self.cue_since[:, :, 0], self.cue_confirmed[:, :, 0]
        self.cue_xy = np.zeros_like(self.last_xy)
        self.facing = np.ones_like(self.at)
        self.facing[1] = -1
        self.radio_tx = self.alive.copy()
        self.radio_rx = self.alive.copy()
        self.channel = np.zeros_like(self.at)
        self.hearing_gain = np.ones_like(self.travel)
        self.hearing_clear = np.zeros_like(self.travel)
        self.night_vision = self.alive & (slots == 0) & coalition[:, :, None]
        m32 = self.alive & coalition[:, :, None] & (slots != 2)
        gssh = self.alive & ~coalition[:, :, None] & (slots != 2) & (slots != 4)
        self.hearing_gain[m32], self.hearing_clear[m32] = 3., .4
        self.hearing_gain[gssh], self.hearing_clear[gssh] = 3.5, .2
        self.receive = np.zeros((*self.at.shape, self.m), bool)
        self.linked = np.zeros_like(self.receive)
        self.patrol_link = np.zeros_like(self.receive)
        self.actor_id = ((seed + np.arange(self.at.size).reshape(self.at.shape)) % 65535) + 1
        self.next_patrol = np.zeros_like(self.travel)
        self.last_patrol = np.full(self.at.shape, -np.inf)
        self.planned_clue = np.full_like(self.at, -1)
        self.planned_room = self.at.copy()
        self.next_command = np.zeros(batch)
        self.entry_since = np.full(self.at.shape, np.inf)
        self.entry_retry = np.zeros_like(self.travel)
        self.entry_target = np.full_like(self.at, -1)
        self.fire_at = np.full(self.at.shape, np.inf)
        self.contact_since = np.full(self.at.shape, -np.inf)
        self.previous_contact = np.full_like(self.at, -1)
        self.next_combat = np.zeros_like(self.travel)
        self.listen_until = np.zeros_like(self.travel)
        self.bleeding = np.zeros_like(self.travel)
        self.incapacitated = np.zeros_like(self.alive)
        self.unconscious = np.zeros_like(self.alive)
        self.down_credited = np.zeros_like(self.alive)
        self.vitality = np.full(self.at.shape, 100.)
        self.blood_penalty = np.zeros_like(self.travel)
        self.medicine = self.alive.astype(int) * np.where((slots == 0) & ~coalition[:, :, None], 1, 2)
        self.kit_duration = np.zeros_like(self.travel)
        self.kit_until = np.zeros_like(self.travel)
        self.kit_heal = np.zeros_like(self.travel)
        self.kit_clot = np.zeros_like(self.travel)
        self.crouched = np.zeros_like(self.alive)
        self.can_back_off = np.zeros_like(self.alive)
        self.spacing_room = np.full_like(self.at, -1)
        self.spacing_x = np.zeros_like(self.travel)
        self.spacing_until = np.zeros_like(self.travel)
        self.spacing_retry = np.zeros_like(self.travel)
        self.area_weapon = np.zeros_like(self.alive)
        self.oxygen = 100. * self.alive
        self.blood_loss = np.zeros_like(self.travel)
        self.next_heal = np.zeros_like(self.travel)
        self.cover_until = np.zeros_like(self.travel)
        self.next_cover = np.zeros_like(self.travel)
        self.reload_since = np.full(self.at.shape, np.inf)
        self.next_reload_cover = np.zeros_like(self.travel)
        if opening_units is not None:
            self._apply_opening(opening_units)
        gear_rng = np.random.default_rng([seed, 299])
        for side, b, u in zip(*np.nonzero(self.alive)):
            i = side, b, u
            faction = factions[side] if factions is not None else ("co" if coalition[side, b] else "sep")
            unit = opening_units[side * self.n0 + u] if opening_units else None
            slot = u if faction in ("ghost", "grizzly") else ROLE_CYCLE[u % len(ROLE_CYCLE)]
            guns, self.armor[i] = loadout(faction, slot, unit, gear_rng)
            self.knife[i] = (any(x.lower() == "deep_knife" for x in unit["items"]) if unit else
                             carries_knife(faction, slot))
            self.vitality[i] = self.armor[i].vitality
            self.grenades[i] = grenades(faction, slot, unit)
            self.launcher[i] = loaded_launcher(unit)
            self.knife_power[i] = passive_multiplier(faction, slot, unit, "MeleeAttackMultiplier")
            kit = field_kit(faction, slot)
            if kit:
                charges, self.kit_duration[i], self.kit_heal[i], self.kit_clot[i] = kit
                self.medicine[i] = charges * (self.medicine[i] if unit else 1)
            self.armament[i] = tuple(profile for profile, _, _ in guns)
            self.knife_before_backup[i] = len(guns) > 1 and guns[1][0].priority < knife_profile()[2]
            self.high_pen_layers[i] = guns[0][0].layers
            self.area_weapon[i] = guns[0][0].pellets > 1
            for j, (loaded, spares) in enumerate(((self.mag.loaded, self.mag.spares),
                                                   (self.mag.backup_loaded, self.mag.backup_spares))):
                if j >= len(guns):
                    loaded[i] = spares[i] = 0
                else:
                    gun, loaded[i], reserve = guns[j]
                    if gun.loose:
                        (self.mag.backup_cost if j else self.mag.refill_cost)[i] = gun.capacity
                    if reserve is not None:
                        spares[i] = reserve
        self.ord_report_at = np.full((2, batch), -np.inf)

        # Per-actor neural task tracking
        self.issued0 = np.zeros(self.n0 * batch)
        self.deadline0 = np.zeros(self.n0 * batch)
        self.last_gap0 = np.zeros(self.n0 * batch)
        self.blocked0 = np.zeros(self.n0 * batch, bool)

        self.issued1 = np.zeros(self.n1 * batch)
        self.deadline1 = np.zeros(self.n1 * batch)
        self.last_gap1 = np.zeros(self.n1 * batch)
        self.blocked1 = np.zeros(self.n1 * batch, bool)

        self.first_injury = np.full(batch, np.inf)
        self.first_down = np.full(batch, np.inf)
        self.metrics = dict(
            patrolDecisions=0, combatDecisions=0, weaponSwitches=0, reloads=0, throws=0, seals=0, heals=0,
            replayEvents=0, replayShotEvents=0, replayShotsFired=0, replayDoorChanges=0,
            defWins=0, atkWins=0, timeouts=0, contactSeconds=0., hpLost=0.,
            defAlive=0.0, atkAlive=0.0, roundsFired=0, launcherShots=0, impacts=0, knifeHits=0,
            cmdHold=0, cmdPush=0, cmdConverge=0, cmdOverwatch=0,
            owCross0=0.0, owCross1=0.0, haz0=0.0, haz1=0.0,
            flank0=0.0, flank1=0.0, crossfire0=0.0, breaches0=0,
            spaceSpread0=0.0, coopDistinct0=0.0, coopDup0=0.0,
        )
        self.retry = np.zeros((*self.at.shape, n))
        self.order_ready = np.zeros(self.at.shape)
        self.known = np.zeros_like(self.alive)
        self.routes = None
        self.stride = np.zeros_like(self.travel)
        self.motion = np.zeros_like(self.alive)
        self.in_contact = np.zeros_like(self.alive)
        self.shot = np.zeros_like(self.alive)
        self.progress = Progress(self.at)
        self.radio = [Radio(self.at[0, :, :self.n0], np.where(np.arange(self.n0) == 0, 1., 1.25)),
                      Radio(self.at[1, :, :self.n1])]
        self.idle = IdlePatrol(seed, self.at[0], self.roles[0] == 0, self.roles[0] == 1)
        self.ammo = self.mag.ratio
        self._sense_both()

    def _apply_opening(self, units):
        """Native spawn snapshot, taken before controllers are released."""
        for slot, unit in enumerate(units):
            side = int(slot >= self.n0)
            u = slot - side * self.n0
            i = side, 0, u
            self.actor_id[i] = unit["id"]
            if unit.get("tier", self.tier) != self.tier:
                raise ValueError("mismatched arena tier")
            self.hidden_heat[i] = unit.get("hiddenHeat", False)
            if "ammo" in unit:
                # Loaded guns are checked by ArenaProbe before release. A visible
                # reserve stack contributes 0.35/3 regardless of magazine size.
                best = max((g["rounds"] / g["capacity"] for g in unit.get("firearms", [])), default=1.)
                reserve = int(np.clip(round((unit["ammo"] - .65 * best) * 3 / .35), 0, 3))
                self.mag.visible_slots[i] = reserve
                self.mag.observed_slots[i] = True
            self.hearing_gain[i], self.hearing_clear[i] = 1., 0.
            self.facing[i] = unit.get("facing", self.facing[i])
            items = [v.lower() for v in unit["items"]]
            self.has_thermal[i] = any("thermal" in v for v in items)
            self.night_vision[i] = any("night" in v for v in items)
            self.water_safe[i] = any("divingsuit" in v for v in items)
            for name, gain, clear in (("m32_headset", 3., .4), ("gssh01_headset", 3.5, .2), ("walker_headset", 3., .5)):
                if name in items:
                    self.hearing_gain[i], self.hearing_clear[i] = gain, clear
            if "radioChannel" in unit:
                channel = unit["radioChannel"]
                self.radio_rx[i] = self.radio_tx[i] = channel is not None
                self.channel[i] = channel or 0
                self.medicine[i], self.frags[i], self.smokes[i] = unit["medicine"], unit["frag"], unit["smoke"]
            rm = self.at[i]
            point = np.array([unit["x"], unit["y"]])
            candidates = self.map.pt_xy[rm, :self.map.pt_count[rm]]
            sl = np.linalg.norm(candidates - point, axis=1).argmin()
            self.at_slot[i] = self.g2_slot[i] = sl
            self.local_x[i], self.local_y[i] = point - candidates[sl]

    _decision_xy = None

    def begin_decision(self):
        # A rollout reads the same positions for G1, G2, both combat heads and commit.
        self._decision_xy = {}

    def unit_world_xy(self, side: int):
        """Interpolated world (x, y) and current room index for all k*B units on `side`."""
        m = self.map
        k = self.n0 if side == 0 else self.n1
        cache = self._decision_xy
        if cache is not None and side in cache:
            return cache[side]
        idx = side, slice(None), slice(0, k)
        at = self.at[idx].ravel()
        seg = self.seg[idx].ravel()
        tr = self.travel[idx].ravel()
        base_xy = m.pt_xy[at, self.at_slot[idx].ravel()]
        base_xy[:, 0] += self.local_x[idx].ravel()
        base_xy[:, 1] += self.local_y[idx].ravel()
        cost = np.maximum(1.0, m.cost[at, seg])
        alpha = np.where(seg != at, np.clip(tr / cost, 0.0, 1.0), 0.0)
        entry_xy = m.pt_xy[seg, self.entry_slot[at, seg]]
        cur_xy = base_xy + alpha[:, None] * (entry_xy - base_xy)
        result = cur_xy.astype(np.float32, copy=False), at.copy()
        if cache is not None:
            cache[side] = result
        return result

    def _positions(self):
        return [self.unit_world_xy(side)[0].reshape(self.b, k, 2)
                for side, k in ((0, self.n0), (1, self.n1))]

    def _links(self, side, xy):
        """Rows are receivers. Radio reports are one way, orders require a return path."""
        k = xy.shape[1]
        idx = (side, slice(None), slice(0, k))
        alive, channel = self.alive[idx], self.channel[idx]
        radio = (self.radio_rx[idx][:, :, None] & self.radio_tx[idx][:, None] &
                 (channel[:, :, None] == channel[:, None]))
        delta = xy[:, None] - xy[:, :, None]
        d = np.linalg.norm(delta, axis=-1)
        room = self.at[idx]
        smoke = self.smoke[self.ep[:, None], room] > .1
        local = ((room[:, :, None] == room[:, None]) & (d <= 2100.) &
                 ((d <= 80.) | (self.facing[idx][:, :, None] * delta[..., 0] >= .174 * d)) &
                 ((d <= 140.) | ~smoke[..., None] | self.has_thermal[idx][..., None]))
        both = alive[:, :, None] & alive[:, None] & self.live[:, None, None]
        lit = self.light[self.ep[:, None], room]
        optics = (self.has_thermal[idx] | self.night_vision[idx])[..., None]
        local &= optics | (d <= 320. + 1780. * lit[..., None])
        self.receive[idx][:, :, :k] = both & radio
        self.patrol_link[idx][:, :, :k] = both & (radio | local)
        self.linked[idx][:, :, :k] = both & ((radio & radio.swapaxes(1, 2)) | (local & local.swapaxes(1, 2)))

    def _sight(self, side, xy):
        opp = 1 - side
        k, ko = xy[side].shape[1], xy[opp].shape[1]
        room = self.at[side, :, :k, None]
        enemy = self.at[opp, :, None, :ko]
        both = self.live[:, None, None] & self.alive[side, :, :k, None] & self.alive[opp, :, None, :ko]
        d = self.map.hops[room, enemy]
        d2 = ((xy[side][:, :, None] - xy[opp][:, None])**2).sum(-1)
        glass = self.trans_wall[self.ep[:, None, None], room, enemy]
        smoke = ((self.smoke[self.ep[:, None, None], enemy] > .1) |
                 (self.smoke[self.ep[:, None, None], room] > .1))
        # GuardSenses.CanSee: optics can see through smoke, never through a solid wall.
        clear = (d == 0) | ((d == 1) & (glass | self.door_open[self.ep[:, None, None], room, enemy]))
        dx = xy[opp][:, None, :, 0] - xy[side][:, :, None, 0]
        facing = (d2 <= 80.**2) | (dx * self.facing[side, :, :k, None] >= .174 * np.sqrt(d2))
        thermal = self.has_thermal[side, :, :k, None] & ~self.hidden_heat[opp, :, None, :ko]
        optics = thermal | self.night_vision[side, :, :k, None]
        lit = self.light[self.ep[:, None, None], enemy]
        reach = np.where(optics, 2100., 320. + 1780. * lit)
        visible = both & clear & facing & (d2 <= reach**2) & (~smoke | (d2 <= 140.**2) | thermal)
        return both, d, d2, visible

    def _sense_both(self, xy=None):
        self._combat_legal = [None, None]
        now = self.t * self.dt
        if xy is None:
            xy = self._positions()
        for side, k in ((0, self.n0), (1, self.n1)):
            opp = 1 - side
            enemy_xy = xy[opp]
            ko = enemy_xy.shape[1]
            self._links(side, xy[side])
            both, d, d2, visible = self._sight(side, xy)
            idx = (side, slice(None), slice(0, k))
            # Thermal detection and weapon penetration are independent. Expose only the
            # 280px cell from GuardController.Hear, not the body's exact position.
            heat = both & ~visible & self.has_thermal[idx][..., None] & ~self.hidden_heat[opp, :, None, :ko] & (d2 < 3000.**2)
            source = np.where(heat, d2, np.inf).argmin(2)
            cell = np.rint(enemy_xy[self.ep[:, None], source] / 280.) * 280.
            self.thermal_xy[idx] = np.where(heat.any(2)[..., None], cell, 0.)
            hot = heat.any(2)
            self.thermal_room[idx] = -1
            if hot.any():
                self.thermal_room[idx][hot] = ((cell[hot, None] - self.map.xy)**2).sum(-1).argmin(1)
            target = np.where(visible, d2, np.inf).argmin(2)
            seen_now = visible.any(2)
            new_target = seen_now & (target != self.visual[idx])
            alerted = (now - self.heard_at[idx] < 4.) | (now - self.last_seen_t[idx] < 4.)
            delay = np.where(alerted, .26 if self.tier >= 8 else .34, .61 if self.tier >= 8 else .72)
            returning = ((self.visual[idx] < 0) & (self.previous_contact[idx] == target) &
                         (now - self.lost_at[idx] < .65))
            credit = np.zeros_like(delay)
            credit[returning] = np.clip(self.lost_at[idx][returning] - self.contact_since[idx][returning], 0., .10)
            self.contact_since[idx][new_target] = (now - credit)[new_target]
            self.fire_at[idx][new_target] = (now + delay - credit)[new_target]
            self.fire_at[idx][~seen_now] = np.inf
            lost = (self.visual[idx] >= 0) & ~seen_now
            still_alive = self.alive[opp, self.ep[:, None], self.visual[idx]]
            self.previous_contact[idx][lost] = self.visual[idx][lost]
            self.lost_at[idx][lost] = np.where(still_alive[lost], now, -np.inf)
            self.burst_at[idx][lost] = np.inf
            self.visual[idx] = np.where(seen_now, target, -1)
            # Discard the old command even if the same target reappears before the next policy tick.
            heat_only = ~seen_now & hot
            changed = ((self.aim_target[idx] != self.visual[idx]) | (self.aim_heat[idx] != heat_only) |
                       (heat_only & (self.aim_room[idx] != self.thermal_room[idx])))
            self.combat_act[idx][changed] = -1
            self.next_combat[idx][changed] = now
            self.last_seen_t[idx][seen_now] = now
            self.last_xy[idx][seen_now] = enemy_xy[self.ep[:, None], target][seen_now]
            self.last_room[idx][seen_now] = self.at[opp, self.ep[:, None], target][seen_now]
            # Combat takes precedence over room search. In-room cover and
            # weapon choices are still made by CombatHead.
            self.in_contact[idx] = seen_now
            # A horizontal approach cannot cross a hull boundary or close a vertical gap.
            # Recheck the selected contact even between native weapon priority scans.
            reachable = (seen_now & (self.at[idx] == self.last_room[idx]) &
                         (np.abs(xy[side][..., 1] - self.last_xy[idx][..., 1]) <= knife_profile()[0]))
            self.melee_reachable[idx] = reachable
            cancel = (self.combat_act[idx] == 8) & ~reachable
            self.combat_act[idx][cancel] = -1
            self.next_combat[idx][cancel] = now
            reconsider = seen_now & (new_target | (now >= self.check_weapon[idx]) | (self.mag.loaded[idx] <= 0.))
            close = d2[self.ep[:, None], np.arange(k), target] < 100.**2
            self.close_melee[idx] = reachable & np.where(reconsider, close, self.close_melee[idx])
            self.check_weapon[idx][reconsider] = now + 1.
            # Native offensive fallback backs off only when opponents are not
            # on both sides. Use observed positions, not occluded units.
            same = visible & (d == 0)
            delta = enemy_xy[:, None, :, 0] - xy[side][:, :, None, 0]
            flanked = (same & (delta > 0)).any(2) & (same & (delta < 0)).any(2)
            self.can_back_off[idx] = (same & (d2 < 300.**2)).any(2) & ~flanked
            if k > 1 and self.tier >= 6:
                self._space_squad(idx, xy[side], target, now)
            # Only realized shots and strides produce audio. Occluded sources are muffled.
            gun = self.shot[opp, :, :ko]
            stride = self.motion[opp, :, :ko]
            radius = np.where(gun, 1000., np.where(stride, np.where(self.roles[opp][:ko] == 2, 800., 500.), 0.))
            muffled = (d > 0) & ~self.trans_wall[self.ep[:, None, None], self.at[idx][..., None], self.at[opp, :, None, :ko]]
            reach = radius[:, None] * np.where(gun[:, None], 1., self.hearing_gain[idx][..., None])
            muffled &= ~self.door_open[self.ep[:, None, None], self.at[idx][..., None], self.at[opp, :, None, :ko]]
            muffled &= gun[:, None] | (d2 > (self.hearing_clear[idx][..., None] * reach)**2)
            muffled |= self.water[self.ep[:, None], self.at[idx]][..., None] > .8
            reach *= np.where(muffled, .65, 1.)
            audible = both & (reach > 0.) & (d2 <= reach**2)
            sound = np.where(audible, d2, np.inf).argmin(2)
            bb, uu = self.ep[:, None], np.arange(k)
            size = np.where(muffled[bb, uu, sound], 320., 160.)[..., None]
            heard = xy[side] + np.rint((enemy_xy[bb, sound] - xy[side]) / size) * size
            # A receiver gets a coarse location from a direct observer only. No relay chains.
            senders = self.receive[idx][:, :, :k] & seen_now[:, None]
            reporter = senders.argmax(2)
            report = np.rint(self.last_xy[idx][bb, reporter] / 200.) * 200.
            local = seen_now | hot | audible.any(2)
            detected = local | senders.any(2)
            point = np.where(seen_now[..., None], self.last_xy[idx],
                    np.where(hot[..., None], self.thermal_xy[idx],
                    np.where(audible.any(2)[..., None], heard, report)))
            self.cue_xy[idx][detected] = point[detected]
            # Map coarse cues to the nearest authored goal without reading hidden enemy hulls.
            best = self.last_room[idx].copy()
            indirect = detected & ~seen_now
            if indirect.any():
                best[indirect] = ((point[indirect, None] - self.map.xy)**2).sum(-1).argmin(1)
            clue, stamp, since = self.personal_clue[idx], self.heard_at[idx], self.cue_since[idx]
            same = (clue == best) & (now - stamp < 4.)
            since[detected & ~same] = now
            self.listen_until[idx][detected & ~same & ~seen_now] = now + .28
            self.listen_until[idx][seen_now | lost] = 0.
            clue[detected], stamp[detected] = best[detected], now
            fresh = (clue >= 0) & (now - stamp < 4.)
            clue[~fresh] = -1
            sustained = stamp - np.where(fresh, since, 0.) >= .15
            self.cue_confirmed[idx] = fresh & (seen_now | sustained | (self.cue_confirmed[idx] & (~detected | same)))
            turn = fresh & (now - since >= .23)
            direction = np.sign(self.cue_xy[idx][..., 0] - xy[side][..., 0])
            self.facing[idx] = np.where(turn & (direction != 0), direction, self.facing[idx])
            # Stationary guards scan instead of staring indefinitely into an empty wall.
            scan = (~fresh & (self.seg[idx] == self.at[idx]) &
                    ((self.t + self.actor_id[idx]) % round(2. / self.dt) == 0) & (self.t > 0))
            self.facing[idx][scan] *= -1
            if side == 0:
                contact = visible.any(2) & (self.until[0, :, :k] > 0)
                self.goal[0, :, :k][contact] = self.watch[0, :, :k][contact] = -1
                self.until[0, :, :k][contact] = 0.
                self.order_ready[0, :, :k][contact] = now + .75
                relay = (seen_now[:, 1:] & self.linked[0, :, 0, 1:k]).any(1) & (now - self.ord_report_at[0] >= 1.25)
                self.ord_report_at[0, relay] = now

        self.sweeping = now - np.maximum(self.last_seen_t, self.last_dmg_t) < 45.
        self.awake = self.alive & self.live[None, :, None]
        if not self.sparring:
            self.awake[0] &= self.sweeping[0] | (now - self.heard_at[0] < 15.) | (now < self.until[0])
        self.next_patrol[self.in_contact | ~self.awake] = now
        # StationDuty cancels a tactical order when its return path disappears.
        lost_order = (self.until[0] > 0) & ~self.linked[0, :, 0]
        self.watch[0][lost_order] = self.goal[0][lost_order] = -1
        self.until[0][lost_order] = self.final_t[0][lost_order] = 0.
        self.order_ready[0][lost_order] = now + .75
        self.next_patrol[0][lost_order] = now
        self.combat_act[~self.awake] = -1
        self.cover_room[~self.in_contact] = -1
        self.cover_until[~self.in_contact] = 0.
        self.reload_since[~self.in_contact] = np.inf
        stopped = ~self.awake | self.in_contact
        self.goal[stopped] = -1
        self.final_t[stopped] = 0.
        self.has_issued[stopped] = False

    def patrol_due(self, side):
        now = self.t * self.dt
        k = self.n0 if side == 0 else self.n1
        i = side, slice(None), slice(0, k)
        changed = (self.planned_clue[i] != self.personal_clue[i]) | (self.at[i] != self.planned_room[i])
        return (self.awake[i] & ~self.in_contact[i] & (now >= self.until[i]) & (now >= self.listen_until[i]) &
                (changed | (now >= self.next_patrol[i])))

    def _build_obs(self, side: int, actors=None):
        m, now = self.map, self.t * self.dt
        k = self.n0 if side == 0 else self.n1
        if actors is None and self._decision_xy is not None and not self.live.all():
            # Preserve dense rollout shapes for sampling, GAE and PPO replay.
            live = np.flatnonzero(self.live.repeat(k))
            def restore(v):
                full = np.zeros((k * self.b, *v.shape[1:]), dtype=v.dtype)
                full[live] = v
                return full
            return tuple(map(restore, self._build_obs(side, live)))
        if actors is None:
            actors = np.arange(k * self.b)
        rows = np.arange(len(actors))
        ep_idx = actors // k
        slot_idx = actors % k
        role_ids = self.roles[side][slot_idx]
        at = self.at[side, ep_idx, slot_idx]
        goal = self.goal[side, ep_idx, slot_idx]
        if side == 0:
            own, peer, claim = self.own0, self.peer0, self.claim0
            issued, deadline, last_gap, blocked = self.issued0, self.deadline0, self.last_gap0, self.blocked0
            sector_mode = True
        else:
            own, peer, claim = self.own1, self.peer1, self.claim1
            issued, deadline, last_gap, blocked = self.issued1, self.deadline1, self.last_gap1, self.blocked1
            sector_mode = False

        if len(actors) != k * self.b:
            own, peer, claim = own[actors], peer[actors], claim[actors]
            issued, deadline = issued[actors], deadline[actors]
            last_gap, blocked = last_gap[actors], blocked[actors]
        hp = np.where(self.max_hp[side, ep_idx, slot_idx] > 0,
                      self.hp[side, ep_idx, slot_idx] / np.maximum(1e-6, self.max_hp[side, ep_idx, slot_idx]), 0.0)
        ammo = self.ammo[side, ep_idx, slot_idx]
        is_sniper = (role_ids == 1).astype(np.float32)
        is_heavy = (role_ids == 2).astype(np.float32)
        is_gren = (role_ids == 3).astype(np.float32)
        is_assault = (role_ids == 0) | (role_ids == 4)  # Leader and Soldier
        water_safe = self.water_safe[side, ep_idx, slot_idx]

        B = len(rows)
        legal = m.legal[at]
        clue = self.personal_clue[side, ep_idx, slot_idx]
        clue_ok = (clue >= 0) & legal[rows, np.maximum(0, clue)]
        clue = np.where(clue_ok, clue, -1)

        # Real G1.scene[8] (final): unit reached goal hull and is settling into chosen G2.space interior point
        searching = self.patrol_due(side).ravel()[actors]
        available = (self.retry[side, ep_idx, slot_idx] <= now) & searching[:, None]
        in_deadline = (goal >= 0) & (now < deadline) & available[rows, np.maximum(0, goal)]
        final_mask = in_deadline & (at == goal) & (self.final_t[side, ep_idx, slot_idx] > 0.0)
        keep = (in_deadline & legal[rows, np.maximum(0, goal)]) | final_mask
        issued_flag = self.has_issued[side, ep_idx, slot_idx]

        # Real G1.scene[14] (covered / AnotherGuardResponding): another living squadmate is at or heading to clue
        team_at = self.at[side, :, :k]       # [b, k]
        team_goal = self.goal[side, :, :k]   # [b, k]
        team_alive = self.alive[side, :, :k] # [b, k]
        peers = self.patrol_link[side, ep_idx, slot_idx, :k] & team_alive[ep_idx]
        peers[rows, slot_idx] = False
        covered = (clue >= 0) & (peers & ((team_at[ep_idx] == clue[:, None]) |
                                         (team_goal[ep_idx] == clue[:, None]))).any(1)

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

        # Continuous edge-interpolated world position + chosen G2.space target point for accurate gap & progress
        cur_xy, _ = self.unit_world_xy(side)
        cur_xy = cur_xy[actors]
        dx = cur_xy[:, None, :] - m.xy[None, :, :]
        gaps = np.hypot(dx[:, :, 0], dx[:, :, 1])
        goal_safe = np.maximum(0, goal)
        g_slot = np.minimum(self.g2_slot[side, ep_idx, slot_idx], m.pt_count[goal_safe] - 1)
        tgt_pt_xy = m.pt_xy[goal_safe, g_slot]
        goal_gap = np.hypot(cur_xy[:, 0] - tgt_pt_xy[:, 0], cur_xy[:, 1] - tgt_pt_xy[:, 1])
        gaps[rows, goal_safe] = np.where(keep, goal_gap, gaps[rows, goal_safe])
        x[:, :, 13] = np.minimum(1.0, gaps / 1500.0)
        x[:, :, 14] = self.water[ep_idx]
        x[:, :, 15] = self.fire[ep_idx]
        x[:, :, 16] = self.breach[ep_idx]
        x[:, :, 17] = self.heat[ep_idx]

        s = np.zeros((B, 16), dtype=np.float32)
        s[:, 0] = keep
        s[:, 1] = keep * np.clip((deadline - now) / 6.0, 0.0, 1.0)
        s[:, 2] = keep * np.clip((now - issued) / 6.0, 0.0, 1.0)
        s[:, 3] = keep * x[rows, goal_safe, 13]
        s[:, 4] = keep
        s[:, 5] = keep * np.clip((last_gap - goal_gap) / 375.0, -1.0, 1.0)
        s[:, 6] = keep & issued_flag & (~final_mask)
        s[:, 7] = keep & issued_flag & blocked
        s[:, 8] = keep & final_mask
        last = self.last_patrol[side, ep_idx, slot_idx]
        s[:, 9] = np.where(np.isfinite(last), np.clip(now - last, 0., 1.), 0.)
        s[:, 10] = (clue >= 0)
        s[:, 11] = np.where(clue >= 0, np.minimum(1.0, (now - self.heard_at[side, ep_idx, slot_idx]) / 4.0), 0.0)
        s[:, 12] = np.where(clue >= 0, np.minimum(1.0, now - self.cue_since[side, ep_idx, slot_idx]), 0.0)
        s[:, 13] = (clue >= 0) & self.cue_confirmed[side, ep_idx, slot_idx]
        s[:, 14] = covered
        s[:, 15] = keep & issued_flag

        fresh = (x[:, :, 4] < 1.0) & ((x[:, :, 6] > 0) | (x[:, :, 8] == 1.0))
        extra = np.ones((B, 13), dtype=np.float32)
        extra[:, 0] = np.clip(hp, 0.0, 1.0)
        extra[:, 2] = np.clip(self.oxygen[side, ep_idx, slot_idx] / 100., 0., 1.)
        extra[:, 4] = np.minimum(1., legal.sum(1) / 64.0)
        extra[:, 5] = fresh.any(1)
        extra[:, 6] = np.clip(ammo, 0.0, 1.0)
        extra[:, 7] = is_sniper
        extra[:, 8] = is_heavy
        extra[:, 9] = is_gren
        extra[:, 10] = 0.  # No medic prefab in the arena roster
        extra[:, 11] = is_assault
        extra[:, 12] = water_safe

        # Match GuardNeuralBrain.cs:139 — during final intra-room lease, only `keep` (slot 0) is legal
        mask = legal & available & (x[:, :, 9] == 0) & (~final_mask[:, None])
        if sector_mode:
            d_home = m.hops[self.core[ep_idx]]
            expand = self.sweeping[side, ep_idx, slot_idx] & (self.personal_clue[side, ep_idx, slot_idx] < 0)
            radius = (2 if m.n < 14 and not self.sparring else 3) + 2 * expand[:, None]
            in_sec = (d_home <= radius) | ((x[:, :, 10] == 1) & (s[:, 13:14] > 0.5) & (d_home <= radius + 1))
            allowed = mask & in_sec
            mask = np.where(allowed.any(1, keepdims=True), allowed, mask)
        # HunterPatrol.OverwatchIndex takes precedence over a fresh sniper plan.
        eligible = is_sniper.astype(bool) & ~keep & (clue >= 0) & searching
        if eligible.any():
            ii = rows[eligible]
            near = m.hops[at[ii]]
            to_clue = m.hops[clue[ii]]
            ep = ep_idx[ii]
            dry = (self.fire[ep] <= 0.) & (self.breach[ep] <= 0.) & (self.water[ep] <= .40)
            perch = (mask[ii] | (near == 0)) & (to_clue >= 1) & (to_clue <= 2) & m.wide & dry
            perch &= (near < m.hops[at[ii], clue[ii], None] + to_clue) & available[ii]
            pick = np.where(perch, near, self.n + 1).argmin(1)
            chosen = perch.any(1)
            mask[ii[chosen]] = False
            moving = chosen & (pick != at[ii])
            mask[ii[moving], pick[moving]] = True
        return x, s, extra, mask

    def observe_defender(self):
        return self._build_obs(0)

    def observe_attacker(self):
        return self._build_obs(1)

    def _combat_cue(self, idx):
        visual = self.visual[idx] >= 0
        heat = ~visual & (self.thermal_room[idx] >= 0)
        room = np.where(heat, self.thermal_room[idx], self.last_room[idx])
        fresh = (self.t * self.dt - self.lost_at[idx] < 3.) & (self.last_room[idx] >= 0)
        active = self.awake[idx] & (visual | heat | fresh) & (self.t * self.dt >= self.next_combat[idx])
        return room, visual, heat, active

    def _throw_safe(self, side, b, u, target, point, distance, now, ally_xy):
        # Use the midpoint of a transparent edge as the simulator's obstacle estimate.
        rm = self.at[side, b, u]
        if rm != target and self.trans_wall[b, rm, target] and distance * .5 < 220.:
            return False, False
        cfg = self.tac[side]
        if distance > cfg["grenadeMaxThrowDist"]:
            return False, False
        frag = (self.frags[side, b, u] > 0 and distance >= cfg["grenadeMinSafeDist"] and
                now - self.frag_cd[side, b, target] >= 4.)
        if frag:
            near = ((ally_xy - point)**2).sum(1) < 240.**2
            near[u] = False
            frag = not (near & self.alive[side, b, :len(near)]).any()
        smoke = (self.smokes[side, b, u] > 0 and distance >= 160. and
                 now - self.smoke_cd[side, b, target] >= 12.)
        return frag, smoke

    def _safe_line(self, side, b, u, point, allies, radius=75.):
        # GuardHeatContacts.NearLine, including the protected area just past the aim point.
        start = allies[u]
        line = point - start
        length2 = line @ line
        if length2 < 1.:
            return True
        delta = allies - start
        along = delta @ line / length2
        offset = delta - np.minimum(1., along)[:, None] * line
        near = (along > 0.) & ((offset**2).sum(1) <= radius**2)
        return not (near & self.alive[side, b, :len(near)]).any()

    def combat_features(self, side: int, weapons=False):
        """GuardController.EvaluateCombatHead. A lost sighting stays at its last observed point."""
        k = self.n0 if side == 0 else self.n1
        ko = self.n1 if side == 0 else self.n0
        opp, now = 1 - side, self.t * self.dt
        idx = (side, slice(None), slice(0, k))
        room, visual, heat, active = self._combat_cue(idx)
        feats = np.zeros((self.b, k, 24 if weapons else 18), np.float32)
        legal = np.zeros((self.b, k, 9 if weapons else 6), bool)
        xy = self.unit_world_xy(side)[0].reshape(self.b, k, 2)
        enemy_xy = self.unit_world_xy(opp)[0].reshape(self.b, ko, 2)
        bs, us = np.nonzero(active)
        idx = side, bs, us
        # Keep scalar dot products for range cutoffs. Batch independent neighborhood queries.
        points = np.where(heat[bs, us, None], self.thermal_xy[idx], self.last_xy[idx])
        visible = visual[bs, us]
        vs = self.visual[idx]
        near = ((enemy_xy[bs] - points[:, None])**2).sum(2) < 260.**2
        near[np.arange(len(bs)), vs] = False
        clustered = visible & (near & self.alive[opp, bs, :ko]).any(1)
        near = ((xy[bs] - xy[bs, us, None])**2).sum(2) < 700.**2
        allies = (near & self.alive[side, bs, :k]).sum(1) - 1
        under_fire = (now - self.last_dmg_t[idx] < 2.5) | (visible & self.shot[opp, bs, vs])
        enemy_hp = np.full(len(bs), .5, dtype=np.float32)
        seen = opp, bs[visible], vs[visible]
        enemy_hp[visible] = np.clip(self.hp[seen] / self.max_hp[seen], 0., 1.)
        hp = np.clip(self.hp[idx] / self.max_hp[idx], 0., 1.)
        for j, (b, u) in enumerate(zip(bs, us)):
            i = side, b, u
            rm, target, vis = self.at[i], room[b, u], visible[j]
            point = points[j]
            delta = xy[b, u] - point
            dist = float(np.sqrt(delta @ delta))
            smoke = self.smoke[b, rm] > .1 or self.smoke[b, target] > .1
            loaded = self.mag.loaded[i] > 0 or self.mag.backup_loaded[i] > 0 or self.launcher[i] is not None
            rid = self.roles[side][u]
            feats[b, u, :18] = (
                hp[j], self.ammo[i], loaded,
                self.frags[i] > 0, self.smokes[i] > 0, self.has_thermal[i],
                rid in (0, 4), rid == 1, rid == 2, rid == 3,
                under_fire[j], min(1., dist / 1000.), rm != target, clustered[j], enemy_hp[j],
                smoke, min(1., allies[j] / 4.), vis,
            )
            legal[b, u, :3] = vis, vis and loaded, True
            if vis:
                legal[b, u, 3:5] = self._throw_safe(side, b, u, target, point, dist, now, xy[b])
            else:
                clear = rm == target and self._safe_line(side, b, u, point, xy[b])
                legal[b, u, 5] = loaded and self.ammo[i] > .25 and (heat[b, u] or clear)
            if weapons:
                gun, other = self.mag.loaded[i], self.mag.backup_loaded[i]
                reserve, spare = self.mag.spares[i] > 0, self.mag.backup_spares[i] > 0
                feats[b, u, 18:] = gun, other, reserve, spare, self.mag.secondary[i], self.knife[i]
                dry = gun <= 0
                legal[b, u, 6] = vis and other > 0 and (dry or now >= self.switch_ready[i])
                legal[b, u, 7] = vis and dry and (reserve or (other <= 0 and spare))
                legal[b, u, 8] = vis and self.knife[i] and self.melee_reachable[i] and dist <= 160
                if dry:
                    legal[b, u, [0, 1, 5]] = False
                    legal[b, u, 2] = not legal[b, u, 6:].any()
        self._combat_legal[side] = legal
        return feats.reshape(-1, feats.shape[-1]), legal.reshape(-1, legal.shape[-1]), active.ravel()

    def _set_combat(self, side, actions):
        k = self.n0 if side == 0 else self.n1
        idx = (side, slice(None), slice(0, k))
        self.has_combat_head[side] = actions is not None
        if actions is None:
            self.combat_act[idx] = -1
            self.weapon_control[idx] = False
            return
        room, _, heat, active = self._combat_cue(idx)
        self.metrics["combatDecisions"] += int(active.sum())
        now = self.t * self.dt
        self.combat_act[idx][~active & (now >= self.next_combat[idx])] = -1
        self.aim_room[idx][active] = room[active]
        self.aim_target[idx][active] = self.visual[idx][active]
        self.aim_heat[idx][active] = heat[active]
        self.aim_xy[idx][active] = np.where(heat[..., None], self.thermal_xy[idx], self.last_xy[idx])[active]
        if self._combat_legal[side] is None:
            self.combat_features(side)
        picked = np.asarray(actions, dtype=int).reshape(self.b, k)
        legal = self._combat_legal[side]
        width = legal.shape[-1]
        allowed = np.take_along_axis(legal, picked.clip(0, width - 1)[..., None], axis=2)[..., 0]
        self.next_combat[idx][active] = now + .25
        action = self.combat_act[idx]
        action[active] = np.where(allowed & (picked >= 0) & (picked < width), picked, -1)[active]
        self.weapon_control[idx] = (width == 9) & (action >= 0)
        if width == 9:
            # One command per handling animation. Safety and sight are still checked at release.
            self.next_combat[idx][active & (action == 7)] = now + 2.
            self.next_combat[idx][active & ((action == 3) | (action == 4))] = now + 1.25
            self.next_combat[idx][active & (action == 8)] = now + 1.
            swap = np.zeros_like(self.alive)
            swap[idx] = active & ((action == 6) | ((action == 7) & (self.mag.spares[idx] == 0)))
            if swap.any():
                self.mag.swap(swap)
                self.switch_ready[swap] = now + 1.25
                self.metrics["weaponSwitches"] += int(swap.sum())
                for i in zip(*np.nonzero(swap)):
                    self.high_pen_layers[i] = self._gun(i).layers
                    self.area_weapon[i] = self._gun(i).pellets > 1
                    self.next_round[i] = self.burst_end[i] = now + .5

    def _space_squad(self, i, xy, target, now):
        # GuardController.PositionCombatant / GuardCombatPolicy.SpacingOffset.
        # Take one simultaneous snapshot so slot order cannot affect separation.
        ready = self.in_contact[i] & (now >= self.spacing_retry[i]) & self.alive[i]
        if not ready.any():
            return
        x, y = xy[..., 0], xy[..., 1]
        room, ids = self.at[i], self.actor_id[i]
        direction = np.where(self.last_xy[i][..., 0] >= x, 1., -1.)
        ahead = (x[:, None] - x[:, :, None]) * direction[..., None]
        near = ((room[:, None] == room[:, :, None]) & self.in_contact[i][:, None] &
                (ids[:, None] != ids[:, :, None]) & (np.abs(ahead) < 70.) &
                (np.abs(y[:, None] - y[:, :, None]) < 60.))
        front = near & ((ahead > 0) | ((ahead == 0) & (ids[:, None] < ids[:, :, None])))
        first = np.where(front, ahead, np.inf).argmin(2)
        stacked = ~self.crouched[i] & np.take_along_axis(self.crouched[i], first, axis=1)
        other = 1 - i[0], self.ep[:, None], target
        area = self.area_weapon[other] | (self.combat_act[other] == 3)
        space = self.map.widths[room] * .5 - 45. + direction * (x - self.map.centers[room, 0])
        move = ready & front.any(2) & ~stacked & ((near.sum(2) >= 2) | area) & (space >= 100.)
        self.spacing_room[i][move] = room[move]
        self.spacing_x[i][move] = (x - direction * np.minimum(space, 140.))[move]
        self.spacing_until[i][move] = now + .85
        self.spacing_retry[i][move] = now + 1.8

    def _shooting_move(self, side, u, room, melee):
        """Local walking only. Keep the native movement fallback outside a safe firing stance."""
        i = side, slice(None), u
        action = self.combat_act[i]
        visible = (self.visual[i] >= 0) & (self.visual[i] == self.aim_target[i])
        ready = (visible & ~self.melee[i] & (self.t * self.dt >= self.cover_until[i]) & self.awake[i] & (self.mag.loaded[i] > 0) & (self.throw_stun[i] <= 0) &
                 (self.fire[self.ep, room] <= 0) & (self.breach[self.ep, room] <= 0) &
                 (self.water[self.ep, room] < .25) & (self.stall[i] <= 0))
        xy = self.map.pt_xy[room, self.at_slot[i]]
        dx = self.last_xy[i][:, 0] - (xy[:, 0] + self.local_x[i])
        cfg = self.tac[side]
        enemy = np.maximum(0, self.visual[i])
        rush = ((self.hp[1-side, self.ep, enemy] < cfg["bloodRushHpRatio"] * self.max_hp[1-side, self.ep, enemy]) &
                (self.hp[i] >= cfg["bloodRushSelfMinHp"] * self.max_hp[i]) & (action < 0))
        push = (ready & ((action == 1) | rush) & (self.last_room[i] == room) &
                (np.abs(self.last_xy[i][:, 1] - xy[:, 1]) <= 80))
        push |= melee & (self.last_room[i] == room)
        # Both actors can advance during one physics tick.
        edge = self.map.widths[room] * .5 + np.sign(dx) * (self.map.centers[room, 0] - xy[:, 0] - self.local_x[i])
        distance = np.minimum(self.speed[i] * self.dt, np.maximum(0., np.abs(dx) - np.where(melee, 0., 140.)) * .5)
        distance = np.minimum(distance, np.maximum(0., edge - 45.))
        # Melee owns the approach, including when a loaded gun is holstered.
        now = self.t * self.dt
        x = xy[:, 0] + self.local_x[i]
        direction = np.where(dx != 0., np.sign(dx), self.facing[i])
        behind = self.map.widths[room] * .5 - 50. + direction * (x - self.map.centers[room, 0])
        free = (self.in_contact[i] & self.awake[i] & (self.stall[i] <= 0.) & (self.throw_stun[i] <= 0.) &
                (self.fire[self.ep, room] <= 0.) & (self.breach[self.ep, room] <= 0.) &
                (self.water[self.ep, room] < .25) & (self.last_room[i] == room))
        if side == 1 and self.ep_replay is not None:
            free &= ~self.replay_actors[:, u]
        good_gun = (self.mag.loaded[i] > 0) & (~self.mag.secondary[i] | ~self.knife_before_backup[i])
        retreat = (free & ~melee & good_gun & self.can_back_off[i] & (behind > 0.) &
                   (action < 0) & ~rush & (now >= self.cover_until[i]))
        gap = self.spacing_x[i] - x
        separate = free & ~melee & (self.spacing_room[i] == room) & (self.spacing_until[i] > now) & (gap * direction < -18.)
        reverse = retreat | separate
        step = np.minimum(self.speed[i] * self.dt, np.where(separate, np.abs(gap), np.minimum(behind, 300. - np.abs(dx))))
        delta = np.where(reverse, -direction * np.maximum(0., step), push * np.sign(dx) * distance)
        self.local_x[i] += delta
        return (ready & (action == 0)) | push | reverse, np.abs(delta)

    def defender_cmd_features(self, leader_action):
        m, now = self.map, self.t * self.dt
        feat = np.zeros((self.b, 12), dtype=np.float32)
        if self.n0 > 1:
            sl = slice(1, self.n0)
            idle = (self.linked[0, :, 0, sl] & (now >= self.until[0, :, sl]) & self.alive[0, :, sl] &
                    (now >= self.order_ready[0, :, sl]) & ~self.in_contact[0, :, sl])
            idle_cnt = idle.sum(1)
            target = np.where(self.clue[0] >= 0, self.clue[0], leader_action)
            d_goal = m.hops[self.at[0, :, sl], target[:, None]]
            d_home = m.hops[self.at[0, :, sl], self.core[:, None]]
            best_g = np.where(idle, d_goal, 99).min(1)
            best_h = np.where(idle, d_home, 99).min(1)
            sniper_mask = (self.roles[0][1:self.n0] == 1)[None, :]
            has_idle_sniper = (idle & sniper_mask).any(1)
        else:
            idle_cnt = np.zeros(self.b, int)
            target = np.where(self.clue[0] >= 0, self.clue[0], leader_action)
            best_g = np.full(self.b, 99, int)
            best_h = np.full(self.b, 99, int)
            has_idle_sniper = np.zeros(self.b, bool)
        feat[:, 0] = ((idle_cnt > 0) & self.patrol_due(0)[:, 0] & (self.last_seen_t[0, :, 0] < now)
                      & (self.sparring | (self.clue[0] >= 0)))
        feat[:, 1] = np.minimum(1.0, idle_cnt / 4.0)
        feat[:, 2] = np.where((best_g > 0) & (best_g < 99), 1.0 / np.maximum(1, best_g), np.where(best_g == 0, 1.0, 0.0))
        feat[:, 3] = np.where(best_h < 99, 1.0 / (1.0 + best_h), 0.0)
        feat[:, 4] = self.clue[0] >= 0
        feat[:, 5] = (self.clue[0] >= 0) & self.confirmed[0]
        feat[:, 6] = np.minimum(1.0, m.hops[self.at[0, :, 0], self.core] / 4.0)
        feat[:, 7] = (now - self.ord_report_at[0]) < 4.0
        feat[:, 8] = has_idle_sniper
        feat[:, 9] = np.maximum(np.maximum(self.water[self.ep, target], self.fire[self.ep, target]), self.breach[self.ep, target])
        squad = np.minimum(self.ammo[0], self.hp[0] / np.maximum(1e-6, self.max_hp[0]))
        readiness = np.where(self.linked[0, :, 0], squad, 1.).min(1)
        feat[:, 10] = np.clip(1.0 - readiness, 0.0, 1.0)
        feat[:, 11] = self.heat[self.ep, target]
        return feat

    def _pick_overwatch(self, b_i, tgt, cur):
        m = self.map
        d_t = m.hops[tgt]
        haz = np.maximum(np.maximum(self.water[b_i], self.fire[b_i]), self.breach[b_i])
        best, key_best = -1, None
        for j in range(self.n):
            if not (1 <= d_t[j] <= 2 and m.wide[j] and m.reachable[cur, j]):
                continue
            key = (haz[j] > 0.25, int(m.hops[cur, j]), int(d_t[j]), -float(m.widths[j]))
            if key_best is None or key < key_best:
                best, key_best = j, key
        return best

    def _pick_dry_choke(self, b_i, tgt, cur, fallback):
        m = self.map
        d_t = m.hops[tgt]
        haz = np.maximum(np.maximum(self.water[b_i], self.fire[b_i]), self.breach[b_i])
        cands = [j for j in range(self.n) if 1 <= d_t[j] <= 2 and haz[j] < 0.25 and m.reachable[cur, j]]
        return min(cands, key=lambda j: (int(d_t[j]), int(m.hops[cur, j]))) if cands else int(fallback)

    def _replay_room(self, b, rec, event):
        # IDs can collide across ships. Project progress only onto reachable rooms.
        entry, core = self.entry[b], self.core[b]
        room = self._id_to_idx.get(int(event["hull"]))
        if rec.get("map") == self.map.ship and room is not None and self.map.reachable[entry, room]:
            return room
        hops = self.map.hops[entry]
        want = round(float(event["progress"]) * hops[core])
        cost = 2 * np.abs(hops - want) + .25 * self.map.hops[core]
        return int(np.argmin(np.where(self.map.reachable[entry], cost, np.inf)))

    def _replay_events(self, now):
        """Consume only elapsed events, once each. Legacy raids have a single anonymous leader."""
        self.replay_shots.fill(0)
        for b in np.flatnonzero(self.live):
            rec = self.ep_replay[b]
            events = rec["events"]
            while self.replay_cursor[b] < len(events):
                ev = events[self.replay_cursor[b]]
                if float(ev["t"]) > now:
                    break
                self.replay_cursor[b] += 1
                self.metrics["replayEvents"] += 1
                kind = ev["kind"]
                u = int(ev.get("actor", 0))
                if kind == "gunshot":
                    self.metrics["replayShotEvents"] += 1
                if u >= self.n1:
                    continue
                self.replay_actors[b, u] = True
                if not self.alive[1, b, u]:
                    continue
                rm = self._replay_room(b, rec, ev)
                if kind != "smoke":
                    self.replay_goals[b, u] = rm
                if kind == "gunshot":
                    self.replay_shots[b, u] += 1
                elif kind == "smoke" and self.smokes[1, b, u] > 0:
                    self.smokes[1, b, u] -= 1
                    self.smoke[b, rm] = max(self.smoke[b, rm], 12.)
                elif kind in ("door_close", "door_open") and self.at[1, b, u] == rm:
                    # v1 does not identify the door. Only an unambiguous local control is usable.
                    doors = np.flatnonzero(self.map.operable[rm] & ~self.door_broken[b, rm])
                    if len(doors) == 1:
                        j = doors[0]
                        opened = kind == "door_open"
                        self.metrics["replayDoorChanges"] += int(self.door_open[b, rm, j] != opened)
                        self.door_open[b, rm, j] = self.door_open[b, j, rm] = opened
            # Unrecorded escorts follow the lead slot with normal NPC fire control.
            self.goal[1, b, :self.n1] = np.where(self.replay_actors[b], self.replay_goals[b], self.replay_goals[b, 0])

    def _fire_replay(self):
        # Event timestamps already encode cadence. Blind shots also spend real rounds.
        for b, u in zip(*np.nonzero(self.replay_shots)):
            i = 1, b, u
            if not self.alive[i] or self.throw_stun[i] > 0:
                self.replay_shots[b, u] = 0
                continue
            fired = self._spend(i, self.replay_shots[b, u])
            self.replay_shots[b, u] = fired
            self.metrics["replayShotsFired"] += int(fired)

    def _human_attacker_goals(self, now):
        """Generate goals for the eight scripted opponents."""
        m = self.map
        arch = self.atk_archetype
        for b_i in np.flatnonzero(self.live):
            tgt = int(self.clue[1, b_i]) if self.clue[1, b_i] >= 0 else int(self.core[b_i])
            adj = [j for j in m.links[tgt]]
            sniper_slots = [u for u in range(self.n0) if self.roles[0][u] == 1 and self.alive[0, b_i, u]]
            sniper_room = int(self.at[0, b_i, sniper_slots[0]]) if sniper_slots else tgt

            if arch == "airlock_bait":
                # Probe 1 hop outside entry, fire/bait defenders, then fall back to entry choke if >=2 defenders approach
                near_defs = sum(1 for u in range(self.n0) if self.alive[0, b_i, u] and m.hops[self.at[0, b_i, u], self.entry[b_i]] <= 1)
                e_adj = [j for j in m.links[self.entry[b_i]]]
                bait_rm = min(e_adj, key=lambda j: int(m.hops[j, tgt])) if e_adj else int(self.entry[b_i])
                retreat = (near_defs >= 2) and (int(now / 6.0) % 2 == 1)
                for u in range(self.n1):
                    if not self.alive[1, b_i, u]:
                        continue
                    rid = int(self.roles[1][u])
                    if retreat:
                        self.goal[1, b_i, u] = int(self.entry[b_i])
                    elif rid == 1:
                        p = self._pick_overwatch(b_i, bait_rm, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else int(self.entry[b_i])
                    elif now < 55.0:
                        self.goal[1, b_i, u] = bait_rm if rid in (0, 3) else int(self.entry[b_i])
                    else:
                        self.goal[1, b_i, u] = tgt
                continue

            if arch == "weld_flank":
                # Weld a door facing pursuers and reroute around a secondary path to flank core/sniper
                if self.dyn_lock_t[b_i] <= 0.1 and adj:
                    lead_at = int(self.at[1, b_i, 0])
                    doors = np.flatnonzero(m.operable[lead_at] & ~self.door_broken[b_i, lead_at])
                    if lead_at != tgt and m.hops[lead_at, tgt] <= 2 and len(doors):
                        block_nb = min(doors, key=lambda j: int(m.hops[j, tgt]))
                        self.dyn_lock_a[b_i], self.dyn_lock_b[b_i], self.dyn_lock_t[b_i] = lead_at, int(block_nb), 6.5
                flank_rm = adj[-1] if len(adj) >= 2 else sniper_room
                for u in range(self.n1):
                    if not self.alive[1, b_i, u]:
                        continue
                    rid = int(self.roles[1][u])
                    if rid == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    elif rid in (0, 3):
                        self.goal[1, b_i, u] = flank_rm if now < 70.0 else tgt
                    else:
                        self.goal[1, b_i, u] = sniper_room if now < 60.0 else tgt
                continue

            if arch == "smoke_kite":
                # Pop smoke into target room, push through, kite back to entry/safe room when HP < 55% to heal
                throwers = np.flatnonzero(self.alive[1, b_i, :self.n1] & (self.smokes[1, b_i, :self.n1] > 0) &
                                           (m.hops[self.at[1, b_i, :self.n1], tgt] <= 1))
                if self.smoke[b_i, tgt] < 1.0 and len(throwers):
                    self.smokes[1, b_i, throwers[0]] -= 1
                    self.smoke[b_i, tgt] = 12.0
                for u in range(self.n1):
                    if not self.alive[1, b_i, u]:
                        continue
                    hp_rat = self.hp[1, b_i, u] / max(1e-6, self.max_hp[1, b_i, u])
                    if hp_rat < 0.55:
                        self.goal[1, b_i, u] = int(self.entry[b_i])
                    elif int(self.roles[1][u]) == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = tgt
                continue

            if arch == "hull_breach_backdoor":
                # Backdoor breach from perimeter: split toward sniper + core from opposite flanks
                for u in range(self.n1):
                    if not self.alive[1, b_i, u]:
                        continue
                    rid = int(self.roles[1][u])
                    if rid in (0, 2):
                        self.goal[1, b_i, u] = tgt
                    elif rid == 3 and adj:
                        self.goal[1, b_i, u] = adj[u % len(adj)]
                    else:
                        self.goal[1, b_i, u] = sniper_room
                continue

            for u in range(self.n1):
                if not self.alive[1, b_i, u]:
                    continue
                rid = int(self.roles[1][u])
                if arch == "rush_breach":
                    if rid == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    elif rid in (0, 2) or not adj:
                        self.goal[1, b_i, u] = tgt
                    else:
                        cur = int(self.at[1, b_i, u])
                        self.goal[1, b_i, u] = tgt if m.hops[cur, tgt] <= 1 else adj[u % len(adj)]
                elif arch == "stealth_flank":
                    if rid in (0, 3):
                        self.goal[1, b_i, u] = sniper_room
                    elif rid == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = tgt
                elif arch == "grenade_siege":
                    if rid in (0, 3) and adj and self.t < int(75 / self.dt):
                        self.goal[1, b_i, u] = adj[u % len(adj)]
                    elif rid == 1:
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = tgt
                else:  # sniper_poke
                    if rid in (0, 1):
                        p = self._pick_overwatch(b_i, tgt, int(self.at[1, b_i, u]))
                        self.goal[1, b_i, u] = p if p >= 0 else tgt
                    else:
                        self.goal[1, b_i, u] = self._pick_dry_choke(b_i, tgt, int(self.at[1, b_i, u]), tgt) if self.t < int(65 / self.dt) else tgt

    def _cover(self, side, now):
        """GuardCombatCover timers. Cover affects routing, never a damage multiplier."""
        cfg = self.tac[side]
        visible = self.in_contact[side] & self.alive[side] & self.live[:, None]
        until, since = self.cover_until[side], self.reload_since[side]
        dry = (visible & (self.mag.loaded[side] <= 0) & (self.mag.backup_loaded[side] <= 0) &
               ((self.mag.spares[side] > 0) | (self.mag.backup_spares[side] > 0)))
        done = np.isfinite(since) & ~dry
        until[done], since[done] = 0., np.inf
        start = dry & ~np.isfinite(since) & (now >= self.next_reload_cover[side])
        since[start] = now
        expired = dry & (now - since >= cfg["reloadCoverDuration"])
        self.next_reload_cover[side][expired] = now + 4.
        since[expired], until[expired] = np.inf, 0.
        until[np.isfinite(since)] = now + .4
        ready = visible & ~dry & (now >= until) & (now >= self.next_cover[side])
        neural = ready & (self.combat_act[side] == 2)
        low = ready & ~neural & ((self.hp[side] < cfg["lowHealthRatio"] * self.max_hp[side]) |
                                 (self.bleeding[side] >= cfg["heavyBleedThreshold"]))
        until[neural], self.next_cover[side][neural] = now + 1.8, now + 5.
        until[low], self.next_cover[side][low] = now + 2., now + 9.

    def _entry_wait(self, side, k, now):
        """N8+ confirmed entries wait for a second door for at most 1.5s."""
        idx = side, slice(None), slice(0, k)
        target = self.goal[idx]
        here = self.at[idx]
        since, retry = self.entry_since[idx], self.entry_retry[idx]
        eligible = ((target >= 0) & (target == self.personal_clue[idx]) & self.cue_confirmed[idx] &
                    (self.roles[side][:k] != 1) & (now - self.last_dmg_t[idx] >= 2.5) &
                    self.awake[idx] & ~self.in_contact[idx] & self.map.doors[here, target] & (now >= retry))
        # Use remaining travel to the middle of the crossing as door distance.
        distance = self.map.cost[here, target] * .5 - np.where(self.seg[idx] == target, self.travel[idx], 0.)
        near = eligible & (distance < 180.)
        partners = (eligible[:, None] & (here[:, None] != here[:, :, None]) &
                    (target[:, None] == target[:, :, None]))
        ready = (partners & near[:, None]).any(2)
        wait = near & partners.any(2) & ~ready
        changed = self.entry_target[idx] != target
        since[wait & (changed | ~np.isfinite(since))] = now
        release = (np.isfinite(since) & (~wait | (now - since >= 1.5))) | (near & ready)
        retry[release], since[release] = now + 2., np.inf
        self.entry_target[idx] = target
        return wait & ~release

    def _advance_units(self, side: int, now: float):
        m, r = self.map, self.rng
        k = self.n0 if side == 0 else self.n1
        self._cover(side, now)
        waiting = self._entry_wait(side, k, now) if self.tier >= 8 else None
        if side == 0 and not self.sparring:
            quiet = self.live[:, None] & self.alive[0] & ~self.awake[0]
            self.idle.update(now, quiet, self.at[0], m, self.retry[0] > now)
        for u in range(k):
            slot = (side, slice(None), u)
            self.final_t[slot] = np.maximum(0.0, self.final_t[slot] - self.dt)
            old = self.at[slot]
            goal = self.goal[slot]
            if side == 0 and not self.sparring:
                goal = np.where(self.awake[slot], goal, self.idle.goal[:, u])
            # Contact suspends patrol. A local cover move can still cross a
            # doorway, without becoming a neural reservation or a new order.
            contact = self.in_contact[slot] & self.awake[slot]
            melee = (self.melee[slot] & contact & (self.visual[slot] >= 0) & (self.throw_stun[slot] <= 0) &
                     (self.stall[slot] <= 0) & (self.fire[self.ep, old] <= 0) & (self.breach[self.ep, old] <= 0))
            steering, walked = self._shooting_move(side, u, old, melee)
            cover = self.cover_room[slot]
            cover[steering] = -1
            cover[old == cover] = -1
            taking_cover = self.cover_until[slot] > now
            reposition = contact & ~melee & ~steering & (cover < 0) & (taking_cover | (self.combat_rng.random(self.b) < self.move_chance))
            for b in np.flatnonzero(reposition):
                exits = [j for j in m.links[old[b]] if self.retry[side, b, u, j] <= now]
                if exits:
                    if taking_cover[b]:
                        point = self.last_xy[side, b, u]
                        cover[b] = max(exits, key=lambda j: np.linalg.norm(m.xy[j] - point))
                    else:
                        cover[b] = self.combat_rng.choice(exits)
            # Keep ordinary open-door pursuit when dry or pushing with a pistol.
            # Crossing never requires drawing the knife or blocking a shot.
            follow = (contact & self.follow_contact[slot] & (old != self.last_room[slot]) &
                      self.door_open[self.ep, old, self.last_room[slot]] & (self.throw_stun[slot] <= 0) &
                      (self.fire[self.ep, old] <= 0) & (self.breach[self.ep, old] <= 0))
            goal = np.where(steering, -1, np.where(follow, self.last_room[slot], np.where(contact, cover, goal)))
            goal = np.where(self.escape_until[slot] > now, self.escape_room[slot], goal)
            g = np.maximum(0, goal)
            active = self.live & self.alive[slot] & (goal >= 0) & (old != g) & m.reachable[old, g]
            nxt = np.where(active, m.next[old, g], old)
            la, lb = self.locked.T
            attempt = active & (((old == la) & (nxt == lb)) | ((old == lb) & (nxt == la)))
            self.known[slot] |= attempt
            hit_static = np.zeros(self.b, bool)
            if self.known[slot].any():
                if self.routes is None:
                    edges, self.route_index = np.unique(self.locked, axis=0, return_inverse=True)
                    self.routes = m.routes_without(edges)
                alt = self.routes[self.route_index, old, g]
                known = active & self.known[slot]
                nxt = np.where(known & (alt >= 0), alt, nxt)
                hit_static = known & (alt < 0)
            tactical = self.until[slot] > now
            xy = edge_xy(m, old, self.seg[slot], self.travel[slot])
            stuck = self.progress.stalled(now, active, goal, xy, tactical, slot)
            # Station orders use their own displacement watchdog, independent of
            # neural path-search results. A failed door interaction never resets it.
            unreachable = hit_static & ~tactical
            failed = active & (unreachable | stuck | (self.retry[side, self.ep, u, g] > now))
            if failed.any():
                delay = np.where(unreachable, 30., 20.)
                new = failed & (self.retry[side, self.ep, u, g] <= now)
                self.retry[side, new, u, g[new]] = now + delay[new]
                self.order_ready[side, failed, u] = now + 3.
                self.goal[side, failed, u] = self.watch[side, failed, u] = -1
                self.until[side, failed, u] = self.final_t[side, failed, u] = 0.
                self.has_issued[side, failed, u] = False
                self.next_patrol[side, failed, u] = now
                self.cover_room[side, failed, u] = -1
                if side == 0:
                    self.idle.goal[failed, u] = -1
                    self.cmd_probe_u[failed & (self.cmd_probe_u == u)] = -1
                active &= ~failed
            da, db = self.dyn_lock_a, self.dyn_lock_b
            hit_dyn = active & (self.dyn_lock_t > 0) & (((old == da) & (nxt == db)) | ((old == db) & (nxt == da)))
            # Per-unit neural G2 breach decision (or role default) for dynamic closed/welded doors
            rid = int(self.roles[side][u])
            want_breach = self.g2_breach[side, :, u] > 0.5
            can_breach = self.awake[slot] & (self.mag.loaded[slot] > 0) & (self.ammo[slot] > 0.25) & (want_breach | (rid in (2, 3)))
            breaching = hit_dyn & can_breach
            if breaching.any():
                self.dyn_lock_t = np.where(breaching, np.maximum(0.0, self.dyn_lock_t - 1.5 * self.dt), self.dyn_lock_t)
                for b in np.flatnonzero(breaching):
                    self._trigger((side, b, u), now)
                if side == 0:
                    self.metrics["breaches0"] += int(breaching.sum())
            hit_lock = hit_static | (hit_dyn & (self.dyn_lock_t > 0))
            # An operative door opens on approach. A window never becomes a solid
            # obstacle merely because the observer can see through it.
            closed = m.doors[old, nxt] & ~self.door_open[self.ep, old, nxt]
            inaccessible = active & ~hit_lock & closed & ~m.operable[old, nxt]
            if inaccessible.any():
                shoot = inaccessible & can_breach
                destroyed = np.zeros_like(shoot)
                for b in np.flatnonzero(shoot):
                    destroyed[b] = self._hit_door(self._trigger((side, b, u), now))
                bs = self.ep[destroyed]
                self.door_broken[bs, old[bs], nxt[bs]] = self.door_broken[bs, nxt[bs], old[bs]] = True
                self.door_open[bs, old[bs], nxt[bs]] = self.door_open[bs, nxt[bs], old[bs]] = True
                hit_lock |= inaccessible & ~destroyed
            crossing = active & ~hit_lock & m.operable[old, nxt]
            if waiting is not None:
                crossing &= ~waiting[:, u]
            bs = self.ep[crossing]
            self.door_open[bs, old[bs], nxt[bs]] = self.door_open[bs, nxt[bs], old[bs]] = True
            w = self.water[self.ep, old]
            f = self.fire[self.ep, old]
            br = self.breach[self.ep, old]
            slow = np.where((f > 0.25) | (br > 0.25), 0.70,
                   np.where((w > 0.25) & (self.water_safe[side, :, u] < 0.5), 0.62, 1.0))
            vert_edge = m.vertical[old, nxt]
            topo_mult = np.where(vert_edge, self.vert_spd_ratio, 1.0)
            stalled = self.stall[side, :, u] > 0
            if waiting is not None:
                stalled |= waiting[:, u]
            self.stall[side, :, u] = np.maximum(0.0, self.stall[side, :, u] - self.dt)
            probe_boost = np.where((side == 0) & (self.cmd_probe_u == u), 1.15, 1.0)
            sprint_boost = np.where(self.awake[slot], (1.0 + 0.18 * self.g2_run[slot]) * probe_boost, 1.)
            budget = self.speed[side, :, u] * sprint_boost * topo_mult * self.dt * r.uniform(0.80, 1.20, self.b) * slow * active * (~stalled) * (~hit_lock)
            direction = np.sign(m.xy[nxt, 0] - m.xy[old, 0])
            moving = (budget > 0) & (direction != 0) & ~contact & (self.personal_clue[slot] < 0)
            self.facing[slot][moving] = direction[moving]
            last_stride = self.stride[slot].copy()
            self.motion[slot] = footsteps(m, old, nxt, budget, w, self.stride[slot])
            self.stride[slot][steering] = last_stride[steering] + walked[steering]
            self.motion[slot] |= self.stride[slot] >= 65.
            self.stride[slot][self.motion[slot]] = 0.
            # A sighting can interrupt a crossing before arrival. Transfer the
            # interpolated position to local movement before clearing the route.
            # Otherwise stopping to aim snaps the shooter back to its waypoint.
            saved = self.interrupted_to[slot]
            stopped = contact & ~active & (self.travel[slot] > 0.)
            if stopped.any():
                b = self.ep[stopped]
                i = side, b, u
                room, dest = old[b], self.seg[i]
                saved[b] = dest
                self.interrupted_leg[i] = np.stack((self.local_x[i], self.local_y[i], self.travel[i]), axis=1)
                origin = m.pt_xy[room, self.at_slot[i]]
                entry = m.pt_xy[dest, self.entry_slot[room, dest]]
                fraction = np.clip(self.travel[i] / np.maximum(1., m.cost[room, dest]), 0., 1.)
                self.local_x[i] += fraction * (entry[:, 0] - origin[:, 0] - self.local_x[i])
                self.local_y[i] += fraction * (entry[:, 1] - origin[:, 1] - self.local_y[i])
            # Resume only an unchanged crossing after contact. A local step,
            # a cover order or a different exit starts from the new position.
            resume = active & ~contact & (saved == nxt)
            if resume.any():
                i = side, self.ep[resume], u
                self.seg[i] = saved[resume]
                self.local_x[i], self.local_y[i], self.travel[i] = self.interrupted_leg[i].T
            saved[active | (walked > 0.)] = -1
            same = self.seg[side, :, u] == nxt
            prog = np.where(same, self.travel[side, :, u], -self.travel[side, :, u]) + budget
            self.seg[side, :, u] = np.where(~active, old, np.where(prog < 0, self.seg[side, :, u], nxt))
            self.travel[side, :, u] = np.where(~active, 0.0, np.abs(prog))
            arr = active & (self.travel[side, :, u] >= m.cost[old, self.seg[side, :, u]])
            vert = arr & m.vertical[old, self.seg[side, :, u]]
            new_rm = np.where(arr, self.seg[side, :, u], old)
            seal = (arr & m.operable[old, new_rm] & ~self.door_broken[self.ep, old, new_rm] & self.door_open[self.ep, old, new_rm] &
                    (self.g2_seal[slot] > .5) & (taking_cover | (w > .25) | (f > .25) | (br > .25)))
            bs = self.ep[seal]
            self.door_open[bs, old[bs], new_rm[bs]] = self.door_open[bs, new_rm[bs], old[bs]] = False
            self.metrics["seals"] += len(bs)
            reached_g = arr & (new_rm == g) & self.awake[slot] & ~contact
            tgt_sl = np.minimum(self.g2_slot[side, :, u], m.pt_count[new_rm] - 1)
            # Non-neural rule/human attackers pick spread real waypoints instead of stacking slot 0
            if side == 1 and self.atk_archetype != "neural":
                tgt_sl = u % m.pt_count[new_rm]
            self.local_x[side, arr, u] = self.local_y[side, arr, u] = 0.
            self.at_slot[side, :, u] = np.where(reached_g, tgt_sl, np.where(arr, self.entry_slot[old, new_rm], self.at_slot[side, :, u]))
            # Real pixel settling time inside target room toward chosen .sub waypoint (<=70px instant, cap 2.0s)
            if reached_g.any():
                d_in = np.hypot(
                    m.pt_xy[new_rm, self.entry_slot[old, new_rm], 0] - m.pt_xy[new_rm, tgt_sl, 0],
                    m.pt_xy[new_rm, self.entry_slot[old, new_rm], 1] - m.pt_xy[new_rm, tgt_sl, 1],
                )
                settle = np.where(d_in <= 70.0, 0.0, np.clip(d_in / np.maximum(90.0, self.speed[side, :, u]), 0.35, 2.0))
                self.final_t[side, :, u] = np.where(reached_g, settle, self.final_t[side, :, u])
            elif arr.any():
                self.final_t[side, :, u] = np.where(arr, 0.0, self.final_t[side, :, u])
            self.prev_room[side, :, u] = np.where(arr, old, self.prev_room[side, :, u])
            self.at[side, :, u] = new_rm
            self.travel[side, :, u] = np.where(arr, 0.0, self.travel[side, :, u])
            self.stall[side, :, u] = np.where(vert, np.maximum(self.stall[side, :, u], 1.0),
                                     np.where(arr, np.maximum(self.stall[side, :, u], 0.5), self.stall[side, :, u]))
            idx = np.arange(self.b) * k + u
            if side == 0:
                self.blocked0[idx] = hit_lock
            else:
                self.blocked1[idx] = hit_lock
        self.ammo = self.mag.ratio

    def _store_g2(self, side: int, g2_dict: dict, k: int):
        """Store per-unit G2 head decisions [B, k] without team-average collapse."""
        def _mat(arr, as_int=False):
            a = np.asarray(arr)
            if len(a) == self.b:
                out = np.broadcast_to(a[:, None], (self.b, k)).copy()
            else:
                out = a.reshape(self.b, k)
            return np.clip(np.rint(out).astype(int), 0, K_SPACE - 1) if as_int else out.astype(np.float32)

        due = self.patrol_due(side)
        slot_key = "slot" if "slot" in g2_dict else "cover"
        self.g2_slot[side, :, :k][due] = _mat(g2_dict[slot_key], as_int=True)[due]
        self.g2_claim[side, :, :k][due] = _mat(g2_dict["claim"])[due]
        self.g2_run[side, :, :k][due] = _mat(g2_dict["run"])[due]
        self.g2_seal[side, :, :k][due] = _mat(g2_dict["seal"])[due]
        if "breach" in g2_dict:
            self.g2_breach[side, :, :k][due] = _mat(g2_dict["breach"])[due]

    def step(self, def_action, def_cmd, atk_action=None, g2_def=None, g2_atk=None, combat_def=None, combat_atk=None):
        """Advance one physics tick with independent patrol and combat clocks. Returns (def_r[n0*B], atk_r[n1*B])."""
        m, r, now = self.map, self.rng, self.t * self.dt
        tick_active = self.live.copy()
        self._set_combat(0, combat_def)
        if self.atk_archetype == "grenade_siege" and combat_atk is None:
            # Scripted sieges spend real throwables under the same safety checks.
            legal = self.combat_features(1)[1]
            combat_atk = np.where(legal[:, 3], 3, -1)
        self._set_combat(1, combat_atk)

        # Normalize def_action to [B, n0] (supports both full-roster [n0*B] and legacy leader-only [B])
        if len(def_action) == self.b:
            def_mat = np.broadcast_to(def_action[:, None], (self.b, self.n0)).copy()
        else:
            def_mat = def_action.reshape(self.b, self.n0)
        leader_act = def_mat[:, 0]

        # 1. Team0 Leader commits neural goal & CommandHead dispatches tactical overrides; idle specialists use own neural brain
        done0 = (self.until[0, :, 1:self.n0] > 0) & (
            ((self.at[0, :, 1:self.n0] == self.goal[0, :, 1:self.n0]) & (self.watch[0, :, 1:self.n0] < 0)) |
            (now >= self.until[0, :, 1:self.n0])
        )
        self.order_ready[0, :, 1:self.n0][done0] = now + .75
        self.until[0, :, 1:self.n0][done0] = 0.
        self.watch[0, :, 1:self.n0][done0] = -1
        self.goal[0, :, 1:self.n0][done0] = -1
        self.cmd_probe_u[self.until[0, self.ep, np.maximum(0, self.cmd_probe_u)] <= now] = -1

        if def_cmd is None:
            def_cmd = np.where((self.clue[0] >= 0) & self.confirmed[0], 2, 0)
        def_cmd = np.where(self.last_seen_t[0, :, 0] == now, 2, def_cmd)
        direct = (self.visual[0, :, 0] >= 0) & (now >= self.next_command)
        self.next_command[direct] = now + 1.5
        dispatch = tick_active & self.awake[0, :, 0] & (direct | (self.patrol_due(0)[:, 0] &
                                                                (self.sparring | (self.clue[0] >= 0))))
        for b_i in np.flatnonzero(dispatch):
            d = int(def_cmd[b_i])
            idle = [u for u in range(1, self.n0) if self.linked[0, b_i, 0, u] and not self.in_contact[0, b_i, u] and
                    now >= max(self.until[0, b_i, u], self.order_ready[0, b_i, u])]
            tgt = int(self.clue[0, b_i])
            if tgt < 0:
                tgt = int(leader_act[b_i])
                if tgt == self.at[0, b_i, 0] and self.final_t[0, b_i, 0] <= 0:
                    tgt = -1
            assigned = orders(m, d, tgt, self.core[b_i], self.at[0, b_i], idle,
                              self.roles[0] == 1, self.retry[0, b_i] > now,
                              lambda t, c: self._pick_overwatch(b_i, t, c),
                              lambda t, c: self._pick_dry_choke(b_i, t, c, self.core[b_i]))
            for u, goal, watch in assigned:
                self.goal[0, b_i, u], self.watch[0, b_i, u] = goal, watch
                self.until[0, b_i, u] = now + 9. + .35 * (u % 7)
                self.final_t[0, b_i, u] = 0.
                if d == 1:
                    self.cmd_probe_u[b_i] = u
            self.metrics[("cmdHold", "cmdPush", "cmdConverge", "cmdOverwatch")[d]] += len(assigned)

        if g2_def is not None:
            self._store_g2(0, g2_def, self.n0)
        if g2_atk is not None:
            self._store_g2(1, g2_atk, self.n1)
        self._commit(0, def_mat, now, self.issued0, self.deadline0, self.last_gap0)
        if self.atk_archetype == "neural" and atk_action is not None:
            self._commit(1, atk_action.reshape(self.b, self.n1), now, self.issued1, self.deadline1, self.last_gap1)
        elif self.ep_replay is not None:
            self._replay_events(now)
        elif self.t % round(1.5 / self.dt) == 0:
            self._human_attacker_goals(now)
        self._decision_xy = None
        self.steps += tick_active
        return self._substep()

    def _commit(self, side, actions, now, issued, deadline, last_gap):
        """Slot zero without a valid goal is a wait, never a new reservation."""
        m = self.map
        k = actions.shape[1]
        xy, at = self.unit_world_xy(side)
        idx = (side, slice(None), slice(0, k))
        proposed = actions.flatten()
        rows = np.arange(len(at))
        due = self.patrol_due(side)
        free = due.ravel()
        self.metrics["patrolDecisions"] += int(free.sum())
        self.last_patrol[idx][due] = now
        self.planned_clue[idx][due] = self.personal_clue[idx][due]
        self.planned_room[idx][due] = self.at[idx][due]
        period = (.20 if self.tier >= 8 else .55 if self.tier >= 6 else 1.20) + self.actor_id[idx] % 7 / 60.
        # Carry fractional deadlines across ticks. Preemptions start a new period.
        prior = self.next_patrol[idx]
        start = np.where((prior <= now) & (now - prior < self.dt), prior, now)
        prior[due] = (start + period)[due]
        available = self.retry[idx].reshape(-1, self.n)[rows, np.maximum(0, proposed)] <= now
        valid = (proposed >= 0) & available & ((proposed != at) | (self.final_t[idx].ravel() > 0.))
        previous = self.goal[idx].flatten()
        goal = np.where(free, np.where(valid, proposed, -1), previous)
        goal[(~self.awake[idx].ravel() & free) | self.in_contact[idx].ravel()] = -1
        changed = (goal != previous) | (free & (now >= deadline))
        issued[changed] = now
        deadline[changed] = now + 6.
        self.final_t[idx] = np.where(changed.reshape(actions.shape), 0., self.final_t[idx])
        self.goal[idx] = goal.reshape(actions.shape)
        self.has_issued[idx] = self.goal[idx] >= 0
        safe = np.maximum(0, goal)
        sl = np.minimum(self.g2_slot[idx].ravel(), m.pt_count[safe] - 1)
        delta = xy - m.pt_xy[safe, sl]
        last_gap[free] = np.hypot(delta[free, 0], delta[free, 1])

    def _gun(self, i):
        return self.armament[i][int(self.mag.secondary[i])]

    def _spend(self, i, count):
        capacity = self._gun(i).capacity
        remaining = round(self.mag.loaded[i] * capacity)
        fired = int(min(count, remaining))
        self.mag.loaded[i] = (remaining - fired) / capacity
        self.metrics["roundsFired"] += fired
        return fired

    def _trigger(self, i, start, ready=0.):
        # Integrate XML reload (seconds between shots) on [start, start+dt).
        # Never bank unused shots while facing a wall, reloading or out of sight.
        if self.melee[i] or (i[0] == 1 and self.ep_replay is not None and self.replay_actors[i[1], i[2]]):
            return 0
        gun = self._gun(i)
        t = max(start, ready, self.next_round[i])
        limit = start + self.dt
        if t >= limit - 1e-8 or self.mag.loaded[i] <= 0:
            return 0
        if gun.interval >= .4:  # Slow single-shot weapons already have their own recovery.
            fired = self._spend(i, 1)
            self.next_round[i] = t + gun.interval
            return fired
        if t >= self.burst_end[i] - 1e-8:
            # Nonempty half-second windows span ~1.5 s. Account for the
            # partially occupied boundary samples within the three-second cycle.
            self.burst_end[i] = t + self.burst_length
        stop = min(limit, self.burst_end[i])
        count = int(np.ceil((stop - t - 1e-8) / gun.interval))
        fired = self._spend(i, count)
        self.next_round[i] = t + gun.interval * fired
        if self.next_round[i] >= self.burst_end[i] - 1e-8:
            self.next_round[i] = max(self.next_round[i], self.burst_end[i] + (3. - self.burst_length))
        return fired

    def _hit_door(self, rounds):
        return rounds > 0 and self.combat_rng.random() < 1. - (1. - min(1., self.hit_chance)) ** rounds

    def _resolve_fire(self, i, target, xy, count, accuracy=1.):
        gun = self._gun(i)
        side, b, u = i
        other, _, v = target
        distance = float(np.linalg.norm(xy[side][b, u] - xy[other][b, v]))
        # Project the cone onto an approximate 60 cm wide silhouette. Topology
        # and cover change exposure, never the power of an individual projectile.
        radius = distance * np.tan(np.deg2rad(gun.spread * .5))
        probability = min(1., self.hit_chance * accuracy * min(1., 30. / max(1., radius)))
        wet = max(self.water[b, self.at[i]], self.water[b, self.at[target]]) > .8
        scale = gun.falloff(distance, wet)
        for _ in range(self.shot_rng.binomial(count * gun.pellets, probability)):
            # Approximate projected limb areas; shots on the same limb share plate wear.
            roll = 0. if self.simple_physics else self.shot_rng.random()
            limb = ("torso" if roll < .55 else "leftarm" if roll < .65 else "rightarm" if roll < .75 else
                    "leftthigh" if roll < .8 else "rightthigh" if roll < .85 else
                    "leftleg" if roll < .89 else "rightleg" if roll < .93 else "head")
            armor = self.armor[target]
            damage, bleed = armor.impact(gun, limb, self.shot_rng, scale, self.smoke[b, self.at[target]] > .1,
                                         simple=self.simple_physics)
            if armor.corrections:
                self.recovering.add(target)
            damage *= self.ballistic_scale
            self.hp[target] -= damage
            self.weapon_loss[target] += damage
            self.weapon_bleed[target] += bleed
            self.metrics["impacts"] += 1

    def _dispatch_combat(self, side, b, rooms, opponents, engaged, xy, sight, now):
        """Recheck the selected action after movement, without finding a new hidden target."""
        if not self.has_combat_head[side]:
            return
        opp = 1 - side
        for rm, units in rooms.items():
            for u in units:
                i = side, b, u
                act, target = self.combat_act[i], self.aim_room[i]
                if act not in (3, 4, 5) or target < 0 or self.throw_stun[i] > 0:
                    continue
                smoke = self.smoke[b, rm] > .1 or self.smoke[b, target] > .1
                if act in (3, 4):
                    v = self.aim_target[i]
                    if v < 0 or self.visual[i] != v or not sight[side][b, u, v] or v not in opponents.get(target, ()):
                        continue
                    point = xy[opp][b, v]
                    dist = np.linalg.norm(xy[side][b, u] - point)
                    if not self._throw_safe(side, b, u, target, point, dist, now, xy[side][b])[act - 3]:
                        continue
                    # RangedWeapon.Use charges only during a valid command.
                    # Until release an interrupted throw spends neither the item nor the room cooldown.
                    inventory = self.grenades[i]
                    if act == 4:
                        grenade = grenade_profile("deep_m18_weapon")
                    else:
                        grenade = inventory[0] if inventory else grenade_profile("deep_f1_weapon")
                    engaged[u] = True
                    slot = (*i, act - 3)
                    self.charging[slot] = True
                    self.throw_charge[slot] += self.dt
                    if self.throw_charge[slot] + 1e-6 < grenade.charge:
                        continue
                    if self.weapon_control[i]:
                        self.next_combat[i] = now
                        self.combat_act[i] = -1
                    self.metrics["throws"] += 1
                    self.throw_charge[slot] = 0.
                    if act == 3:
                        self.grenades[i] = inventory[1:]
                        self.frags[i] -= 1
                        self.frag_cd[side, b, target] = now
                        self.live_grenades.append((now + grenade.fuse, b, side, target, point.copy(), grenade, None))
                    else:
                        self.smokes[i] -= 1
                        self.smoke_cd[side, b, target] = now
                        self.smoke[b, target] = max(self.smoke[b, target], 10.)
                    continue
                if (self.aim_target[i] >= 0 or self.visual[i] >= 0 or self.mag.loaded[i] <= 0 or
                        self.ammo[i] <= .25 or sight[side][b, u].any()):
                    continue
                layers = self.map.hops[rm, target]
                point = self.aim_xy[i]
                if self.aim_heat[i]:
                    if (not self.has_thermal[i] or self.thermal_room[i] != target or
                            not 1 <= layers <= self.high_pen_layers[i] or
                            not self._safe_line(side, b, u, point, xy[side][b], 110.)):
                        continue
                    # A heat signature alone cannot establish identity. Require recent
                    # personal or squad visual evidence near one unambiguous reading.
                    reports = (now - self.last_seen_t[side, b] <= 1.8) & self.alive[side, b]
                    reports &= self.receive[side, b, u] | (np.arange(self.m) == u)
                    anchors = self.last_xy[side, b, reports].copy()
                    remote = np.flatnonzero(reports) != u
                    anchors[remote] = np.rint(anchors[remote] / 200.) * 200.
                    matches = [v for v in opponents.get(target, ()) if
                               (np.linalg.norm(anchors - xy[opp][b, v], axis=1) <= 150.).any() and
                               np.array_equal(np.rint(xy[opp][b, v] / 280.) * 280., point)]
                    if len(matches) != 1:
                        continue
                    victims = matches
                else:
                    window = self.tac[side]["suppressWindow"]
                    if (rm != target or self.last_room[i] != target or self.mag.loaded[i] <= .3 or
                            not self._safe_line(side, b, u, point, xy[side][b]) or
                            now - self.lost_at[i] >= (max(window, 2.5) if smoke else window) or
                            now - self.burst_at[i] >= (1.8 if smoke else .6)):
                        continue
                    self.burst_at[i] = min(self.burst_at[i], now)
                    victims = [v for v in opponents.get(target, ()) if np.linalg.norm(xy[opp][b, v] - point) <= 140.]
                fired = self._trigger(i, now - self.dt)
                if not fired:
                    continue
                engaged[u] = True
                self.heat[b, target] = max(self.heat[b, target], .8)
                # Suppression spends ammunition even if the last observed point is empty.
                if not victims:
                    continue
                self._resolve_fire(i, (opp, b, victims[0]), xy, fired,
                                   1. / layers if self.aim_heat[i] else .5)
                for v in victims:
                    self.stall[opp, b, v] = max(self.stall[opp, b, v], .55)
                    self.suppressed_t[opp, b, v] = max(self.suppressed_t[opp, b, v], 1.8)

    def _double_stack(self, xy):
        for side, k in ((0, self.n0), (1, self.n1)):
            i = side, slice(None), slice(0, k)
            delta = xy[side][:, :, None] - xy[side][:, None]
            facing = np.sign(self.last_xy[i][..., 0] - xy[side][..., 0])
            behind = delta[..., 0] * facing[..., None]
            near = ((np.abs(delta[..., 1]) < 60.) & (behind >= 40.) &
                    (behind <= self.tac[side]["doubleStackMaxDist"]))
            self.crouched[i] = self.in_contact[i] & (near & self.in_contact[i][:, None]).any(2)

    def _clear_shot(self, side, b, u, point, allies):
        line = point - allies[u]
        length = line @ line
        if length < 1.:
            return True
        delta = allies - allies[u]
        t = delta @ line / length
        offset = delta - t[:, None] * line
        block = self.alive[side, b, :len(allies)] & ~self.crouched[side, b, :len(allies)]
        return not (block & (t > 0.) & (t < 1.) & ((offset**2).sum(1) < 30.**2)).any()

    def _grenade_effects(self, now, xy):
        # A released grenade persists even if its thrower falls or switches gear.
        pending = []
        for when, b, side, room, point, grenade, hit in self.live_grenades:
            if not self.live[b]:
                continue
            if when > now + 1e-6:
                pending.append((when, b, side, room, point, grenade, hit))
            else:
                self.heat[b, room] = 1.
            for team in (0, 1):
                for u, pos in enumerate(xy[team][b]):
                    i = team, b, u
                    here = self.at[i]
                    if not self.alive[i] or (here != room and not self.door_open[b, here, room]):
                        continue
                    distance = np.linalg.norm(pos - point)
                    if when > now + 1e-6:
                        # GuardSystem.FindGrenadeThreat and GuardController.ChooseAwayPoint.
                        if distance >= 460. or (team == 1 and self.ep_replay is not None and self.replay_actors[b, u]):
                            continue
                        exits = [j for j in self.map.links[here] if self.fire[b, j] <= 0 and self.breach[b, j] <= 0
                                 and (self.door_open[b, here, j] or self.map.operable[here, j])]
                        self.escape_room[i] = max([here, *exits], key=lambda j: np.linalg.norm(self.map.centers[j] - point))
                        self.escape_until[i] = now + .6
                        self.throw_stun[i] = max(self.throw_stun[i], .6)
                    elif team != side and distance < grenade.radius:
                        armor = self.armor[i]
                        damage, stun = armor.explosion(grenade, distance, direct=i == hit)
                        if armor.corrections:
                            self.recovering.add(i)
                        self.weapon_loss[i] += damage
                        self.hp[i] -= damage
                        self.throw_stun[i] = max(self.throw_stun[i], stun)
        self.live_grenades = pending

    def _treat_injuries(self, active, now, previous):
        # Approximate normalized wounds. Bleeding, blood loss and oxygen are separate
        # from vitality, and every treatment costs a finite inventory item.
        for side, hp in enumerate(previous):
            i = side, slice(None), slice(0, hp.shape[1])
            alive = self.alive[i] & active[:, None]
            surviving = alive | (self.unconscious[i] & active[:, None])
            wound = np.maximum(0., hp - self.hp[i]) * alive
            # Armor correction causes blunt injury, not an automatic bleeding wound.
            self.bleeding[i] += np.maximum(0., wound - self.weapon_loss[i]) * 100. + self.weapon_bleed[i]
            # AfflictionBleeding.Update and Content/Afflictions.xml. Model one
            # aggregate bleed pool and charge only the change in vitality penalty.
            self.bleeding[i] = np.minimum(100., self.bleeding[i])
            self.blood_loss[i] = np.clip(self.blood_loss[i] + (self.bleeding[i] / 60. - .1) * self.dt * surviving, 0., 100.)
            self.bleeding[i] = np.maximum(0., self.bleeding[i] - .1 * self.dt * surviving)
            self.incapacitated[i] |= alive & ((self.oxygen[i] <= 0) | (self.blood_loss[i] >= 100.))
            conscious = alive & (self.hp[i] > 0.) & ~self.incapacitated[i]
            need = (self.hp[i] < self.tac[side]["healHpThreshold"] * self.max_hp[i]) | (self.bleeding[i] >= 15.)
            heal = (conscious & need & (self.visual[i] < 0) & (now >= self.next_heal[i]) &
                    (self.medicine[i] > 0) & (self.tier >= 6))
            if heal.any():
                self.medicine[i][heal] -= 1
                self.next_heal[i][heal] = now + 6.
                self.kit_until[i][heal] = now + self.kit_duration[i][heal]
                bandage = heal & (self.kit_duration[i] == 0)
                self.bleeding[i][bandage] = np.maximum(0., self.bleeding[i][bandage] - 15.)
                recovery = self.acal.get("recoveryPerRestSecond", .006793) * 6.
                self.hp[i][bandage] = np.minimum(self.max_hp[i][bandage], self.hp[i][bandage] + recovery)
                self.metrics["heals"] += int(heal.sum())
            treating = surviving & (now < self.kit_until[i])
            if treating.any():
                self.bleeding[i][treating] = np.maximum(0., self.bleeding[i][treating] - self.kit_clot[i][treating] * self.dt)
                self.hp[i][treating] = np.minimum(self.max_hp[i][treating],
                                                 self.hp[i][treating] + self.kit_heal[i][treating] * self.dt)
            penalty = np.interp(self.blood_loss[i], (5., 45., 100.), (0., .75, 2.)) + .1 * self.bleeding[i] / self.vitality[i]
            self.hp[i] -= (penalty - self.blood_penalty[i]) * surviving
            self.blood_penalty[i] = penalty
            # A negative vitality sample can recover while the round continues.
            # Inactive slots and terminal injuries can never re-enter the fight.
            viable = surviving & ~self.incapacitated[i] & (self.hp[i] > -self.max_hp[i])
            self.unconscious[i][active] = (viable & (self.hp[i] <= 0.))[active]
            self.alive[i][active] = (viable & (self.hp[i] > 0.))[active]

    def _substep(self):
        m, r, now = self.map, self.rng, self.t * self.dt
        active = self.live.copy()
        self.elapsed[active] += self.dt
        # DDA armor injuries and head trauma decay independently of bleeding.
        for i in tuple(self.recovering):
            if (self.alive[i] or self.unconscious[i]) and active[i[1]]:
                restored = self.armor[i].recover(self.dt, self.ballistic_scale)
                self.hp[i] = min(self.max_hp[i], self.hp[i] + restored)
                if self.armor[i].corrections:
                    continue
            self.recovering.remove(i)
        prev_alive0 = self.alive[0, :, :self.n0].copy()
        prev_alive1 = self.alive[1, :, :self.n1].copy()
        prev_hp0 = self.hp[0, :, :self.n0].copy()
        prev_hp1 = self.hp[1, :, :self.n1].copy()

        self.weapon_loss.fill(0.)
        self.weapon_bleed.fill(0.)
        exhausted = ((self.mag.loaded <= 0) & (self.mag.backup_loaded <= 0) &
                     (self.mag.spares == 0) & (self.mag.backup_spares == 0))
        # The primary can be holstered after a manual swap. Only an explicit
        # melee command may override a loaded primary, never the 100px bonus.
        primary_loaded = np.where(self.mag.secondary, self.mag.backup_loaded, self.mag.loaded) > 0
        manual = self.weapon_control & (self.combat_act >= 0)
        # The dry rifle is already demoted during weapon selection, even before
        # the swap finishes. Compare the knife with the remaining loaded pistol.
        sidearm = self.mag.secondary | (self.mag.backup_loaded > 0)
        automatic = ~primary_loaded & (self.close_melee | exhausted | (sidearm & self.knife_before_backup))
        self.follow_contact = self.knife & automatic & ~manual & (exhausted | (self.combat_act == 1))
        self.melee = self.knife & self.melee_reachable & (self.visual >= 0) & np.where(
            manual, self.combat_act == 8, automatic)
        if self.ep_replay is not None:
            self.melee[1, :, :self.n1] &= ~self.replay_actors
            self.follow_contact[1, :, :self.n1] &= ~self.replay_actors
        ammo_before = self.mag.loaded.copy()
        self._advance_units(0, now)
        self._advance_units(1, now)
        xy = self._positions()
        for side in (0, 1):
            self._links(side, xy[side])
        self.t += 1
        end = self.t * self.dt

        # Full-roster independent memory updates + per-unit G2.coop Reserve claim deconfliction
        self.claimed_by.fill(0)
        coop_r = np.zeros((2, self.b), dtype=np.float32)
        for side, k, own, peer, claim in (
            (0, self.n0, self.own0, self.peer0, self.claim0),
            (1, self.n1, self.own1, self.peer1, self.claim1),
        ):
            alive = self.alive[side, :, :k] & active[:, None]
            rooms = self.at[side, :, :k]
            goals = np.where(self.g2_claim[side, :, :k] > .5, self.goal[side, :, :k], -1)
            sent = self.radio[side].due(end, alive, rooms, goals)
            ep, u = np.nonzero(alive)
            own[ep * k + u, rooms[ep, u]] = end
            reserved = alive & (goals >= 0)
            ep, u = np.nonzero(reserved)
            np.add.at(self.claimed_by[side], (ep, goals[ep, u]), 1)
            # Every delivery writes the same timestamp, including duplicate claims.
            delivered = sent[:, None, :] & self.patrol_link[side, :, :k, :k]
            diag = np.arange(k)
            delivered[:, diag, diag] = False
            ep, v, u = np.nonzero(delivered)
            peer[ep * k + v, rooms[ep, u]] = end
            ep, v, u = np.nonzero(delivered & reserved[:, None, :])
            claim[ep * k + v, goals[ep, u]] = end
            distinct = (self.claimed_by[side] >= 1).sum(1)
            dups = np.maximum(0, self.claimed_by[side] - 1).sum(1)
            coop_r[side] = np.where((distinct >= 2) & (dups == 0), 0.025, 0.0) - 0.020 * np.minimum(2, dups)
            if side == 0:
                self.metrics["coopDistinct0"] += float(distinct[active].sum())
                self.metrics["coopDup0"] += float(dups[active].sum())

        # Resolve variable-size combined-arms combat, Crossfire, Bottleneck, Smoke/Thermal, Door Seal, Overwatch, CombatHead
        self.heat = np.maximum(0.0, self.heat - self.dt / 8.0)
        self.smoke = np.maximum(0.0, self.smoke - self.dt)
        self.dyn_lock_t = np.maximum(0.0, self.dyn_lock_t - self.dt)
        self.throw_stun = np.maximum(0.0, self.throw_stun - self.dt)
        self.suppressed_t = np.maximum(0.0, self.suppressed_t - self.dt)
        self.launched.fill(False)
        self.charging.fill(False)
        if self.live_grenades:
            self._grenade_effects(end, xy)
        # Only visible, aimed and unobstructed targets can receive direct fire.
        sight = [self._sight(side, xy)[3] for side in (0, 1)]
        ow_cross0 = np.zeros(self.b)
        ow_cross1 = np.zeros(self.b)
        flank0 = np.zeros(self.b)
        flank1 = np.zeros(self.b)
        crossfire0 = np.zeros(self.b)
        space_spread0 = np.zeros(self.b)

        # Each shooter retains their own acquired target for the current burst.
        # Both teams fire before casualties are adjudicated.
        self._double_stack(xy)
        if self.ep_replay is not None:
            self._fire_replay()
        for b_i in np.flatnonzero(active):
            rooms0, rooms1 = {}, {}
            for u in range(self.n0):
                if self.alive[0, b_i, u]:
                    rooms0.setdefault(int(self.at[0, b_i, u]), []).append(u)
            for u in range(self.n1):
                if self.alive[1, b_i, u]:
                    rooms1.setdefault(int(self.at[1, b_i, u]), []).append(u)
            engaged0 = [False] * self.n0
            engaged1 = [False] * self.n1

            self._dispatch_combat(0, b_i, rooms0, rooms1, engaged0, xy, sight, end)
            self._dispatch_combat(1, b_i, rooms1, rooms0, engaged1, xy, sight, end)

            for side, rooms, enemies, engaged, ow in ((0, rooms0, rooms1, engaged0, ow_cross0),
                                                      (1, rooms1, rooms0, engaged1, ow_cross1)):
                opp = 1 - side
                for rm, units in rooms.items():
                    if side == 0 and rm in enemies:
                        entries = {self.prev_room[side, b_i, u] for u in units} - {rm}
                        crossfire0[b_i] = max(crossfire0[b_i], len(entries) >= 2)
                        pts = xy[side][b_i, units]
                        space_spread0[b_i] = max(space_spread0[b_i], np.ptp(pts[:, 0]) >= 140.)
                    for u in units:
                        i = side, b_i, u
                        v = self.visual[i]
                        recorded = side == 1 and self.ep_replay is not None and self.replay_actors[b_i, u]
                        armed = self.replay_shots[b_i, u] > 0 if recorded else self.mag.loaded[i] > 0
                        if (v < 0 or engaged[u] or not sight[side][b_i, u, v] or end < self.fire_at[i] or
                                self.throw_stun[i] > 0):
                            continue
                        target = opp, b_i, v
                        trm = self.at[target]
                        if manual[i] and self.combat_act[i] in (3, 4, 6, 7):
                            continue
                        if not armed or self.melee[i]:
                            if self.melee[i] and rm == trm and end >= self.knife_at[i]:
                                reach, reload, *_ = knife_profile()
                                if np.linalg.norm(xy[side][b_i, u] - xy[opp][b_i, v]) <= reach:
                                    cut, bleed = self.armor[target].slash(self.knife_power[i], self.simple_physics)
                                    self.hp[target] -= cut
                                    self.weapon_loss[target] += cut
                                    self.weapon_bleed[target] += bleed
                                    self.knife_at[i] = end + reload
                                    if self.weapon_control[i]:
                                        self.next_combat[i] = end
                                    self.metrics["knifeHits"] += 1
                            continue
                        if rm != trm and not self.door_open[b_i, rm, trm]:
                            # A breach spends ammunition on the obstacle, never on the target behind it.
                            if (m.doors[rm, trm] and self.g2_breach[i] > .5 and self.ammo[i] > .25 and
                                    self.fire[b_i, trm] < .25 and self.breach[b_i, trm] < .25):
                                fired = self.replay_shots[b_i, u] if recorded else self._trigger(i, now, self.fire_at[i])
                                if self._hit_door(fired):
                                    self.door_open[b_i, rm, trm] = self.door_open[b_i, trm, rm] = True
                                    self.door_broken[b_i, rm, trm] = self.door_broken[b_i, trm, rm] = True
                            continue
                        if not self._clear_shot(side, b_i, u, xy[opp][b_i, v], xy[side][b_i]):
                            continue
                        if not recorded and self.launcher[i] is not None:
                            # A single loaded HE round has priority over the rifle.
                            # Resolve its point hit once, with separate radial fragments.
                            hit = target if self.shot_rng.random() < self.hit_chance else None
                            point = xy[opp][b_i, v].copy()
                            self.live_grenades.append((end, b_i, side, trm, point, self.launcher[i], hit))
                            self.launcher[i] = None
                            self.launched[i] = True
                            self.next_round[i] = end + .5  # TryArm resets aim on a weapon change.
                            self.metrics["roundsFired"] += 1
                            self.metrics["launcherShots"] += 1
                            continue
                        fired = self.replay_shots[b_i, u] if recorded else self._trigger(i, now, self.fire_at[i])
                        if not fired:
                            continue
                        self.heat[b_i, trm] = 1.
                        if rm != trm and self.roles[side][u] == 1:
                            ow[b_i] = 1.
                        topology = (1. if m.wide[trm] else self.narrow_dmg_mult)
                        if len(m.links[trm]) >= 3:
                            topology *= self.hub_dmg_mult
                        self._resolve_fire(i, target, xy, fired, topology)

            if rooms1:
                e_rm = next(iter(rooms1))
                near0 = {int(self.at[0, b_i, u]) for u in range(self.n0) if self.alive[0, b_i, u] and m.hops[self.at[0, b_i, u], e_rm] <= 1}
                if len(near0) >= 2:
                    flank0[b_i] = 1.0
            if rooms0:
                d_rm = next(iter(rooms0))
                near1 = {int(self.at[1, b_i, u]) for u in range(self.n1) if self.alive[1, b_i, u] and m.hops[self.at[1, b_i, u], d_rm] <= 1}
                if len(near1) >= 2:
                    flank1[b_i] = 1.0

        self.throw_charge = np.maximum(0., self.throw_charge - self.dt * ~self.charging)
        self.shot = self.launched | (self.mag.loaded < ammo_before)
        before_swap = self.mag.secondary.copy()
        before_dry = self.mag.loaded <= 0
        handling = self.alive & active[None, :, None] & ~self.shot
        # Reevaluate an empty gun against a visible, unreachable target. A
        # loaded alternative takes precedence over starting a fresh reload.
        swap = (handling & ~manual & before_dry & (self.mag.backup_loaded > 0) &
                (self.visual >= 0) & ~self.melee_reachable)
        if self.ep_replay is not None:
            swap[1, :, :self.n1] &= ~self.replay_actors
        self.mag.swap(swap)
        self.metrics["weaponSwitches"] += int(swap.sum())
        self.mag.advance(self.dt, handling, manual, self.combat_act == 7)
        self.metrics["reloads"] += int((before_dry & (self.mag.loaded > 0) & (before_swap == self.mag.secondary)).sum())
        for i in zip(*np.nonzero(before_swap != self.mag.secondary)):
            self.high_pen_layers[i] = self._gun(i).layers
            self.area_weapon[i] = self._gun(i).pellets > 1
            self.next_round[i] = self.burst_end[i] = end
        self.ammo = self.mag.ratio
        for side, hp in enumerate((prev_hp0, prev_hp1)):
            damaged = self.hp[side, :, :hp.shape[1]] < hp - .002
            self.last_dmg_t[side, :, :hp.shape[1]][active[:, None] & damaged] = end
        haz_team = np.zeros((2, self.b))
        for side, k in ((0, self.n0), (1, self.n1)):
            h_sum = np.zeros(self.b)
            for u in range(k):
                rm = self.at[side, :, u]
                up_dry = np.where(m.pt_v[rm, self.at_slot[side, :, u]] >= 0.25, 0.65, 1.0)
                w = self.water[self.ep, rm] * (1.0 - self.water_safe[side, :, u]) * up_dry
                f = self.fire[self.ep, rm]
                br = self.breach[self.ep, rm]
                h = np.maximum(np.maximum(f, br), w) * self.alive[side, :, u] * active
                h_sum += h
                exposed = self.alive[side, :, u] & active
                delta = np.where(w > .8, -5., 10.) * self.dt * exposed
                self.oxygen[side, :, u] = np.clip(self.oxygen[side, :, u] + delta, 0., 100.)
                self.hp[side, :, u] -= 0.08 * np.maximum(f, br) * self.alive[side, :, u] * active * self.dt
            haz_team[side] = h_sum / max(1, k)

        self._treat_injuries(active, end, (prev_hp0, prev_hp1))
        # Referee-only calibration counters, in the same normalized units as
        # ArenaProbe. Never expose them to any policy or use them in rewards.
        for side, hp in enumerate((prev_hp0, prev_hp1)):
            k = hp.shape[1]
            cap = self.max_hp[side, :, :k]
            remaining = np.where(self.alive[side, :, :k], self.hp[side, :, :k], 0.)
            was_alive = prev_alive0 if side == 0 else prev_alive1
            loss = np.maximum(0., hp - remaining) * was_alive / cap
            self.metrics["hpLost"] += float(loss[active].sum())
        alive0_cnt = self.alive[0, :, :self.n0].sum(1)
        alive1_cnt = self.alive[1, :, :self.n1].sum(1)
        # Compare against the same 30-frame sample boundaries and rounded HP as arenastate.
        if self.t % round(.5 / self.dt) == 0:
            down = alive0_cnt + alive1_cnt < self.n0 + self.n1
            hurt = (self.hp < .995 * self.max_hp).any(axis=(0, 2))
            self.first_injury[active & (down | hurt)] = np.minimum(self.first_injury[active & (down | hurt)], end)
            self.first_down[active & down] = np.minimum(self.first_down[active & down], end)
        # Don't reward repeatedly downing the same opponent after a recovery.
        down0 = prev_alive0 & ~self.alive[0, :, :self.n0]
        down1 = prev_alive1 & ~self.alive[1, :, :self.n1]
        kills0 = (down1 & ~self.down_credited[1, :, :self.n1]).sum(1)
        kills1 = (down0 & ~self.down_credited[0, :, :self.n0]).sum(1)
        self.down_credited[0, :, :self.n0] |= down0
        self.down_credited[1, :, :self.n1] |= down1
        dmg0 = np.maximum(0.0, prev_hp1 - np.maximum(0.0, self.hp[1, :, :self.n1])).sum(1)
        dmg1 = np.maximum(0.0, prev_hp0 - np.maximum(0.0, self.hp[0, :, :self.n0])).sum(1)

        def_won = active & (alive1_cnt == 0)  # ArenaProbe checks team1 first, including a mutual wipe
        atk_won = active & (alive0_cnt == 0) & (alive1_cnt > 0)
        timeout = active & (self.t >= self.horizon) & ~def_won & ~atk_won
        # Terminal credit only. The single-credit knockdown rule above still applies.
        if timeout.any():
            self.remnant_timeout = timeout & (np.minimum(alive0_cnt, alive1_cnt) <= 2) & (
                self.last_seen_t >= 0).any(axis=(0, 2))
        timeout_cost = 1.2 * timeout + REMNANT_PENALTY * self.remnant_timeout

        scale = self.dt / 1.5
        def_team_r = (
            (4.5 + 1.5 * (1.0 - self.t / self.horizon) + 0.4 * alive0_cnt / self.n0) * def_won
            - 3.5 * atk_won
            - timeout_cost + 0.35 * (alive0_cnt / self.n0 - alive1_cnt / self.n1) * timeout
            + 0.70 * kills0 / max(1.0, self.n1 / 5.0) - 0.55 * kills1 / max(1.0, self.n0 / 5.0)
            + 0.35 * dmg0 / max(1.0, self.n1 / 5.0) - 0.25 * dmg1 / max(1.0, self.n0 / 5.0)
            + scale * (0.14 * ow_cross0 + 0.08 * flank0 - 0.10 * haz_team[0] + coop_r[0])
        ) * active

        atk_team_r = (
            (4.5 + 1.5 * (1.0 - self.t / self.horizon) + 0.4 * alive1_cnt / self.n1) * atk_won
            - 3.5 * def_won
            - timeout_cost + 0.35 * (alive1_cnt / self.n1 - alive0_cnt / self.n0) * timeout
            + 0.70 * kills1 / max(1.0, self.n0 / 5.0) - 0.55 * kills0 / max(1.0, self.n1 / 5.0)
            + 0.35 * dmg1 / max(1.0, self.n0 / 5.0) - 0.25 * dmg0 / max(1.0, self.n1 / 5.0)
            + scale * (0.14 * ow_cross1 + 0.08 * flank1 - 0.10 * haz_team[1] + coop_r[1])
        ) * active

        self.winner = np.where(def_won, 1, np.where(atk_won, -1, self.winner))
        self.live &= ~(def_won | atk_won | timeout)

        self.metrics["owCross0"] += float(ow_cross0[active].sum())
        self.metrics["owCross1"] += float(ow_cross1[active].sum())
        self.metrics["haz0"] += float(haz_team[0][active].sum())
        self.metrics["haz1"] += float(haz_team[1][active].sum())
        self.metrics["flank0"] += float(flank0[active].sum())
        self.metrics["flank1"] += float(flank1[active].sum())
        self.metrics["crossfire0"] += float(crossfire0[active].sum())
        self.metrics["spaceSpread0"] += float(space_spread0[active].sum())
        if not self.live.any():
            self.metrics["defWins"] = int((self.winner == 1).sum())
            self.metrics["atkWins"] = int((self.winner == -1).sum())
            self.metrics["timeouts"] = int((self.winner == 0).sum())
            self.metrics["defAlive"] = float(alive0_cnt.mean())
            self.metrics["atkAlive"] = float(alive1_cnt.mean())

        self._sense_both(xy)
        self.metrics["contactSeconds"] += self.dt * int(((self.last_seen_t == end) & self.alive & active[None, :, None]).sum())
        return np.repeat(def_team_r, self.n0).astype(np.float32), np.repeat(atk_team_r, self.n1).astype(np.float32)
