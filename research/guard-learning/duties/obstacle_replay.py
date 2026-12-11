"""Replay the dedicated-server receipts without a running game."""
import json
import re
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
CASES = {"cracked", "full", "unbreakable", "routewall", "door", "contact", "scope", "weak",
         "nohead", "unknown", "friend", "mixed", "swap", "mixedmag", "unpower"}


def count(sample, name):
    return int(re.search(rf"\b{name}=(\d+)", sample["state"])[1])


def verify(rows):
    assert len(rows) == len(CASES) and {r["case"] for r in rows} == CASES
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


if __name__ == "__main__":
    with ZipFile(HERE/"obstacle-dedicated.zip") as evidence:
        release, radio = ([json.loads(line) for line in evidence.read(file).splitlines()]
                          for file in ("release.jsonl", "radio.jsonl"))
        assert len({r["build"] for r in release + radio}) == 1
        verify(release)
        verify_radio(radio)
        for file, executor in (("glass-checks.jsonl", "private"), ("glass-registered.jsonl", "registered")):
            verify_glass([json.loads(line) for line in evidence.read(file).splitlines()], executor, release[0]["build"])
        verify_encounters([json.loads(line) for line in evidence.read("free-rounds.jsonl").splitlines()])
