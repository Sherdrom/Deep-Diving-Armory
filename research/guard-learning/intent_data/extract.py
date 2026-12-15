"""Read one pinned historical demonstration bank. Never run code from an archive."""
import argparse
from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile, BadZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from validation_series.summary import (Archive, SEATS, decode, file_hash, key, require,
                                       same, sha, subset, vector)

LIB = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
VERIFIED = "resident-100verified-20261215-d16036959e45.zip"
PROOF = "f9513a652a0abe31ce7f8f578ae205beafd5ea3f14e9bad51fd79e075a6abed5"
FINISH = "resident-finished-0348-bacca8d8af84b586.json"
HEAD = "d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0"
PLAN = "bacca8d8af84b58665b4b0c8c716eda52e1b72f80e4537d5a32d83ffb43220c6"
GRANT = "5ce9024ee93d6565baac1bb30dffbadf8d99e89976732abd8064d90dd6008e76"
OPENING = "dda-duty-27255"
GEOMETRY = "deep_meet_on_the_battleground:71:40"
PRE = ("game", "seat", "frame", "call", "origin")
POST = ("ranked", "goal", "options", "selected")


def catalogue():
    """The aggregate audit pins all 25 ZIPs. The published head independently pins the chain."""
    blob = (LIB / VERIFIED).read_bytes()
    require(sha(blob) == PROOF, "100-game audit SHA")
    with ZipFile(io.BytesIO(blob)) as z:
        audit = decode(z.read("audit.json"))
        require(sha(z.read(FINISH)) == HEAD, "audited publication")
    subset(audit, "audit", status="MATCH", waveCount=25)
    subset(audit["segment"], "segment", firstBatch=299, lastBatch=348, firstWave=1, through=348,
           planPinned=True, grantPinned=True)
    subset(audit["totals"], "totals", games=100, batches=50, updates=50)
    require(len(audit["archives"]) == len(audit["waves"]) == 25, "wave count")
    entries = []
    name, pin, next_head = FINISH, HEAD, audit["final"]
    for wave in range(25, 0, -1):
        last = 298+2*wave
        where = f"wave {wave}"
        require(name == f"resident-finished-{last:04d}-{PLAN[:16]}.json", where+" publication")
        raw = (LIB/name).read_bytes()
        require(sha(raw) == pin, where+" publication SHA")
        doc = decode(raw)
        source, ref = audit["archives"][wave-1], audit["waves"][wave-1]
        auth = dict(firstBatch=last-1, grant=GRANT, plan=PLAN, wave=wave)
        require(source["name"] == f"resident-wave-{last:04d}-{PLAN[:16]}.zip", where+" ZIP name")
        subset(ref, where, authorization=auth)
        subset(doc, where, schema="resident-finished/1", status="PASS", lastBatch=last,
               authorization=auth, archive=dict(file=source["name"], sha256=source["sha256"]),
               receipt=source["receipt"], request=ref["request"], head=next_head)
        entries.append((doc, ref["workers"]))
        previous = doc["previous"]
        name, pin = previous["file"], previous["pin"]
        next_head = {k: previous[k] for k in ("cursor", "step", "model", "state")}
    same(next_head, audit["initial"], "initial checkpoint")
    return reversed(entries), audit["totals"]


def ranked_choice(call, wire, rank, request, ids, sequence, rank_number):
    """Return only the actual legal row. Do not choose by maximum score."""
    game, seat = call["game"], call["seat"]
    legal = rank["legal"]
    require(type(legal) is list and len(legal) <= 64 and
            all(type(i) is int for i in legal) and len(set(legal)) == len(legal), "legal IDs")
    subset(rank, "rank", episode=game, seat=seat, id=ids[SEATS.index(seat)], seq=sequence,
           room=call["origin"], frame=call["frame"])
    ctx = dict(game=game, seat=seat, origin=call["origin"], frame=call["frame"],
               opening=OPENING, geometry=GEOMETRY, legal=legal, seq=sequence, call=rank_number)
    same(wire["context"], ctx, "wire context")
    packet = wire["packet"]
    subset(packet, "descriptor", version="route-descriptor/1")
    same([x["id"] for x in packet["rows"]], legal, "candidate order")
    rows = [x["values"] for x in packet["rows"]]
    require(all(vector(x, 6) and all(0 <= v <= 1 for v in x) for x in rows), "six values")
    subset(request, "signed request", seat=seat, call=rank_number, rows=rows)
    i = request["index"]
    require(type(i) is int and (0 <= i < len(rows) if rows else i == -1), "chosen index")
    target = legal[i] if rows else None
    subset(rank["pick"], "rank pick", status="external", actual=target if rows else 0)
    return legal, target, [float(v) for v in rows[i]] if rows else None


