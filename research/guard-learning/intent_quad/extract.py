"""Replay-only extraction from the two pinned quad archives. No engine or policy calls."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys
from zipfile import ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intent_data.extract import LIB, HEAD, OPENING, GEOMETRY, PRE, POST, calls
from validation_endurance.audit import Evidence, MODEL, PARENT, ROOT, SLOTS
from validation_endurance.streams import Tape
from validation_series.summary import SEATS, decode, file_hash, key, require, same, sha, subset

SPLIT = "replay-only"
N = 25
SCOPE = "isolated-endurance"
PUBLIC_RECEIPT = "49c193f5f4bcfeb1306de7c8351916275ca5a50ac3deeed8201ff04fdce76f03"
# quad/RESULT.md and the request and approval bound by each original receipt.
SOURCES = {
    "A": dict(run="en2b1fd1fad719", archive="resident-quad-A-en2b1fd1fad719.zip",
              sha256="5c7c0fbdc452b7760e8944e50a778989b26294ac941111119568cf2eb40acd3c",
              receipt="31fb0b7eac9566c6d465894bd7262d68017c744d06cd16b57667fd858d4994f7",
              request="0f8b70a2a182a988683c4ffac3e65e3c97a1244212efb46ebf806e054b7a8a95",
              approval="c41447140dd87b8832071aa12782e9e66be9827fa4cb384674d82b1b09dcf786"),
    "B": dict(run="en8d52a510ae08", archive="resident-quad-B-en8d52a510ae08.zip",
              sha256="23d8d4e4eab79e2a4866d86be35912003ecd44cd3ac3ec14707c43c10e90f6f5",
              receipt="404c38f97b3c8900cad638851366ee603326da63ca3f6b385f9fdcc6722f66b3",
              request="5dc7f9248b1674f497abf863f2da27abc581fac7ef9e2e2896d5d9891338a8ac",
              approval="be90646140317e71063d00bfa48f262fea271f465dc5c6f693fd684752062ed5"),
}


def pinned(ar, name, digest):
    obj, actual = ar.read(name+".json")
    require(actual == digest, "digest "+name)
    return obj


def bindings(ar, src):
    raw = ar.z.read("evidence/receipt.json")
    require(sha(raw) == src["receipt"], "receipt digest")
    r, req = decode(raw), pinned(ar, "pending/request", src["request"])
    subset(req, "request", schema="endurance/1", cap=N, groups=[list(SLOTS)], parent=PARENT,
           model="hot/1", privateUpdates=N, officialUpdates=0, training=False, updates=0)
    subset(r, "signed", status="PASS_PRIVATE_ENDURANCE", request=src["request"],
           approval=src["approval"], parent=PARENT, study=req["study"], distinctGames=2*N,
           approvedForTraining=False, officialUpdates=0, privateUpdates=N)
    study = pinned(ar, "pending/study", req["study"])
    subset(study, "study", schema="endurance-study/1", scope=SCOPE, run=src["run"],
           domain="endurance/1/"+src["run"], opening=27255, batch=348, publication=HEAD,
           receipt=PUBLIC_RECEIPT, parent=PARENT, model=MODEL, step=219, seed=110,
           holdout=False, approved=False, training=False, games=N*2, cap=N)
    claim, claim_id = ar.read("claim.json")
    subset(claim, "claim", schema="endurance-claim/1", run=src["run"], keys=req["table"],
           request=src["request"], approval=src["approval"], study=req["study"])
    window, win_id = ar.read("window.json")
    subset(ar.obj("complete"), "complete", claim=claim_id, window=win_id)
    subset(ar.obj("spent"), "spent", request=src["request"], keys=req["table"], training=False)
    summary = pinned(ar, "summary", window["summary"])
    same(summary, r["engine"], "engine receipt")
    same(window["request"], src["request"], "window request")
    signed, sig = ar.read("wave-a-b/signed.json")
    subset(summary, "engine", status="PASS", request=src["request"], hashes=[sig], jobs=2*N,
           authorized=False, training=False, updates=0)
    require(len(signed["members"]) == len(set(summary["workers"])) == len(summary["workers"]) == 2,
            "workers")
    return req, r, study, signed["members"]


def parents(ar, req, r, study):
    """Check the private sequence by digest, without reading reward, metrics or training inputs."""
    fork = pinned(ar, "pending/fork", req["fork"])
    require(key(dict(fork, cursor=12441)) == PARENT and key(fork["model"]) == MODEL, "fork")
    head = dict(cursor=study["cursor"], state=req["fork"], model=MODEL, step=219)
    same(fork["cursor"], head["cursor"], "private cursor")
    hot = ar.obj("hot/result")
    same(hot, r["training"], "private receipt")
    subset(hot, "private completion", phase="COMPLETE", accepted=N*2, batches=N, updates=N)
    base = "hot/"+hot["id"]+"/"
    subset(pinned(ar, base+"plan", hot["id"]), "private plan", release=r["request"],
           scope=SCOPE, parent=head, batches=N)
    state = ar.obj(base+"state")
    subset(state, "private history", id=hot["id"], phase="COMPLETE", pending=None)
    require(len(state["history"]) == len(r["batches"]) == N, "batch count")
    chain = []
    for i, (h, batch) in enumerate(zip(state["history"], r["batches"])):
        path = base+f"batch-{i+1:05d}/"
        games = [req["table"][s]["keys"][i] for s in SLOTS]
        subset(pinned(ar, path+"window", h["window"]), "two keys", n=i, games=games,
               names=list(SLOTS), step=head["step"], model=head["model"],
               state=head["state"], start=head["cursor"])
        counts = batch["counts"]
        require(len(counts) == 2 and all(type(c) is int and c >= 0 for c in counts), "draw counts")
        subset(batch, "private batch", parent=219+i, child=220+i)
        subset(h, "history", status="PASS", previous=head["state"], start=head["cursor"],
               draws=sum(counts), retired=abs(counts[0]-counts[1]))
        chain.append(head)
        child = pinned(ar, path+"child", h["child"]["state"])
        subset(child, "child", previous=head["state"], cursor=head["cursor"]+2*max(counts),
               policy=key(child["model"]), step=220+i)
        subset(child["model"], "model", parent=head["model"], step=220+i)
        head = h["child"]
        subset(head, "next identity", model=child["policy"], cursor=child["cursor"], step=220+i)
    require(head == state["parent"] == hot["parent"] and head["state"] == r["privateHead"],
            "private tail")
    return chain


def check_requests(ep, game, number, head, count):
    subset(ep, "personal stream", game=game, slot=number, start=head["cursor"], model=head["model"])
    require(len(ep["requests"]) == count, "request count")
    for k, ticket in enumerate(ep["requests"]):
        subset(ticket, "draw", counter=head["cursor"]+2*k+number)


def slot_games(ar, src, slot, req, r, study, member, chain):
    num, spec = SLOTS.index(slot), req["table"][slot]
    pid = r["engine"]["workers"][num]
    base = f"output/{slot}/"
    cap = base+"capture/"
    plan, jobs, freeze = (pinned(ar, base+k, spec[k]) for k in ("plan", "jobs", "freeze"))
    subset(freeze, "freeze", name=slot, keys=spec["keys"], jobs=spec["jobs"],
           plan=spec["plan"], permit=spec["permit"])
    subset(plan, "lane", cap=N, authorized=False, scope=SCOPE, model="hot/1")
    subset(ar.obj(base+"claim"), "slot claim", request=src["request"], freeze=spec["freeze"], label=slot)
    subset(member, "member", pid=pid, status="PASS", jobs=N)
    result = pinned(ar, base+"result", member["claims"])
    subset(result, "result", status="PASS", pid=pid, exit=0, deleted=True, authorized=False, updates=0)
    require(all(len(x) == N for x in (plan["jobs"], jobs, spec["keys"], result["decisions"],
                                      member["counts"], chain)), "lane size")
    with ExitStack() as stack:
        def tape(name):
            return Tape(stack.enter_context(ar.z.open(ROOT+cap+name+".jsonl")), name)

        runtime = tape("runtime")
        tables = {k: tape(k) for k in ("starts", "route_inputs", "ranks", "closure")}
        sides = {k: iter(t.next, None) for k, t in tables.items()}
        stream = iter(runtime.next, None)
        for i, game in enumerate(spec["keys"]):
            h = chain[i]
            require(game.endswith(f"-{src['run']}-{slot}-{i}-L"), "slot key")
            subset(jobs[i], "job", episode=game, mode="N", seed=27255, tier=8, rooms=[71, 71, 40],
                   opening=OPENING, geometry=GEOMETRY, lifeRule="n8-single-life/1")
            subset(plan["jobs"][i], "plan job", episode=game, ordinal=i, arm="L", source="hot/1",
                   scope=SCOPE, opening=OPENING, geometry=GEOMETRY, authorized=False, trainable=False,
                   stream=dict(slot=num, domain=study["domain"]))
            subset(ar.read(cap+game+".registration")[0], "registration", game=game,
                   opening=OPENING, geometry=GEOMETRY)
            decision, digest = ar.read(base+f"decision{i}.json")
            same(decision, result["decisions"][i], "signed decision")
            subset(decision, "decision", index=i, job=game, retained=0)
            same(decision["stats"], member["counts"][i], "signed counts")
            subset(ar.obj(base+f"release{i}"), "release", record=digest, offer=decision["offer"])
            pkt = ar.obj(base+f"packet{i}")
            subset(pkt, "packet", step=h["step"], state=h["state"], model=h["model"],
                   start=h["cursor"], domain=study["domain"], game=game, slot=num, index=i)
            require(sha(pkt["weights"].encode()) == h["model"], "packet identity")
            ep = decision["episodeData"]
            check_requests(ep, game, num, h, r["batches"][i]["counts"][num])
            start, offset = runtime.lines, runtime.size
            rows, length, resumed = calls(stream, game, ep["requests"], sides)
            prefix = ar.obj(base+f"prefix{i}")
            mark = runtime.mark()["sha256"]
            subset(prefix, "prefix", index=i, runtime=mark, offer=decision["offer"], pid=pid,
                   beforeAck=True, freeze=spec["freeze"])
            same(prefix["delta"]["runtime"], dict(start=offset, end=runtime.size, first=start,
                                                  rows=length), "runtime segment")
            subset(ar.read(base+f"gate{i}.ready")[0], "gate", index=i, pid=pid, episode=game, runtime=mark)
            new = sum(x["ranked"] for x in rows)
            subset(decision["stats"], "calls", choose=len(rows), new=new, draws=new,
                   cache=len(rows)-new, resumed=resumed)
            source = dict(src, domain=study["domain"], freeze=spec["freeze"], decision=digest,
                          runtime=result["handoff"]["tail"]["runtime"], firstLine=start+1,
                          lastLine=runtime.lines, step=h["step"], state=h["state"], model=h["model"])
            yield game, i, rows, source
        for t in (runtime, *tables.values()):
            t.finish()
        subset(result["handoff"]["tail"], "slot tail", rows=runtime.lines, runtime=runtime.mark()["sha256"])


def game_entry(group, slot, index, game, rows, first, source):
    seats = {s: sum(x["seat"] == s for x in rows) for s in SEATS}
    require(sum(seats.values()) == len(rows) and all(x["game"] == game for x in rows), "episode rows")
    return dict(game=game, split=SPLIT, group=group, slot=slot, index=index, rows=len(rows),
                seats=seats, firstLine=first, frameRange=[rows[0]["frame"], rows[-1]["frame"]]
                if rows else None, source=source)


def extract():
    data, entries, seen = bytearray(), [], set()
    n = 0
    for group, src in SOURCES.items():
        with (LIB/src["archive"]).open("rb") as file:
            require(file_hash(file) == src["sha256"], "archive SHA "+group)
            file.seek(0)
            with ZipFile(file) as z:
                ar = Evidence(z)
                req, receipt, study, members = bindings(ar, src)
                chain = parents(ar, req, receipt, study)
                for slot, member in zip(SLOTS, members):
                    games = slot_games(ar, src, slot, req, receipt, study, member, chain)
                    for game, i, rows, source in games:
                        require(game not in seen, "reused game")
                        seen.add(game)
                        entries.append(game_entry(group, slot, i, game, rows, n+1, source))
                        for row in rows:
                            require(tuple(row) == PRE+POST, "event fields")
                            data.extend((json.dumps(row, separators=(",", ":"), allow_nan=False)+"\n").encode())
                        n += len(rows)
    require(len(entries) == 4*N, "episode coverage")
    return data, dict(schema="intent-quad/1", split=SPLIT,
                      source=dict(publication=HEAD, receipt=PUBLIC_RECEIPT, step=219,
                                  state=PARENT, model=MODEL, opening=27255, groups=SOURCES),
                      events=dict(file="events.jsonl", rows=n, sha256=sha(data)), games=entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new directory outside repo and archive")
    out = parser.parse_args().out.expanduser().resolve()
    require(out.parent.is_dir() and not out.exists(), "require new output directory")
    for root in (Path(__file__).resolve().parents[3], LIB.resolve()):
        require(out != root and root not in out.parents, "protected output location")
    events, manifest = extract()
    raw = (json.dumps(manifest, indent=2, allow_nan=False)+"\n").encode()
    out.mkdir(mode=0o700)
    for name, data in (("events.jsonl", events), ("manifest.json", raw)):
        with (out/name).open("xb") as f:
            f.write(data)
    print(json.dumps(dict(out=str(out), games=len(manifest["games"]), events=manifest["events"],
                          manifestSHA256=sha(raw))))


if __name__ == "__main__":
    main()
