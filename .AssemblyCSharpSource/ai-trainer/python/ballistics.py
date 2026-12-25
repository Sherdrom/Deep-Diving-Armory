"""Reduced hitscan model for the room arena. Only spawn gear and active DDA XML are inputs."""
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
# Half-second magazine drops from the original N7 contact calibration.
ROUNDS_PER_CONTACT_SECOND = 6004 / 2252.5
# Enemy projectile contacts (excluding friendly hits), divided by spent rounds
# on deep_close_combat_4, seeds 29141-49. HP samples miss capped armor hits.
# Count the 14 nine-pellet shells separately and exclude the seven GL40 launches.
NPC_IMPACTS_PER_PELLET = (1429 + 1130 + 2354) / (2969 + 2565 + 14 * 9 + 5360)


ROSTERS = {
    "co": ("co_leader_elite", "co_sniper", "co_heavy", "co_grenadier", "co_soldier"),
    "sep": tuple(f"separatist_{r}_hard" for r in ("leader", "sniper", "heavy", "grenadier", "soldier")),
    "ghost": ("ghost_leader", "ghost_sniper", "ghost_fearless_vanguard", "ghost_special_forces", "ghost_hunter_elite"),
    "grizzly": ("grizzlies_leader", "grizzlies_machinegun_fort", "grizzlies_team_juggernaut",
                "grizzlies_heavy_gl", "grizzlies_heavy_gunner"),
}


@lru_cache(maxsize=1)
def catalog():
    # The legacy ammunition directory contains duplicate IDs. Follow filelist, never glob it.
    items, sets = {}, {}
    wanted = {"deep_" + npc for squad in ROSTERS.values() for npc in squad}
    for entry in ET.parse(ROOT / "filelist.xml").getroot():
        if entry.tag.lower() not in ("item", "npcsets"):
            continue
        path = entry.attrib["file"].replace("%ModDir%/", "")
        tree = ET.parse(ROOT / path)
        for el in tree.iter():
            el.tag = el.tag.lower()
            el.attrib = {k.lower(): v.lower() for k, v in el.attrib.items()}
        if entry.tag.lower() == "npcsets":
            for npc in tree.iter("npc"):
                if npc.get("identifier") in wanted:
                    sets[npc.get("identifier")] = npc.findall("itemset")
        else:
            for item in tree.iter("item"):
                if item.get("identifier") and (item.get("deep_adjustpenetration") or
                        item.get("identifier").startswith("deep_talent_") or
                        item.get("subcategory") == "deep_grenade" or
                        item.get("identifier") in ("deep_medical_kit_small", "deep_knife") or any(
                        c.tag in ("projectile", "virtualizedmagazine", "wearable", "deeparmor")
                        or c.tag.endswith("rangedweapon") for c in item)):
                    items[item.get("identifier")] = item
    return items, sets


@lru_cache(maxsize=1)
def passive_stats():
    """Only unconditional passive stats. Never use post-release health as input."""
    bonuses = {}
    for entry in ET.parse(ROOT / "filelist.xml").getroot():
        if entry.tag.lower() != "talents":
            continue
        for talent in ET.parse(ROOT / entry.get("file").replace("%ModDir%/", "")).getroot():
            for effect in talent.findall("./AbilityGroupEffect[@abilityeffecttype='None']"):
                if effect.find("Conditions") is not None:
                    continue
                for stat in effect.findall("./Abilities/CharacterAbilityGiveStat"):
                    key = talent.get("identifier").lower(), stat.get("stattype")
                    bonuses[key] = bonuses.get(key, 0.) + float(stat.get("value"))
    return bonuses


@lru_cache(maxsize=None)
def roster_talents(faction, slot):
    # Older probes captured inventory after the one-shot grant item had disappeared.
    # Only infer talents shared by every possible ItemSet for this slot.
    items, sets = catalog()
    choices = []
    for group in sets["deep_" + ROSTERS[faction][slot]]:
        grants = set()
        for item in group.findall("item"):
            key = item.get("identifier", "")
            if key.startswith("deep_talent_") and key in items:
                for tag in items[key].iter("givetalentinfo"):
                    if tag.get("giverandom") == "false":
                        grants.update(x.strip() for x in tag.get("talentidentifiers").split(","))
        choices.append(grants)
    return frozenset.intersection(*(frozenset(c) for c in choices))


