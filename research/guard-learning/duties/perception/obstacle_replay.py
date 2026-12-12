"""Replay the dedicated-server receipts without a running game."""
from hashlib import sha256
import json
import re
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parents[1]
CASES = {"cracked", "full", "unbreakable", "routewall", "door", "contact", "scope", "weak",
         "nohead", "unknown", "friend", "mixed", "swap", "mixedmag", "unpower"}


def count(sample, name):
    return int(re.search(rf"\b{name}=(\d+)", sample["state"])[1])


def verify_authored(rows):
    battleground = "deep_meet_on_the_battleground"
    expected = {(battleground, i) for i in (55, 112, 131, 212)} | {("deep_close_combat_4", 189)}
    assert len(rows) == len(expected) and {(r["layout"], r["id"]) for r in rows} == expected
    for row in rows:
        pane = row["id"]
        fragile = row["layout"] == battleground
        assert row["build"] == "6aac9bbacb18b699693e2dfc93ca71f9e1638022c1aaeabe5cb0210025652cb2"
        assert row["receipt"].startswith(f"DDAMAPGLASS id={pane} ")
        fields = dict(re.findall(r"(\w+)=([\w.-]+)", row["receipt"]))
        assert fields["shadow"] == "False" and fields["solid"] == "True" and fields["god"] == "False"
        assert fields["prefab"] == ("sshellaglassf" if fragile else "sshellaglasse")
        assert fields["indestructible"] == str(not fragile) and fields["eligible"] == str(fragile)
        assert float(fields["currentDamage"]) == 0 and float(fields["maxHealth"]) == (28 if fragile else 70)
        assert int(fields["sections"]) > 0
        # At pane 189 the authored ff_y_wall overlaps the midpoint of the sampled section.
        assert (int(fields["hit"]), int(fields["visualBlock"])) == ((pane, 0) if fragile else (547, 547))
    print("5 authored panes verified on the dedicated server maps")


def verify_authored_encounters(rows, build, probe, *, release=False):
    expected = {(wall, relation, condition) for wall in (55, 112, 131, 212)
                for relation in ("enemy", "friend") for condition in ("intact", "worn")}
    if release:
        expected = {(wall, "enemy", "worn") for wall in (55, 112, 131, 212)}
    assert len(rows) == len(expected) and {(r["wall"], r["relation"], r["condition"]) for r in rows} == expected
    opened = hits = 0
    for row in rows:
        wall, guard, subject = row["wall"], row["guard"], row["target"]
        trace = row["trace"]
        assert row["build"] == build and row["probe"] == probe and row["map"] == "deep_meet_on_the_battleground"
        assert [v["t"] for v in trace] == list(range(0, trace[-1]["t"] + 1, 6))
        first, last = trace[0], trace[-1]
        assert first["first"] == wall and first["ammo"] == 20 and first["vitality"] == 100 and first["attacker"] == 0
        worn = row["condition"] == "worn"
        initial_damage = first["max"] - .2 if worn else 0
        assert all(abs(s["damage"] - initial_damage) < .01 and not s["hole"] for s in first["sections"])
        assert all(v["id"] == wall and v["prefab"] == "sshellaglassf" and v["max"] == 28
                   and not v["CastShadow"] and not v["Indestructible"] for v in trace)
        assert all(v["observer"] == guard and v["subject"] == subject and "executor=registered " in v["status"]
                   and "thermalRange=0 " in v["status"] and "heatShots=0" in v["status"] for v in trace)
        visible = [v for v in trace if f" visible={subject} " in v["status"]]
        hole = next((v for v in trace if any(s["hole"] for s in v["sections"])), None)
        hit = next((v for v in trace if v["attacker"] == guard and v["vitality"] < first["vitality"]), None)
        if row["relation"] == "friend":
            assert not visible and not hit and not hole and any(v["sight"] for v in trace)
            assert all(v["team"] == 0 and v["ammo"] == 20 and v["attacker"] == 0 and v["vitality"] == 100
                       and "projectiles=0 " in v["status"] and v["sections"] == first["sections"] for v in trace)
            continue
        assert all(v["team"] == 1 for v in trace)
        assert any(v["sight"] and v["first"] == wall and v["observerY"] < 0 < v["subjectY"] for v in visible)
        first_shot = next(v for v in trace if v["ammo"] < 20)
        assert visible[0]["t"] < first_shot["t"] and first_shot["t"] >= 36
        if not worn:
            assert not hole and not hit and last["ammo"] == 3 and "wallShots=17 " in last["status"]
            assert any(s["damage"] > 0 for s in last["sections"])
            continue
        if hole:
            opened += 1
            assert hole["attacker"] == 0 and hole["vitality"] == 100
        if release:
            released = next(v for v in trace if v["released"])
            assert hole and hole["t"] <= released["t"] <= hole["t"] + 6
            assert all(v["released"] == (v["t"] >= released["t"]) for v in trace)
        if hit:
            hits += 1
            assert hole and hit["t"] > hole["t"]
            at_hit = int(re.search(r"projectiles=(\d+)", hit["status"])[1])
            at_hole = int(re.search(r"projectiles=(\d+)", hole["status"])[1])
            assert at_hit > at_hole
    setup = "free after opening" if release else "fixed actors and 8 friendly controls"
    print(f"4 authored panes ({setup}), {opened}/4 worn panes opened, {hits}/4 subsequent hits")
    return opened, hits


