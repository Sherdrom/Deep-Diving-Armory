"""Read the signed wk17/W1 L219 demonstration stream. Offline, replay only."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intent_data.extract import LIB, PRE, POST
from validation_series.summary import SEATS, decode, key, require, same, sha, subset, vector

ARCHIVE = "native-eval-wk17-59af987a085a.zip"
PIN = "59af987a085a073f3a327efd8a6566bdf9e840416982ff036b5280a246bb2177"
COMPLETE = "da6249ab3a9d1a30b781b820ee0289062411f0551ebac78c1b4bb8048f9dac1e"
PANEL = "e797b578a0cbeea4d8f0372b0aa513d229780d7b4288c5690446466067a1e833"
POLICY = dict(mode="L", model="a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e",
              state="ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393")
W1 = "deep_meet_on_the_battleground1"
SUB = "6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412"
SEEDS = [210058, 210398, 210442, 211159, 211450, 211287]
SERIES = ("wk17n", "wk17l", "wk17f")
SPLIT = "replay-only"


class Files:
    """Check the inventory, but inflate only the members needed for the chosen lane."""
    def __init__(self, z, root=""):
        self.z, self.root = z, root
        self.pins = {}
        for row in z.read(root+"SHA256SUMS").decode().splitlines():
            digest, name = row.split("  ", 1)
            require(name not in self.pins, "repeated member digest")
            self.pins[name] = digest
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        require(len(names) == len(set(names)) and
                set(names) == {root+n for n in (*self.pins, "SHA256SUMS")}, "ZIP inventory")

    def read(self, name, pin=None):
        raw = self.z.read(self.root+name)
        require(sha(raw) == self.pins[name] and (pin is None or pin == self.pins[name]),
                "SHA256 "+name)
        return raw

    def obj(self, name, pin=None):
        return decode(self.read(name, pin))


def check_lane(slot, repeat, lane, published):
    require(type(repeat) is int and repeat in (1, 2) and slot == "ab"[repeat-1], "rotation")
    subset(published, "published L219", model=POLICY["model"], state=POLICY["state"], step=219)
    same(lane, dict(role="L", published=published), "physical L219 lane")


def panel(files):
    done = files.obj("completed.json", COMPLETE)
    subset(done, "campaign", status="COMPLETE", index=PANEL, games=72, training=False,
           finalHoldout=False, promotion=False)
    index = files.obj("panel/index.json", PANEL)

    def read(name):
        return files.obj("panel/"+name+".json", index[name+".json"])

    design, lineage = read("design"), read("lineage")
    subset(design, "design", schema="frozen-panel-design/1", tag="wk17", repeats=2,
           training=False, updates=50, finalHoldout=False, promotion=False)
    pub, = (dict(x) for x in lineage if x["step"] == 219)
    pub.pop("cursor")
    contrasts = done["contrasts"]
    require(set(contrasts) == set(SERIES), "series")
    projected = {}
    for series in SERIES:
        c, plan = contrasts[series], read("score-"+series)
        same(c["plan"], index["score-"+series+".json"], "plan digest")
        subset(plan, series, schema="n8-paired-plan/1", series=series, repeats=2, seeds=SEEDS)
        same(plan["arms"]["A"], POLICY, "arm A")
        require(plan["arms"]["B"] != POLICY and len(c["archives"]) == 6, "contrast")
        for g in c["projected"]["games"]:
            if g["arm"] == "A":
                k = (series, g["repeat"], g["seed"])
                require(k not in projected and g["policy"] == POLICY, "projected identity")
                projected[k] = g
    expected = {(s, r, seed) for s in SERIES for r in (1, 2) for seed in SEEDS}
    require(set(projected) == expected and len(design["jobs"]) == 18, "panel coverage")
    for job in design["jobs"]:
        series, group, repeat = job["series"], job["group"], job["repeat"]
        run, slot = job["run"], job["childSlot"]
        require(group in (1, 2, 3) and run == f"{series}{group}{repeat}", "run name")
        spec, registry = read(run), design["groups"][group-1]["registry"]
        seeds = SEEDS[2*group-2:2*group]
        subset(spec, run, schema="native-eval/1", run=run, registry=registry, seeds=seeds,
               holdout=False, training=False, updates=0)
        check_lane(slot, repeat, spec["lanes"][slot], pub)
        same([o["seed"] for o in registry["openings"]], seeds, "group order")
        ref = files.obj(f"runs/{run}.json")
        ref["archive"] = Path(ref["archive"]).name  # no access to historical absolute paths
        subset(ref, "ZIP binding", archive=run+".zip", childSlot=slot, repeat=repeat, series=series)
        require(contrasts[series]["archives"].count(ref) == 1, "completed archive")
        projections = [projected.pop((series, repeat, seed)) for seed in seeds]
        raw = files.read("runs/"+ref["archive"], ref["sha256"])
        with ZipFile(BytesIO(raw)) as z:
            yield Files(z, "evidence/"), design, spec, ref, projections
    require(not projected, "incomplete panel")


def rank(current, job, ids, seq, fresh, wire, d, control):
    """Bind a newly ranked call to the external selection, never to the native score."""
    game, s, frame = current["game"], current["seat"], current["frame"]
    actor, legal = ids[SEATS.index(s)], d["legal"]
    require(type(legal) is list and len(legal) <= 64 and all(type(x) is int for x in legal)
            and len(set(legal)) == len(legal), "legal IDs")
    subset(d, "rank", episode=game, seat=s, id=actor, seq=seq, frame=frame, room=current["origin"])
    require(wire["binding"] == sha(wire["wire"].encode()), "wire digest")
    obj = decode(wire["wire"])
    common = dict(game=game, seat=s, seq=seq, call=fresh, frame=frame)
    same(obj["context"], dict(common, opening=job["opening"], geometry=job["geometry"],
                              origin=current["origin"], legal=legal), "context")
    packet = obj["packet"]
    subset(packet, "packet", version="route-descriptor/1")
    same([row["id"] for row in packet["rows"]], legal, "candidate order")
    values = [row["values"] for row in packet["rows"]]
    require(all(vector(x, 6) and all(0 <= n <= 1 for n in x) for x in values), "six columns")
    ticket = dict(common, binding=wire["binding"])
    ordinal, life, proposal, choice = control
    for event, kind in zip((life, proposal, choice), ("life_request", "proposal", "choice")):
        subset(event, kind, kind=kind, tick=frame, game=game)
    subset(life["data"], "person", slot=SEATS.index(s), id=actor, seq=seq)
    subset(proposal["data"], "proposal", ticket=ticket, mask=[True]*len(legal))
    sample = proposal["data"]["sample"]
    subset(sample, "counter", counter=ordinal)
    i = sample["index"]
    require(type(i) is int and (0 <= i < len(legal) if legal else i == -1), "sample index")
    target = legal[i] if legal else 0
    subset(choice["data"], "choice", ticket=ticket, source="frozen-six/1", n=ordinal+1,
           index=i, target=target)
    subset(d["pick"], "actual", status="external", actual=target)
    return legal, target, list(map(float, values[i])) if legal else None


def calls(stream, job, ids, control, sides=None):
    """One game. Freeze its input at enter, then fill only the four post-call fields."""
    game = job["episode"]
    require(len(ids) == 2 and len(set(ids)) == 2 and all(type(x) is int for x in ids), "actors")
    out, latest = [], {}
    seq, count, fresh = Counter(), Counter(), Counter()
    current = seek = wire = legal = selected = None
    expected, at, last, resumed = "starts", 0, 0, 0
    for n, item in enumerate(stream, 1):
        label = item["channel"]
        try:
            t, d = item["frame"], item["data"]
            subset(item, "runtime", ordinal=n, episode=game)
            require(type(t) is int and last <= t <= 5400, "frame")
            if expected is not None:
                require(label == expected, "expected "+expected)
            elif label in ("starts", "route_inputs", "ranks", "senses", "positions"):
                raise ValueError("unexpected "+label)
            if "episode" in d:
                same(d["episode"], game, "foreign episode")
            if sides is not None and label in sides:
                same(next(sides[label], None), d, "side table "+label)
            if current is not None:
                require(t == current["frame"] and label in ("before", "route_inputs", "ranks",
                        "execution", "return", "actions", "switches"), "split call")
            s = d.get("seat")
            expected, last = None, t
            if label == "starts":
                require(t == 0, "start clock")
                subset(d, "registration", episode=game, ids=ids)
            elif label == "enter":
                require(seek is None and s in SEATS and type(d["origin"]) is int, "enter")
                count[s] += 1
                subset(d, "enter", call=count[s])
                current = dict(game=game, seat=s, frame=t, call=d["call"], origin=d["origin"])
                wire = legal = selected = None
            elif label == "before":
                require(current and current["seat"] == s, "before seat")
                expected = "route_inputs"
            elif label == "route_inputs":
                wire = d
                expected = "ranks"
            elif label == "ranks":
                require(s == current["seat"] and at+3 <= len(control), "missing or foreign ticket")
                fresh[s] += 1
                legal, latest[s], selected = rank(current, job, ids, seq[s]+1, fresh[s], wire, d,
                                                   (at//3, *control[at:at+3]))
                at += 3
                expected = "execution" if legal else "return"
            elif label == "execution":
                require(s in latest, "execution seat")
                seq[s] += 1
                subset(d, "execution", seq=seq[s], goal=latest[s])
                if current is None:
                    require(seek == (s, t, d["goal"]) and d["legal"] is None, "cache recovery")
                    resumed += 1
                else:
                    require(legal and current["seat"] == s, "unranked execution in call")
                    subset(d, "fresh", origin=current["origin"], legal=legal)
                    expected = "return"
            elif label == "return":
                require(current and current["seat"] == s, "return seat")
                subset(d, "return", call=current["call"])
                target = d["target"]
                require(target is None or type(target) is int, "target type")
                require((target is None and not legal) or
                        (s in latest and latest[s] == target), "return target")
                out.append(dict(current, ranked=wire is not None, goal=target,
                                options=len(legal) if legal else 0, selected=selected))
                current = None
            elif label == "seek_enter":
                require(seek is None and s in latest and d["goal"] == latest[s], "seek")
                seek = (s, t, d["goal"])
            elif label == "seek_return":
                require(seek == (s, t, d["goal"]), "seek return")
                seek = None
            elif label == "closure":
                require(seek is None and at == len(control), "unused ticket or incomplete seek")
                subset(d, "close", episode=game, end=t, lost=False, fallbacks=0,
                       counts={seat: seq[seat] for seat in SEATS})
                end, expected = t, "senses"
            elif label in ("senses", "positions"):
                require(d["episode"] == game and t == end, "end identity")
                if label == "positions":
                    return out, n, resumed
                expected = "positions"
            else:
                require(label in ("actions", "switches", "callback", "callback_return"), "channel")
        except (KeyError, TypeError, IndexError, ValueError) as e:
            raise ValueError(f"{game} runtime ordinal {n} {label}: {e}") from e
    raise ValueError(game+" truncated runtime")


def lines(blob):
    require(not blob or blob.endswith(b"\n"), "truncated journal")
    return blob.splitlines(keepends=True)


def stream_binding(ev, start, pid, job, j, ids, slot_table, baseline, new):
    """Read control evidence for one episode, without projecting any outcome."""
    game, i = job["episode"], j["ordinal"]
    require(start < len(ev) and ev[start]["kind"] == "binding", "event offset")
    expected = dict(index=i, episode=game, job=key(j), deployment=key(job), cursor=0,
                    permit=slot_table["permit"], plan=slot_table["plan"], baseline=baseline,
                    source=j["source"], packet=j["packet"], authorized=False)
    same(ev[start]["data"], expected, "event binding")
    control, started, last = [], False, 0
    for n in range(start, len(ev)):
        v = ev[n]
        subset(v, "control row", game=game, pid=pid)
        require(type(v["tick"]) is int and v["tick"] >= last, "event clock")
        last = v["tick"]
        k = v["kind"]
        if k == "life_start":
            require(not started, "repeated life_start")
            subset(v["data"], "actors", ids=ids, episode=game, rule="n8-single-life/1")
            started = True
        elif k in ("life_request", "proposal", "choice"):
            require(started, "ticket before registration")
            control.append(v)
        elif k == "round_end":
            require(started and len(control) == 3*new, "control count")
            subset(v["data"], "round_end", episode=game, index=i, requests=new, cursor=new,
                   updates=0, authorized=False)
            return control, n+1
        elif k in ("fault", "binding") and n != start:
            raise ValueError("broken control sequence")
    raise ValueError("missing round_end")


def lane(files, design, spec, ref, projections):
    run, slot = spec["run"], ref["childSlot"]
    base = "run/output/"+slot+"/"
    cap = base+"capture/"
    rec = files.obj("receipt.json", ref["receipt"])
    subset(rec, "receipt", schema="native-eval-receipt/1", status="PASS_NATIVE_EVALUATION",
           run=run, request=ref["request"], approval=ref["approval"], evaluation=key(spec),
           registry=key(spec["registry"]), collection=spec["registry"]["set"], lanes=spec["lanes"],
           authorized=False, trainable=False, holdout=False, trainingDraws=0, updates=0)
    same(files.obj("run/pending/eval.json"), spec, "evaluation request")
    req = files.obj("run/pending/request.json", ref["request"])
    subset(req, "release", schema="native-eval-release/1", cap=2, groups=[["a", "b"]],
           evaluation=key(spec), training=False, updates=0)
    table = req["table"][slot]
    jobs, plan, freeze = [files.obj(base+k+".json", table[k]) for k in ("jobs", "plan", "freeze")]
    subset(freeze, "freeze", name=slot, keys=table["keys"], plan=table["plan"],
           jobs=table["jobs"], permit=table["permit"])
    subset(files.obj(base+"claim.json"), "claim", label=slot, request=ref["request"], freeze=table["freeze"])
    subset(plan, "worker", schema="eval-worker/1", model=POLICY["model"], evaluation=key(spec),
           authorized=False, updates=0, cap=2)
    signed = files.obj("run/wave-a-b/signed.json")
    summary = files.obj("run/summary.json")
    same(summary, rec["engine"], "original summary")
    subset(summary, "summary", status="PASS", jobs=4, hashes=[key(signed)],
           request=ref["request"], training=False, updates=0)
    number = "ab".index(slot)
    pid, member = summary["workers"][number], signed["members"][number]
    subset(member, "member", pid=pid, status="PASS", jobs=2)
    result = files.obj(base+"result.json", member["claims"])
    subset(result, "result", status="PASS", pid=pid, exit=0, deleted=True, authorized=False, updates=0)
    require(all(len(v) == 2 for v in (jobs, plan["jobs"], result["decisions"], table["keys"],
            rec["records"][slot], member["counts"], projections)), "two jobs")
    raw = rec["raw"][slot]
    same(raw, {k[len(cap):]: h for k, h in files.pins.items() if k.startswith(cap)}, "raw inventory")
    eb, rb = (lines(files.read(cap+k+".jsonl")) for k in ("events", "runtime"))
    subset(result["handoff"]["tail"], "raw tail", rows=len(rb), runtime=raw["runtime.jsonl"],
           events=raw["events.jsonl"])
    ev = list(map(decode, eb))
    stream = map(decode, rb)
    sides = {k: map(decode, lines(files.read(cap+k+".jsonl"))) if k+".jsonl" in raw else iter(())
             for k in ("starts", "route_inputs", "ranks", "closure")}
    starts = [n for n, row in enumerate(ev) if row["kind"] == "binding"]
    require(len(starts) == 2, "binding count")
    stop = 0
    for i, g in enumerate(projections):
        game, job, j = table["keys"][i], jobs[i], plan["jobs"][i]
        opening = spec["registry"]["openings"][i]
        seed, fixture = opening["seed"], opening["fixture"]
        home, dest = fixture["home"], fixture["target"]
        require(game.endswith(f"-{run}-{slot}-{i}-L"), "game name")
        subset(fixture, "W1", layout=W1, hunters=2)
        subset(job, "deployment", **opening, episode=game, opening=f"dda-duty-{seed}",
               geometry=f"{W1}:{home}:{dest}", rooms=[home, home, dest], tier=8, mode="N",
               lifeRule="n8-single-life/1", build=design["build"])
        require(job["sub"] == SUB and key(job["profile"]) == design["profile"], "layout/profile")
        pair, domain = f"{run}-{i}", "native-eval/1/"+game
        subset(j, "worker job", episode=game, pair=pair, ordinal=i, source="frozen-six/1",
               arm="L", model=POLICY["model"], opening=job["opening"], geometry=job["geometry"],
               stream=dict(domain=domain, start=0), authorized=False, trainable=False)
        packet = files.obj(base+f"packet{i}.json", j["packet"])
        subset(packet, "packet", schema="eval-weights/1", domain=domain, game=game, index=i,
               step=219, model=POLICY["model"])
        require(sha(packet["weights"].encode()) == POLICY["model"], "weight digest")
        same(files.obj(cap+game+".registration"),
             dict(game=game, opening=job["opening"], geometry=job["geometry"]), "registration")
        record = rec["records"][slot][i]
        dec = files.obj(base+f"decision{i}.json")
        same(dec, result["decisions"][i], "signed decision")
        same(dec["evaluation"], record, "signed record")
        stats = record["stats"]
        same(member["counts"][i], stats, "signed counts")
        start, p = stop, starts[i]
        subset(record, "worker record", episode=game, arm="L", policy=j["source"], pid=pid,
               scenario=j["scenario"], pair=pair, trainable=False, trainingDraws=0, updates=0,
               offset=dict(runtime=start, events=p))
        ids = record["opening"]["ids"]
        require(len(ids) == len(set(ids)) == 3, "actor identities")
        subset(g, "projection", game=game, repeat=ref["repeat"], seed=seed, actors=ids,
               arm="A", policy=POLICY, opening=opening, pid=pid)
        control, end = stream_binding(ev, p, pid, job, j, ids, table,
                                      files.pins[base+"source/route-v6.json"], stats["new"])
        rows, length, recovered = calls(stream, job, ids[:2], control, sides)
        stop += length
        segment = key(dict(events=sha(b"".join(eb[p:end])), runtime=sha(b"".join(rb[start:stop]))))
        same(g["raw"], segment, "raw episode digest")
        subset(g["receipt"], "panel receipt", game=game, pid=pid, policy=POLICY, sha=key(record),
               raw=segment, opening=key(opening), technicalPass=True, clean=True, training=False,
               set=rec["collection"])
        prefix = dict(pid=pid, index=i, events=sha(b"".join(eb[:end])), runtime=sha(b"".join(rb[:stop])))
        subset(files.obj(base+f"gate{i}.ready"), "gate", **prefix, episode=game)
        subset(files.obj(base+f"prefix{i}.json"), "prefix", **prefix, beforeAck=True, freeze=table["freeze"])
        new = sum(x["ranked"] for x in rows)
        subset(stats, "signed counts", choose=len(rows), new=new, draws=new, cache=len(rows)-new,
               resumed=recovered)
        for seat in SEATS:
            own = [x for x in rows if x["seat"] == seat]
            subset(record["seats"][seat], "seat counts", calls=len(own),
                   new=sum(x["ranked"] for x in own), cache=sum(not x["ranked"] for x in own))
        src = dict(ref, raw=segment, run=run, runtime=raw["runtime.jsonl"], firstLine=start+1,
                   lastLine=stop, events=raw["events.jsonl"], record=key(record), registration=raw[game+".registration"])
        yield game, seed, i, rows, src
    require(stop == len(rb) and all(next(s, None) is None for s in sides.values()), "unclaimed data")


def game_entry(game, seed, index, rows, first, src):
    seats = {s: sum(r["seat"] == s for r in rows) for s in SEATS}
    require(sum(seats.values()) == len(rows), "unknown seat")
    return dict(game=game, split=SPLIT, opening=seed, series=src["series"], repeat=src["repeat"],
                slot=src["childSlot"], index=index, rows=len(rows), seats=seats, firstLine=first,
                frameRange=[rows[0]["frame"], rows[-1]["frame"]] if rows else None, source=src)


def extract():
    blob = (LIB/ARCHIVE).read_bytes()
    require(sha(blob) == PIN, "wk17 archive SHA")
    data, entries, seen = bytearray(), [], set()
    n = 0
    with ZipFile(BytesIO(blob)) as z:
        for args in panel(Files(z)):
            try:
                for game, seed, index, rows, src in lane(*args):
                    require(game not in seen, "duplicate episode")
                    seen.add(game)
                    entries.append(game_entry(game, seed, index, rows, n+1, src))
                    for row in rows:
                        require(tuple(row) == PRE+POST, "nine fields")
                        data.extend((json.dumps(row, allow_nan=False, separators=(",", ":"))+"\n").encode())
                    n += len(rows)
            except (ValueError, TypeError, KeyError, IndexError) as exc:
                raise ValueError(f"{args[2]['run']}: {exc}") from exc
    require(len(entries) == 36, "36 games")
    manifest = dict(schema="intent-transfer/1", split=SPLIT,
                    source=dict(archive=ARCHIVE, sha256=PIN, completed=COMPLETE, panel=PANEL,
                                layout=W1, step=219, policy=POLICY),
                    events=dict(file="events.jsonl", rows=n, sha256=sha(data)), games=entries)
    return data, manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="new temporary directory outside the repository")
    out = p.parse_args().out.expanduser().resolve()
    require(not out.exists() and out.parent.is_dir(), "use a new directory with an existing parent")
    for root in (Path(__file__).resolve().parents[3], LIB.resolve()):
        require(out != root and root not in out.parents, "repository/archive output forbidden")
    data, manifest = extract()
    raw = (json.dumps(manifest, allow_nan=False, ensure_ascii=False, indent=2)+"\n").encode()
    out.mkdir(mode=0o700)
    for name, blob in (("events.jsonl", data), ("manifest.json", raw)):
        with (out/name).open("xb") as f:
            f.write(blob)
    print(json.dumps(dict(out=str(out), games=len(manifest["games"]), events=manifest["events"],
                          manifestSHA256=sha(raw))))


if __name__ == "__main__":
    main()