def passive_multiplier(faction, slot, unit, stat):
    talents = ({name.lower() for name in unit["talents"]} if unit and "talents" in unit else roster_talents(faction, slot))
    return 1. + sum(passive_stats().get((t, stat), 0.) for t in talents)


def effective_vitality(faction, slot, unit):
    # In the arena all humans start at 100. An already adjusted snapshot takes precedence.
    base = float(unit.get("maxVitality", 100))
    if base != 100.:
        return base
    return base * passive_multiplier(faction, slot, unit, "MaximumHealthMultiplier")


@lru_cache(maxsize=None)
def carries_knife(faction, slot):
    return all(group.find(".//item[@identifier='deep_knife']") is not None
               for group in catalog()[1]["deep_" + ROSTERS[faction][slot]])


@lru_cache(maxsize=1)
def knife_profile():
    weapon = catalog()[0]["deep_knife"].find("meleeweapon")
    attack = weapon.find("attack")
    aff = {a.get("identifier"): float(a.get("strength")) for a in attack.findall("affliction")}
    return (float(weapon.get("range")), float(weapon.get("reload")), float(weapon.get("combatpriority")),
            float(attack.get("penetration")),
            aff["lacerations"], aff["bleeding"])


@dataclass(frozen=True)
class Grenade:
    radius: float
    fragments: float
    blast: float
    stun: float
    fuse: float
    charge: float
    direct: float = 0.


@lru_cache(maxsize=None)
def grenade_profile(name):
    items, _ = catalog()
    item = items.get(name)
    if item is None or item.get("subcategory") != "deep_grenade":
        return None
    container = item.find("itemcontainer[@spawnwithid]")
    if container is None:
        return None
    ammo = items.get(container.get("spawnwithid"))
    weapon = item.find("rangedweapon")
    if weapon is None:
        return None
    charge = float(weapon.get("maxchargetime", 0))
    if name == "deep_m18_weapon":
        return Grenade(0., 0., 0., 0., 0., charge)
    explosion = ammo.find(".//explosion") if ammo is not None else None
    if explosion is None:
        return None
    aff = {a.get("identifier"): float(a.get("strength")) for a in explosion.findall("affliction")}
    if not ("shrapnel_residue" in aff or "blind_hard" in aff):
        return None
    timer = ammo.find(".//statuseffect[@type='onnotcontained'][@condition='0'][@delay]")
    return Grenade(float(explosion.get("range")), aff.get("shrapnel_residue", 0.),
                   aff.get("explosiondamage", 0.), aff.get("stun", 0.),
                   float(timer.get("delay")) if timer is not None else 0., charge)


def loaded_launcher(unit):
    # A GL40 shares neither rifle magazines nor the throwable action. A loose
    # compatible round in inventory does not establish a successful reload.
    for gun in (unit or {}).get("firearms", ()):
        if gun["id"].lower() != "deep_gl40" or not gun["rounds"]:
            continue
        items, _ = catalog()
        projectile = items[gun["ammo"].lower()].find("projectile")
        burst = projectile.find("statuseffect[@type='onimpact']/explosion")
        direct = projectile.find("attack/affliction[@identifier='explosiondamage']")
        if burst is None or direct is None:
            continue
        aff = {a.get("identifier"): float(a.get("strength")) for a in burst.findall("affliction")}
        weapon = items["deep_gl40"].find("switchablerangedweapon")
        return Grenade(float(burst.get("range")), aff.get("shrapnel_residue", 0.),
                       aff.get("explosiondamage", 0.), aff.get("stun", 0.), 0., 0.,
                       float(direct.get("strength")) * float(weapon.get("weapondamagemodifier", 1)))
    return None


def grenades(faction, slot, unit):
    if unit:
        inventory = unit["items"]
    else:
        group = catalog()[1]["deep_" + ROSTERS[faction][slot]][0]
        inventory = [x.get("identifier", "") for x in group.findall("item")]
    return tuple(g for name in inventory if (g := grenade_profile(name.lower())) is not None and g.radius > 0)