def calls(stream, game, requests, sides=None):
    """Consume exactly one runtime segment. Capture the five inputs at enter, seal at return."""
    rows = []
    count, ranks, sequences = (dict.fromkeys(SEATS, 0) for _ in range(3))
    goals = {}
    current = wire = selected = expected_target = legal = seek = None
    index = resumes = last = 0
    need = "starts"
    for ordinal, item in enumerate(stream, 1):
        channel, frame, d = item["channel"], item["frame"], item["data"]
        where = f"{game} runtime:{ordinal} {channel}"
        try:
            require(item["episode"] == game, "row episode")
            require(type(item["ordinal"]) is int and item["ordinal"] == ordinal, "row ordinal")
            require(type(frame) is int and last <= frame <= 5400, "frame")
            require(need is None or need == channel, "expected "+str(need))
            if channel in ("starts", "route_inputs", "ranks", "senses", "positions"):
                require(channel == need, "out of order")
            last, need = frame, None
            if sides is not None and channel in sides:
                same(next(sides[channel], None), d, "side table")
            if "episode" in d:
                require(d["episode"] == game, "foreign data")
            if current is not None:
                require(frame == current["frame"], "call crossed frames")
                require(channel in ("before", "route_inputs", "ranks", "execution", "return",
                                    "actions", "switches"), "nested call")
            if channel == "starts":
                ids = d["ids"]
                require(d["episode"] == game and frame == 0 and len(ids) == 2 and ids[0] != ids[1]
                        and all(type(x) is int for x in ids), "starts")
            elif channel == "enter":
                seat = d["seat"]
                require(seat in SEATS and seek is None and type(d["origin"]) is int, "enter")
                count[seat] += 1
                subset(d, "call", call=count[seat])
                current = dict(game=game, seat=seat, frame=frame, call=d["call"], origin=d["origin"])
                wire = selected = expected_target = legal = None
            elif channel == "before":
                require(current and d["seat"] == current["seat"] and wire is None, "before seat")
                need = "route_inputs"
            elif channel == "route_inputs":
                require(sha(d["wire"].encode()) == d["binding"], "wire binding")
                wire = decode(d["wire"])
                need = "ranks"
            elif channel == "ranks":
                seat = current["seat"]
                ranks[seat] += 1
                require(index < len(requests), "unsigned ranking")
                legal, expected_target, selected = ranked_choice(
                    current, wire, d, requests[index], ids, sequences[seat]+1, ranks[seat])
                goals[seat] = expected_target
                index += 1
                need = "execution" if legal else "return"
            elif channel == "execution":
                seat = d["seat"]
                require(seat in SEATS and seat in goals and goals[seat] is not None, "execution seat")
                sequences[seat] += 1
                subset(d, "execution", goal=goals[seat], seq=sequences[seat])
                if current is None:
                    require(seek == (seat, frame, d["goal"]) and d["legal"] is None, "cache recovery")
                    resumes += 1
                else:
                    require(current["seat"] == seat and bool(legal), "fresh execution")
                    subset(d, "execution", legal=legal, origin=current["origin"])
                    need = "return"
            elif channel == "return":
                require(current is not None, "orphan return")
                seat = current["seat"]
                subset(d, "return", seat=seat, call=current["call"])
                goal = d["target"]
                require(goal is None or type(goal) is int, "return target type")
                if legal:
                    require(goal == expected_target, "return target")
                elif legal == []:
                    require(goal in (None, 0), "empty target")
                else:
                    require(goal is None or goal == goals.get(seat), "cache target")
                rows.append(dict(current, ranked=wire is not None, goal=goal,
                                 options=len(legal) if legal else 0, selected=selected))
                current = None
            elif channel == "seek_enter":
                seat = d["seat"]
                require(seek is None and seat in goals and d["goal"] == goals[seat], "seek binding")
                seek = (seat, frame, d["goal"])
            elif channel == "seek_return":
                require(seek == (d["seat"], frame, d["goal"]), "seek return")
                seek = None
            elif channel == "closure":
                require(seek is None and index == len(requests), "missing request or unfinished seek")
                end = frame
                subset(d, "closure", episode=game, end=frame, counts=sequences, lost=False, fallbacks=0)
                need = "senses"
            elif channel == "senses":
                require(d["episode"] == game and frame == end, "senses binding")
                need = "positions"
            elif channel == "positions":
                require(d["episode"] == game and frame == end, "positions binding")
                return rows, ordinal, resumes
            else:
                require(channel in ("switches", "actions", "callback", "callback_return"),
                        "unknown channel")
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            raise ValueError(f"{where}: {exc}") from exc
    raise ValueError(f"{game} truncated runtime")