def verify(rows, cases=CASES):
    assert len(rows) == len(cases) and {r["case"] for r in rows} == cases
    assert len({r["build"] for r in rows}) == 1
    for r in rows:
        name, q = r["case"], r["trace"]
        assert [s["t"] for s in q] == list(range(0, 241, 6)), name
        first, last = q[0], q[-1]
        assert first["ammo"] == 20 and first["health"] == 100, name
        hits = [s for s in q if s["attacker"] == r["observer"] and s["health"] < 100]
        fired = [s for s in q if s["ammo"] < 20]
        if fired:
            assert fired[0]["t"] >= 36, name
        if r["shutter"] is not None:
            assert any(s["t"] == r["shutter"] and count(s,"visible") == r["subject"] for s in q), name
            assert all(not s["seen"] and count(s,"visible") == 0 for s in q if s["t"] > r["shutter"]), name
        if name in {"cracked", "routewall"}:
            hole = next(s for s in q if any(h["hole"] for h in s["hp"]))
            assert count(hole,"wallShots") > 0 and all(not h["hole"] for h in first["hp"]), name
            assert hits and hits[0]["t"] > hole["t"] and hits[0]["seen"], name
            assert count(last,"projectiles") > count(last,"wallShots") and count(last,"heatShots") == 0, name
        elif name == "door":
            assert first["door"] == 100 and last["door"] == 0 and count(last,"doorShots") > 0 and hits, name
        elif name == "full":
            assert count(last,"wallShots") > 0 and last["ammo"] == 3 and not hits, name
            assert any(h["damage"] > 0 for h in last["hp"]) and not any(h["hole"] for h in last["hp"]), name
        elif name in {"contact", "scope", "unpower", "mixedmag"}:
            assert r["shutter"] is not None and fired and fired[0]["t"] - r["shutter"] >= 36, name
            assert count(last,"heatShots") == 20 - last["ammo"] and hits and not any(h["hole"] for h in last["hp"]), name
            if name == "scope":
                assert any(count(s,"thermalRange") == 1200 for s in q), name
            if name == "mixedmag":
                assert last["top"] == "127x55round" and last["ammo"] == 19, name
            if name == "unpower":
                receipt = next(s for s in q if s["t"] == r["unpower"])
                assert last["ammo"] == receipt["ammo"] and count(last,"thermalRange") == 0, name
        else:
            assert not fired and not hits and count(last,"projectiles") == 0, name
            if name == "unbreakable":
                assert any(count(s,"visible") == r["subject"] for s in q), name
            elif name == "nohead":
                assert r["shutter"] is not None and all(count(s,"thermalRange") == 0 for s in q), name
            else:
                assert any(count(s,"thermalRange") == 3000 for s in q), name
            if name in {"mixed", "swap"}:
                assert r["shutter"] is not None and all(s["ally"] == 100 and s["allyAttacker"] is None for s in q), name
            if name in {"unknown", "friend"}:
                assert all(count(s,"visible") == 0 for s in q), name
            if name == "swap":
                after = next(s for s in q if s["t"] == r["shutter"] + 6)
                assert abs(after["ax"] - first["tx"]) < 35 and abs(after["tx"] - first["tx"]) > 145, name
    print(f"{len(rows)} dedicated obstacle and thermal cases passed")


