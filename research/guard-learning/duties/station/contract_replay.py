"""Verify native dedicated contracts from the terminal through three reinforcement waves."""
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile


def verify(rows, campaign, faction="ghost"):
    mission = f"deep_destory_{faction}_base_hard"
    assert faction in ("ghost", "grizzlies")
    if campaign:
        setup = rows[0]["campaignSetup"]
        assert setup["saved"] and setup["preexisting"] and setup["type"] == "deep_outpost_fight"
        assert setup["mission"] == mission
        assert setup["CrewVitalityMultiplier"] == setup["NonCrewVitalityMultiplier"] == 1
        rows = rows[1:]

    def event(label):
        matches = [r for r in rows if r["label"] == label]
        assert len(matches) == 1, label
        return matches[0]

    offer = event("offer")["state"]
    assert offer["offer"] and offer["terminal"] and offer["inTerminal"] and not offer["removed"]
    assert offer["condition"] == 100 and not offer["hunters"]
    assert all(r["state"]["clients"] == 0 and r["state"]["campaign"] == campaign and
               mission in r["state"]["missions"] for r in rows)
    assert all(r["state"]["offer"] == offer["offer"] and r["state"]["terminal"] == offer["terminal"] for r in rows)
    assert all(a["seconds"] <= b["seconds"] for a, b in zip(rows, rows[1:]))
    taken, player = event("take"), event("designate player")
    assert taken["state"]["held"] and not taken["state"]["inTerminal"] and not taken["state"]["removed"]
    assert taken["state"]["crew"] == player["state"]["crew"] and player["state"]["player"]
    assert not event("create crew")["state"]["player"]
    consumed = [r for r in rows if r["label"] == "consumption"]
    assert consumed and any(0 < r["state"]["condition"] < 100 for r in consumed)
    gone = next(r for r in consumed if r["state"]["removed"])
    assert gone["state"]["condition"] == 0 and gone["seconds"] > taken["seconds"]
    if campaign:
        assert taken["state"]["player"]
    else:
        untouched, waiting = event("unclaimed"), event("waiting for player")
        assert untouched["seconds"] - event("offer")["seconds"] >= 180
        assert untouched["state"]["condition"] == 100 and untouched["state"]["inTerminal"] and not untouched["state"]["hunters"]
        assert waiting["seconds"] - gone["seconds"] >= 180 and not waiting["state"]["player"]
        assert waiting["state"]["crewAlive"] and not waiting["state"]["mark"] and not waiting["state"]["hunters"]
        assert 'Current action: [o] TagAction -> (Criteria: "player"' in waiting["wave"]

    history = {}
    for row in rows:
        for hunter in row["state"]["hunters"]:
            assert hunter["prefab"] == f"deep_{faction}_hunter_elite"
            history.setdefault(hunter["id"], []).append((row["seconds"], hunter))
    assert len(history) == 6
    arrivals = []
    for samples in history.values():
        sec, first = samples[0]
        assert not first["IsDead"] and first["sub"] and first["hull"]
        assert any(t <= sec + 2 and "role=hunter " in h["duty"] and "station=Hunter " in h["duty"]
                   and "executor=registered " in h["guard"] for t, h in samples)
        assert any(t <= sec + 3 and h["order"] > 0 for t, h in samples)
        arrivals.append(sec)
    arrivals.sort()
    assert all(9 <= second - first <= 14 for first, second in zip(arrivals[::2], arrivals[1::2]))
    assert 175 <= arrivals[4] - arrivals[2] <= 185
    if campaign:
        assert 180 <= arrivals[0] - gone["seconds"] <= 190 and 175 <= arrivals[2] - arrivals[0] <= 185
    else:
        assert 3 <= arrivals[0] - player["seconds"] <= 6
    assert any(player["seconds"] <= r["seconds"] < arrivals[0] and (r["state"]["mark"] or 0) > 0 for r in rows)
    end = event("end")
    assert "Finished: True" in end["parent"] and "Finished: True" in end["wave"]
    if faction == "grizzlies":
        garrison = event("offer")["garrisonDuties"].values()
        assert all(any(f"station={role} " in d and f"mission={mission}" in d for d in garrison)
                   for role in ("Outpost", "Ordinary"))
    def participants(counter):
        return {actor for actor, samples in history.items()
                if any(re.search(rf"\b{counter}=[1-9]\d*", h["duty"]) for _, h in samples)}
    ordered, checked = participants("orders"), participants("checkedRooms")
    assert checked and checked <= ordered
    return arrivals, len(ordered), len(checked), len(participants("covered"))


if __name__ == "__main__":
    with ZipFile(Path(__file__).resolve().parents[1] / "archives/contract-waves.zip") as data:
        manifest = json.loads(data.read("manifest.json"))
        assert manifest["coop"]["game"] == manifest["campaign"]["game"] == manifest["grizzlies"]["game"]
        for mode, campaign, faction in (("coop", False, "ghost"), ("campaign", True, "ghost"),
                                       ("grizzlies", True, "grizzlies")):
            trace = data.read(mode + ".jsonl")
            assert hashlib.sha256(trace).hexdigest() == manifest[mode]["trace"]
            if campaign:
                assert manifest[mode]["save"]["vitality"] == {"CrewVitalityMultiplier": 1, "NonCrewVitalityMultiplier": 1}
            rows = [json.loads(line) for line in trace.splitlines()]
            times, ordered, checked, covered = verify(rows, campaign, faction)
            print(mode, "three verified waves at", times, "hunters with orders", ordered,
                  "with completed checks", checked, "with relief confirmed", covered)