@lru_cache(maxsize=None)
def field_kit(faction, slot):
    # All variants of one roster entry use the same first-aid item. Old
    # openings recorded the count of items rather than their remaining uses.
    items, sets = catalog()
    kits = "deep_medical_kit_small"
    if not all(any(x.get("identifier") == kits for x in group.iter("item"))
               for group in sets["deep_" + ROSTERS[faction][slot]]):
        return None
    item = items[kits]
    use = item.find("meleeweapon/statuseffect[@type='onuse'][@condition]")
    effect = item.find("meleeweapon/statuseffect[@type='onsuccess']")
    rates = {r.get("type"): float(r.get("amount")) for r in effect.findall("reduceaffliction")}
    return (int(float(item.get("health", 100)) / -float(use.get("condition"))),
            float(effect.get("duration")), rates["damage"] / 100., rates["bleeding"])


@dataclass(frozen=True)
class Gun:
    name: str
    ammo: str
    capacity: int
    priority: float
    loose: bool
    interval: float
    spread: float
    pellets: int
    strength: float
    damage: float
    bleed: float
    head: float
    head_id: str
    penetration: int
    layers: int
    start: float
    end: float
    minimum: float
    water: float
    limbs: dict

    def falloff(self, distance, wet=False):
        scale = self.water if wet else 1.
        if distance > 150 and self.end > self.start and distance > self.start:
            scale *= 1. - min(1., (distance - self.start) / (self.end - self.start)) * (1. - self.minimum)
        return scale


@lru_cache(maxsize=None)
def gun_profile(name, ammo, capacity, attachments=(), loose=False):
    items, _ = catalog()
    gun, round_item = items[name], items[ammo]
    weapon = next(x for x in gun if x.tag.endswith("rangedweapon"))
    projectile = round_item.find("projectile")
    attack = projectile.find("attack")
    aff = {a.get("identifier"): float(a.get("strength")) for a in attack.findall("affliction")}
    damage = float(weapon.get("weapondamagemodifier", 1))
    pen = float(attack.get("penetration", 0)) + float(weapon.get("penetration", 0))
    if "gunsmith" in gun.get("tags", "").split(","):
        chip = max((float(items[a].get("deep_adjustpenetration", 0)) for a in attachments if a in items), default=0.)
        if chip:
            pen = min(1., max(0., pen + chip))
    layers = 0
    structures = int(projectile.get("maxstructurestohit", 0))
    if (projectile.get("hitscan") == "true" and structures != 1 and
            "deep_high_penetration" in round_item.get("tags", "").split(",")):
        layers = min(3, int(projectile.get("maxtargetstohit", 1)) - 1, structures if structures > 0 else 3)
    fall = round_item.find("deepdamagefalloffall")
    f = fall.attrib if fall is not None else {}
    limbs = {}
    for row in gun.findall("deeplimbdamagemultiplier/deeplimbdamage"):
        if "gunshotwound" in row.get("deep_targetafflictions", "gunshotwound").split(","):
            for limb in row.get("deep_targetlimbs").split(","):
                limbs[limb.strip()] = float(row.get("deep_multiplier"))
    interval = float(weapon.get("reload", 0))
    if capacity < 1 or interval <= 0 or "gunshotwound" not in aff:
        raise ValueError(f"invalid firearm profile {name}/{ammo}")
    head_id = "deep_headshot_deadly_irresistible" if "deep_headshot_deadly_irresistible" in aff else "deep_headshot_deadly"
    return Gun(name, ammo, capacity, float(weapon.get("combatpriority", 0)), loose, interval,
               math.hypot(float(weapon.get("spread", 0)), float(projectile.get("spread", 0))),
               int(projectile.get("hitscancount", 1)), aff["gunshotwound"], damage * aff["gunshotwound"],
               damage * aff.get("bleeding", 0), damage * aff.get(head_id, 0), head_id,
               math.floor((pen + .00001) * 10), layers,
               float(f.get("deep_falloffstartdistance", 0)), float(f.get("deep_falloffenddistance", 0)),
               float(f.get("deep_mindamagemultiplier", .05)),
               1. if "chip_gun_in_water" in attachments else float(f.get("deep_inwatermultiplier", 1)), limbs)