def slot_games(ar, doc, request, member, slot):
    slot_no = "ab".index(slot)
    spec = request["table"][slot]
    wave = doc["authorization"]["wave"]
    base = f"output/{slot}/"
    cap = base+"capture/"
    plan, jobs, freeze = [ar.obj(base+k+".json", spec[k]) for k in ("plan", "jobs", "freeze")]
    subset(freeze, "freeze", keys=spec["keys"], name=slot, jobs=spec["jobs"], plan=spec["plan"],
           permit=spec["permit"])
    subset(ar.obj(base+"claim.json"), "slot claim", request=doc["request"], label=slot,
           freeze=spec["freeze"])
    subset(member, "member", status="PASS", jobs=2)
    result = ar.obj(base+"result.json", member["claims"])
    subset(result, "result", pid=member["pid"], status="PASS", exit=0, deleted=True)
    require(all(len(x) == 2 for x in (spec["keys"], jobs, plan["jobs"], member["counts"],
                                      result["decisions"])), "two games per slot")
    tail = result["handoff"]["tail"]
    runtime_sha = ar.digests["run/"+cap+"runtime.jsonl"]
    subset(tail, "signed runtime", runtime=runtime_sha)
    with ExitStack() as stack:
        checksum = hashlib.sha256()
        stream = ar.rows(cap+"runtime", stack, checksum)
        sides = {k: ar.rows(cap+k, stack) for k in ("starts", "route_inputs", "ranks", "closure")}
        end = 0
        for index, game in enumerate(spec["keys"]):
            subset(jobs[index], "job", episode=game, opening=OPENING, geometry=GEOMETRY, mode="N",
                   seed=27255, tier=8, rooms=[71, 71, 40], lifeRule="n8-single-life/1")
            subset(plan["jobs"][index], "plan job", episode=game, ordinal=index, arm="L", source="hot/1",
                   opening=OPENING, geometry=GEOMETRY, stream=dict(slot=slot_no))
            subset(ar.obj(cap+game+".registration"), "registration", game=game,
                   opening=OPENING, geometry=GEOMETRY)
            dec, packet, release, prefix = [ar.obj(f"{base}{k}{index}.json")
                                             for k in ("decision", "packet", "release", "prefix")]
            same(dec, result["decisions"][index], "signed decision")
            same(dec["stats"], member["counts"][index], "signed counts")
            subset(dec, "decision", job=game, index=index, retained=0)
            subset(release, "release", record=key(dec), offer=dec["offer"])
            subset(packet, "packet", game=game, index=index, slot=slot_no, step=doc["previous"]["step"]+index)
            ep = dec["episodeData"]
            subset(ep, "sample binding", game=game, slot=slot_no, model=packet["model"], start=packet["start"])
            rows, length, resumed = calls(stream, game, ep["requests"], sides)
            subset(prefix, "raw prefix", runtime=checksum.hexdigest(), offer=dec["offer"],
                   beforeAck=True, pid=member["pid"], index=index, freeze=spec["freeze"])
            new = sum(row["ranked"] for row in rows)
            subset(dec["stats"], "raw calls", choose=len(rows), new=new, draws=new,
                   cache=len(rows)-new, resumed=resumed)
            src = dict(archive=doc["archive"]["file"], sha256=doc["archive"]["sha256"],
                       receipt=doc["receipt"], runtime=runtime_sha, firstLine=end+1, lastLine=end+length)
            end += length
            yield game, rows, src, resumed
        require(next(stream, None) is None and all(next(s, None) is None for s in sides.values()),
                "trailing slot data")
        subset(tail, "tail", rows=end, runtime=checksum.hexdigest())