def verify_radio(rows):
    assert {r["case"] for r in rows} == {"radio", "disconnected"} and len(rows) == 2
    for r in rows:
        q = r["trace"]
        assert any(f" visible={r['subject']} " in s["sender"] for s in q)
        assert all(count(s,"visible") == 0 for s in q)
        assert any(count(s,"thermalRange") == 3000 for s in q)
        if r["case"] == "radio":
            assert count(q[-1],"heatShots") > 0 and q[-1]["attacker"] == r["observer"]
            assert not any(s["seen"] for s in q if count(s,"heatShots") > 0 and s["health"] == 100)
        else:
            assert all("radio=off " in s["sender"] for s in q)
            assert q[-1]["ammo"] == 20 and q[-1]["health"] == 100
    print("2 native radio identification cases passed")


def verify_glass(rows, executor, build):
    assert len(rows) == 3 and {r["case"] for r in rows} == {"glass_shutter", "glass_bystander", "glass_friend"}
    for r in rows:
        name, q = r["case"], r["trace"]
        assert r["build"] == build and [s["t"] for s in q] == list(range(0, 241, 6)), name
        assert all(f"executor={executor} " in s["state"] and count(s,"thermalRange") == 0 for s in q), name
        assert q[0]["ammo"] == 20 and any(s["seen"] and not s["shadow"] for s in q), name
        assert all(s["health"] == 100 and s["attacker"] is None for s in q), name
        confirmed = [s for s in q if count(s,"visible") == r["subject"]]
        if name == "glass_shutter":
            shutter = next(s for s in q if s["t"] == r["shutter"])
            assert confirmed and 0 < shutter["ammo"] < 20 and count(shutter,"wallShots") > 0, name
            assert shutter["t"] >= 36 and not shutter["shadow"], name
            for s in q[q.index(shutter)+1:]:
                assert s["shadow"] and not s["seen"] and count(s,"visible") == 0, name
                assert s["ammo"] == shutter["ammo"] and count(s,"wallShots") == count(shutter,"wallShots"), name
        else:
            assert all(s["ammo"] == 20 and count(s,"projectiles") == 0 for s in q), name
            if name == "glass_bystander":
                assert confirmed and all(s["ally"] == 100 and s["allyAttacker"] is None for s in q), name
            else:
                assert not confirmed, name
    print(f"3 glass identification and cancellation cases passed ({executor})")


def verify_encounters(rows):
    pairs = {(r["seed"],r["breach"]):r for r in rows}
    assert len(rows) == len(pairs) == 8
    for seed in (5278,5286,5302,5318):
        control, candidate = (pairs[seed,enabled] for enabled in (False,True))
        assert control["build"] == candidate["build"] and control["fixture"] == candidate["fixture"]
        assert not control["at90"]["win"] and control["at90"]["ticks"] == 5400
        won = candidate["at90"]["win"]
        state = candidate["at90"]["final"][str(candidate["entrant"])]
        assert won == ((state["dead"] or state["down"]) and state["lastattacker"] in candidate["hunters"])
        assert won == (seed in (5286,5302))
        assert won == any(int(re.search(r"doorShots=(\d+)",status)[1]) > 0 for status in candidate["observers"].values())
    print("4 paired free-moving encounters passed")


def verify_continuity(rows, corrected):
    assert len(rows) == 2 and {r["case"] for r in rows} == {"overlap", "vacant"}
    for r in rows:
        trace, shutter = r["trace"], r["shutter"]
        assert [s["t"] for s in trace] == list(range(0, 241, 6))
        before = next(s for s in trace if s["t"] == shutter)
        assert before["ammo"] == 20 and count(before, "visible") == r["subject"]
        ambiguous = [s for s in trace if shutter < s["t"] <= shutter + 24]
        replaced = [s for s in trace if shutter + 24 < s["t"] <= shutter + 132]
        assert all(s["shadow"] and count(s, "visible") == 0 for s in ambiguous + replaced)
        if r["case"] == "overlap":
            assert all(abs(s["ax"] - before["tx"]) < 35 and abs(s["tx"] - before["tx"]) < 35 for s in ambiguous)
        else:
            assert all(max(s["ax"], s["tx"]) < 0 for s in ambiguous)
        assert all(s["tx"] < 0 and abs(s["ax"] - before["tx"]) < 35 for s in replaced)
        assert all(s["ammo"] == 20 for s in ambiguous)
        if corrected:
            assert all(s["ammo"] == 20 and count(s, "heatShots") == 0 and s["ally"] == 100 for s in replaced)
        else:
            assert count(replaced[-1], "heatShots") > 0 and replaced[-1]["ammo"] < 20
        restored = [s for s in trace if s["t"] > shutter + 132]
        assert any(not s["shadow"] and count(s, "visible") == r["subject"] for s in restored)
        assert count(restored[-1], "wallShots") > 0
    print(f"2 anonymous contact replacements verified (corrected={corrected})")