@dataclass
class Layer:
    name: str
    condition: float
    rule: dict
    coverage: frozenset
    modifiers: tuple

    def apply(self, strength, pen, rng):
        """DeepArmorPatch.EvaluateArmorLayer. Breakage on this hit precedes the block check."""
        r = self.rule
        if self.condition <= 0:
            return pen, 1., 0.
        level = int(r.get("level", 0))
        chance = float(r.get("ricochetchance", 0))
        bounce = chance > 0 and pen - level < int(r.get("forcepenoverride", 2)) and rng.random() < chance
        hits = float(r.get("maxhits", 0))
        if not bounce and pen and hits > 0 and r.get("ignoredamage") != "true":
            maximum = float(r.get("maxcondition", 0))
            wear = maximum / hits
            if r.get("type") in ("ceramic", "composite"):
                wear *= max(1., strength / 20.)
            if r.get("type") == "ceramic":
                wear *= maximum / self.condition
            self.condition = max(0., self.condition - wear)
            if not self.condition:
                return pen, 1., 0.
        if bounce or pen < level:
            corr = float(r.get("correctionmultiplier", 0)) if r.get("enablecorrection") == "true" else 0.
            return 0, 0., corr
        return pen - math.floor(level * float(r.get("penresistance", 0))), float(r.get("aftereffectmultiplier", 1)), 0.


def layer(record):
    if not record:
        return None
    name = record["id"].lower()
    item = catalog()[0].get(name)
    if item is None:
        return None
    armor = item.find("deeparmor")
    rule = {k.removeprefix("deep_"): v for k, v in armor.attrib.items()} if armor is not None else {}
    if rule.get("ishelmet") == "true" and record.get("raised"):
        return None
    mods = tuple(x.attrib for x in item.findall("wearable/damagemodifier"))
    area = frozenset(x.strip() for x in rule.get("protectionarea", "").split(","))
    return Layer(name, float(record.get("condition", 100)), rule, area, mods)


@lru_cache(maxsize=1)
def injuries():
    # Limits, strength-to-vitality conversion and spontaneous recovery per second.
    rules = {}
    for aff in ET.parse(ROOT / "Afflictions/afflictions.xml").iter("InternalDamage"):
        name = aff.get("identifier", "")
        if name != "Shrapnel_residue" and not name.startswith(("deep_bullet_injury", "deep_headshot_deadly")):
            continue
        effect = aff.find("Effect")
        limit = float(effect.get("maxvitalitydecrease"))
        per_point = limit / float(effect.get("maxstrength"))
        rules[name] = limit, per_point, -float(effect.get("strengthchange")) * per_point
    return rules