def wave_games(doc, workers):
    source = doc["archive"]
    with (LIB / source["file"]).open("rb") as f:
        require(file_hash(f) == source["sha256"], "archive SHA")
        f.seek(0)
        with ZipFile(f) as z:
            ar = Archive(z)
            require(ar.receipt_sha == doc["receipt"], "published receipt SHA")
            request = ar.obj("pending/request.json", doc["request"])
            subset(request, "request", schema="resident-training/1", mode="series", cap=2,
                   groups=[["a", "b"]], parent=doc["previous"]["state"], authorization=doc["authorization"])
            receipt = ar.receipt
            subset(receipt, "receipt", status="PASS_RESIDENT_TRAINING", request=doc["request"],
                   distinctGames=4, officialUpdates=2, authorization=doc["authorization"],
                   parent=request["parent"], privateHead=doc["head"]["state"])
            subset(receipt["training"], "committed", phase="COMPLETE", accepted=4, updates=2,
                   batches=2, parent=doc["head"])
            signed = ar.obj("wave-a-b/signed.json")
            subset(receipt["engine"], "engine", status="PASS", request=doc["request"], jobs=4,
                   hashes=[key(signed)], workers=workers)
            require(len(workers) == len(set(workers)) == len(signed["members"]) == 2, "workers")
            for slot, pid, member in zip("ab", workers, signed["members"]):
                subset(member, "slot PID", pid=pid)
                for index, data in enumerate(slot_games(ar, doc, request, member, slot)):
                    yield slot, index, data


def game_entry(wave, slot, index, game, rows, first, source):
    seats = {s: sum(row["seat"] == s for row in rows) for s in SEATS}
    require(sum(seats.values()) == len(rows), "unknown seat")
    return dict(wave=wave, slot=slot, index=index, batch=297+2*wave+index, game=game,
                split="train" if wave <= 20 else "validation", seats=seats, rows=len(rows),
                firstLine=first, frameRange=[rows[0]["frame"], rows[-1]["frame"]] if rows else None,
                source=source)


def extract():
    publications, totals = catalogue()
    events = bytearray()
    games, seen = [], set()
    n = ranked = resumed = 0
    for doc, workers in publications:
        wave = doc["authorization"]["wave"]
        try:
            for slot, index, (game, rows, src, recovery) in wave_games(doc, workers):
                require(game not in seen, "reused game")
                seen.add(game)
                games.append(game_entry(wave, slot, index, game, rows, n+1, src))
                for row in rows:
                    require(tuple(row) == PRE+POST, "event columns")
                    events.extend((json.dumps(row, separators=(",", ":"), allow_nan=False)+"\n").encode())
                    ranked += row["ranked"]
                n += len(rows)
                resumed += recovery
        except (KeyError, IndexError, TypeError, ValueError, BadZipFile, OSError) as exc:
            raise ValueError(f"wave {wave}: {exc}") from exc
    subset(totals, "published totals", games=len(games), choose=n, new=ranked,
           draws=ranked, cache=n-ranked, resumed=resumed)
    manifest = dict(schema="intent-data/1", source=dict(plan=PLAN, verified=VERIFIED, sha256=PROOF,
                    publication=FINISH, publicationSHA256=HEAD, firstBatch=299, lastBatch=348),
                    events=dict(file="events.jsonl", rows=n, sha256=sha(events)),
                    games=games)
    return events, manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="new temporary directory outside the repository")
    out = p.parse_args().out.expanduser().resolve()
    require(not out.exists() and out.parent.is_dir(), "use a new directory with an existing parent")
    repo = Path(__file__).resolve().parents[3]
    for forbidden in (repo, LIB.resolve()):
        require(out != forbidden and forbidden not in out.parents, "repository/archive output forbidden")
    events, manifest = extract()
    data = (json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2)+"\n").encode()
    out.mkdir(mode=0o700)
    for name, raw in (("events.jsonl", events), ("manifest.json", data)):
        with (out/name).open("xb") as f:
            f.write(raw)
    print(json.dumps(dict(out=str(out), games=len(manifest["games"]), events=manifest["events"],
                          manifestSHA256=sha(data))))


if __name__ == "__main__":
    main()