def route_outcomes(rows, ticks, executor):
    assert len(rows) == 4
    opened = acquired = hits = 0
    for r in rows:
        assert r["case"] == "routewall"
        q = r["trace"]
        assert [s["t"] for s in q] == list(range(0, ticks + 1, 6))
        assert all(f"executor={executor} " in s["state"] and count(s, "heatShots") == 0 for s in q)
        assert q[0]["shadow"] and q[0]["ammo"] == 20 and not q[0]["seen"]
        hole = next((s for s in q if any(h["hole"] for h in s["hp"])), None)
        visible = [s for s in q if count(s, "visible") == r["subject"]]
        damaged = [s for s in q if s["attacker"] == r["observer"] and s["health"] < 100]
        assert not visible or hole and visible[0]["t"] >= hole["t"]
        assert not damaged or hole and damaged[0]["t"] >= hole["t"]
        opened += hole is not None
        acquired += bool(visible)
        hits += bool(damaged)
    print(f"Native route trial ({executor}, {ticks} ticks, 4 starts): {opened} opened, {acquired} identified, {hits} hit")
    return opened, acquired, hits


if __name__ == "__main__":
    with ZipFile(HERE/"archives/obstacle-dedicated.zip") as evidence:
        verify_authored([json.loads(line) for line in evidence.read("authored/mapglass.jsonl").splitlines()])
        release, radio = ([json.loads(line) for line in evidence.read(file).splitlines()]
                          for file in ("release.jsonl", "radio.jsonl"))
        assert len({r["build"] for r in release + radio}) == 1
        verify(release)
        verify_radio(radio)
        for file, executor in (("glass-checks.jsonl", "private"), ("glass-registered.jsonl", "registered")):
            verify_glass([json.loads(line) for line in evidence.read(file).splitlines()], executor, release[0]["build"])
        verify_encounters([json.loads(line) for line in evidence.read("free-rounds.jsonl").splitlines()])
        before, after, shipping, controls, repeats, extended = (
            [json.loads(line) for line in evidence.read("continuity/" + name).splitlines()]
            for name in ("baseline.jsonl", "corrected.jsonl", "shipping.jsonl", "controls.jsonl",
                         "routewall-repeat.jsonl", "routewall-registered.jsonl"))
        assert all(r["build"] == release[0]["build"] for r in before)
        builds = {r["build"] for r in after + shipping + controls + repeats + extended}
        assert len(builds) == 1 and release[0]["build"] not in builds
        pane_rows = [json.loads(line) for line in evidence.read("authored/encounters/paired.jsonl").splitlines()]
        probe = sha256(evidence.read("authored/encounters/DdaDoorBallistics.dll")).hexdigest()
        assert verify_authored_encounters(pane_rows, shipping[0]["build"], probe) == (4, 3)
        free_rows = [json.loads(line) for line in evidence.read("authored/encounters/free.jsonl").splitlines()]
        free_probe = sha256(evidence.read("authored/encounters/movement/DdaDoorBallistics.dll")).hexdigest()
        assert verify_authored_encounters(free_rows, shipping[0]["build"], free_probe, release=True) == (4, 3)
        verify_continuity(before, False)
        verify_continuity(after, True)
        verify_continuity(shipping, True)
        assert len(controls) == 20
        fixed_cases = CASES - {"routewall"}
        verify([r for r in controls if r["case"] in fixed_cases], fixed_cases)
        short = [r for r in controls if r["case"] == "routewall"] + repeats
        assert route_outcomes(short, 240, "private") == (3, 3, 0)
        assert route_outcomes(extended, 720, "registered") == (4, 4, 4)
        verify_radio([r for r in controls if r["case"] in {"radio", "disconnected"}])
        verify_glass([r for r in controls if r["case"].startswith("glass_")], "registered", after[0]["build"])