class Protection:
    def __init__(self, body, head, vitality=100., suit=None):
        self.vitality = float(vitality)
        if self.vitality <= 0:
            raise ValueError("invalid MaxVitality")
        self.suit = layer(dict(id=suit)) if suit else None
        self.corrections = {}
        self.slots = {}
        for slot, data in (("body", body), ("head", head)):
            data = data or {}
            shell = layer(data.get("shell"))
            # ResolveEquippedArmor can see inventory items in ordinary clothing.
            # Only a configured plate carrier can activate an inserted DeepArmor layer.
            plates = [None] * 3
            if shell and shell.rule.get("isplatecarrier") == "true":
                for index, record in enumerate((data.get("plates") or [])[:3]):
                    plates[index] = layer(record)
            self.slots[slot] = shell, plates

    def _injury(self, limb, name, strength):
        if not strength:
            return 0.
        cap, per_point, _ = injuries()[name]
        key = limb, name
        before = self.corrections.get(key, 0.)
        after = min(cap, before + strength * per_point)
        self.corrections[key] = after
        return after - before

    def recover(self, dt, weapon_scale=1.):
        restored = 0.
        for key, amount in tuple(self.corrections.items()):
            change = min(amount, injuries()[key[1]][2] * dt)
            restored += change if key[1] == "Shrapnel_residue" else change * weapon_scale
            if amount <= change:
                del self.corrections[key]
            else:
                self.corrections[key] -= change
        return restored

    @staticmethod
    def _modifier(mod, penetration):
        # Limb.AddDamage applies penetration only to deflecting protection.
        factor = float(mod.get("damagemultiplier", 1))
        if factor < 1. and mod.get("deflectprojectiles") == "true":
            factor += (1. - factor) * min(1., penetration)
        return factor

    def explosion(self, grenade, distance, direct=False):
        # Explosion.DamageCharacters apportions strength across affected limbs.
        # Approximate their combined exposure at the torso. Character.AddDamage
        # receives no penetration here, even for a penetrating explosion.
        exposure = max(0., 1. - distance / grenade.radius)
        fragments = grenade.fragments
        blast = grenade.blast + (grenade.direct if direct else 0.)
        for item in (self.slots["body"][0], self.suit):
            if not item:
                continue
            for mod in item.modifiers:
                ids = mod.get("afflictionidentifiers", "").split(",")
                if "shrapnel_residue" in ids:
                    fragments *= self._modifier(mod, 0.)
                if "explosiondamage" in ids:
                    blast *= self._modifier(mod, 0.)
        scale = exposure / self.vitality
        shrapnel = self._injury("torso", "Shrapnel_residue", fragments * scale * 100.)
        return shrapnel + blast * scale, grenade.stun * .1 * exposure

    def slash(self, multiplier=1., simple=False):
        # Approximate a torso strike. DeepArmor bullet plates do not intercept cuts.
        _, _, _, pen, wound, bleed = knife_profile()
        for item in (self.slots["body"][0], self.suit):
            if not item:
                continue
            for mod in item.modifiers:
                ids = mod.get("afflictionidentifiers", "").split(",")
                factor = self._modifier(mod, 0. if simple else pen)
                if "lacerations" in ids:
                    wound *= factor
                if "bleeding" in ids or "bleeding" in mod.get("afflictiontypes", "").split(","):
                    bleed *= factor
        # HumanDefaultRagdoll.xml applies these non-deflecting modifiers on every limb.
        return .5 * wound * multiplier / self.vitality, .75 * bleed * multiplier * 100. / self.vitality

    def impact(self, gun, limb, rng, scale=1., smoke=False, simple=False):
        """Return normalized vitality loss and bleeding strength for a single pellet."""
        # Projectile.HandleCollision -> Attack.DoDamage(Character) has neither
        # a limb fixture nor projectile penetration. DoDamageToLimb has both.
        if simple:
            limb = "torso"
        shell, plates = self.slots["body"]
        if limb == "head" and (not shell or "head" not in shell.coverage):
            shell, plates = self.slots["head"]
        index = 0 if limb in ("head", "torso", "waist") else (
            1 if limb.endswith(("arm", "hand")) else 2 if limb.endswith("thigh") else -1)
        pen, mult = (0 if simple else gun.penetration), 1.
        plate = plates[index] if index >= 0 else None
        if any(part and part.rule.get("clamppen") == "true" for part in (plate, shell)):
            pen = min(10, max(0, pen))
        for part in (plate, shell if shell and limb in shell.coverage else None):
            if not part or not part.rule:
                continue
            pen, passed, corr = part.apply(gun.strength, pen, rng)
            if passed == 0:
                return self._injury(limb, part.rule.get("correctionaffliction"), gun.strength * corr * mult), 0.
            mult *= passed
        wound = .5 * gun.damage * gun.limbs.get(limb, 1.) / self.vitality
        head = gun.head if limb == "head" else 0.
        bleed = .75 * gun.bleed
        for item in (shell, self.suit if limb != "head" else None):
            if not item:
                continue
            for mod in item.modifiers:
                ids = mod.get("afflictionidentifiers", "").split(",")
                factor = self._modifier(mod, pen * .1)
                if "gunshotwound" in ids or gun.head_id in ids:
                    if "probabilitymultiplier" in mod and rng.random() >= float(mod["probabilitymultiplier"]):
                        factor = 0.
                    if "gunshotwound" in ids:
                        wound *= factor
                    if gun.head_id in ids:
                        head *= factor
                if "bleeding" in ids or "bleeding" in mod.get("afflictiontypes", "").split(","):
                    bleed *= factor
        if smoke:  # m18_smoke resists gunshotwound and deep_headshot_deadly only.
            wound *= .5
            if gun.head_id == "deep_headshot_deadly":
                head *= .5
        extra = self._injury(limb, gun.head_id, head * mult * scale)
        return wound * mult * scale + extra, bleed * mult * scale * 100. / self.vitality


def _spawn_items(faction, slot, unit, rng):
    """Match old captures by visible inventory. Standalone rollouts sample authored item sets."""
    sets = catalog()[1]["deep_" + ROSTERS[faction][slot]]
    observed = {x.lower() for x in unit["items"]} if unit else set()

    def choose(choices, key):
        if unit:
            return max(choices, key=lambda z: sum(i.get("identifier") in observed for i in z.findall("item")))
        weights = [float(z.get(key, 1)) for z in choices]
        draw = rng.random() * sum(weights)
        for z, weight in zip(choices, weights):
            draw -= weight
            if draw < 0:
                return z
        return choices[-1]

    chosen = choose(sets, "commonness")
    gear = chosen.findall("item")
    for box in chosen.findall("deepblindbox"):
        prize = choose(box.findall("deepprize"), "deep_weight")
        gear.extend(prize.findall("item"))
    return [x for x in gear if not unit or x.get("identifier") in observed]


def loadout(faction, slot, unit, rng):
    items, _ = catalog()
    complete = unit is not None and all(k in unit for k in ("firearms", "head", "body", "suit"))
    gear = [] if complete else _spawn_items(faction, slot, unit, rng)
    unit = unit or {}
    armor, feeds = {}, {}
    for item in gear:
        name = item.get("identifier")
        prefab = items.get(name)
        if prefab is None:
            continue
        if any(t.tag.endswith("rangedweapon") for t in prefab):
            for sub in item.findall("item"):
                mag = sub.get("identifier")
                ammo = sub.get("deep_loadoutammo", mag)
                if ammo not in items or items[ammo].find("projectile/attack/affliction[@identifier='gunshotwound']") is None:
                    continue
                virtual = items[mag].find("virtualizedmagazine")
                cap = int(virtual.get("maxsize") if virtual is not None else sub.get("amount", 1))
                spares = sum(int(x.get("amount", 1)) for container in gear if container is not item
                             for x in container.iter("item") if x.get("identifier") == mag)
                feeds[name] = dict(id=name, ammo=ammo, capacity=cap, rounds=cap,
                                   magazine=mag if virtual is not None else name, spares=spares,
                                   attachments=[x.get("identifier") for x in item if x is not sub])
                break
        elif item.get("equip") == "true":
            wearable = prefab.find("wearable")
            if wearable is None:
                continue
            slots = wearable.get("slots", "").split(",")
            if "innerclothes" in slots:
                armor["suit"] = name
            if "head" not in slots and "outerclothes" not in slots:
                continue
            plates = [None] * 3
            for sub in item.findall("item"):
                plate = sub.get("identifier", "")
                if plate.startswith("deep_plate_"):
                    index = 1 if "_arm_" in plate else 2 if "_groin_" in plate else 0
                    plates[index] = dict(id=plate)
            armor["head" if "head" in slots else "body"] = dict(shell=dict(id=name), plates=plates)
    # The old probe only recorded loaded weapon names. Blind-box gear may still
    # be pending at release. Never grant a weapon absent from that snapshot.
    firearms = unit.get("firearms")
    if firearms is None:
        firearms = [feeds[n.lower()] for n in unit.get("guns", feeds) if n.lower() in feeds]
    guns = []
    for g in firearms:
        name, ammo = g["id"].lower(), g["ammo"].lower()
        if items[ammo].find("projectile/attack/affliction[@identifier='gunshotwound']") is None:
            continue  # e.g. the Grizzly GL40 is an explosive, not a rifle
        cap = int(g["capacity"])
        if not 0 < g["rounds"] <= cap:
            raise ValueError("invalid loaded round count")
        gun = gun_profile(name, ammo, cap, tuple(a.lower() for a in (g.get("attachments") or [])),
                          loose=g.get("magazine") == g["id"])
        guns.append((gun, g["rounds"] / cap, g.get("spares")))
    # The Ghost pistol is created before the blind-box rifle. Preserve native
    # inventory order for ties (e.g. sniper and SMG with the same priority).
    guns.sort(key=lambda row: row[0].priority, reverse=True)
    if not guns:
        raise ValueError(f"missing loaded firearm: {faction}/{slot} {unit.get('guns')}")
    return guns, Protection(unit.get("body", armor.get("body")), unit.get("head", armor.get("head")),
                            effective_vitality(faction, slot, unit), unit.get("suit", armor.get("suit")))
