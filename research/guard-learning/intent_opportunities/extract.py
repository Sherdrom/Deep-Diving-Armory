"""Read the two pinned enter banks and their own native journals, without running archive code."""
import argparse
from collections import Counter
from contextlib import nullcontext
import hashlib
from io import BytesIO
from itertools import groupby, islice
import json
from pathlib import Path
import sys
from zipfile import ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intent_data import extract as main
from intent_transfer import extract as w1
from intent_opportunities.timeline import MIN_AGE, scan
from validation_series.summary import SEATS, decode, file_hash, require, same, sha, subset

PACKAGE = "patrol-intent-20261215-8b16d16080d3.zip"
PIN = "fd2cc4035cc966aca6ecd128691c1817d3249514d0f46534f81bbf7727a9f36f"
BANKS = {
    "main": ("data", "1d9afb66a0dc6aa431e81604a5f0b7af33a73e216221bb34a778d88af4e56672"),
    "W1": ("transfer", "21a8780a8536060e7b27cf7b2d02240c7280b82fcbc0b2e30269d478ce3d3bbf"),
}


def bank_data(package, bank):
    directory, digest = BANKS[bank]
    raw = package.read(directory+"/manifest.json")
    require(sha(raw) == digest, bank+" manifest SHA")
    manifest = decode(raw)
    payload = package.read(directory+"/events.jsonl")
    events = list(map(decode, payload.splitlines()))
    same(manifest["events"], dict(file="events.jsonl", rows=len(events), sha256=sha(payload)), "bank")
    games = manifest["games"]
    if bank == "main":
        subset(manifest, bank, schema="intent-data/1")
        subset(manifest["source"], bank, firstBatch=299, lastBatch=348, publicationSHA256=main.HEAD)
        require(len(games) == 100, "main coverage")
    else:
        subset(manifest, bank, schema="intent-transfer/1", split="replay-only")
        subset(manifest["source"], bank, archive=w1.ARCHIVE, sha256=w1.PIN, policy=w1.POLICY)
        require(len(games) == 36, "W1 coverage")
    first = 1
    for i, g in enumerate(games):
        require(g["firstLine"] == first, "bank offset")
        first += g["rows"]
        if bank == "main":
            subset(g, bank, wave=1+i//4, slot="ab"[(i//2) % 2], index=i % 2,
                   split="train" if i < 80 else "validation")
        else:
            subset(g, bank, split="replay-only", index=i % 2, slot=g["source"]["childSlot"])
    require(first == len(events)+1, "unclaimed events")
    return games, events


def archives(bank, games):
    """The original ZIP and receipt must match the reviewed bank. Open only its named slots."""
    if bank == "W1":
        body = (main.LIB/w1.ARCHIVE).read_bytes()
        require(sha(body) == w1.PIN, "W1 outer SHA")
        outer = ZipFile(BytesIO(body))
    else:
        outer = nullcontext()
    with outer as wk:
        for name, group in groupby(games, key=lambda g: g["source"]["archive"]):
            group = list(group)
            require(Path(name).name == name and name.endswith(".zip"), "archive name")
            f = (main.LIB/name).open("rb") if wk is None else BytesIO(wk.read("runs/"+name))
            with f:
                digest = file_hash(f)
                f.seek(0)
                with ZipFile(f) as z:
                    require(len(z.namelist()) == len(set(z.namelist())), "duplicate member")
                    raw = z.read("evidence/receipt.json")
                    receipt = decode(raw)
                    subset(receipt, "status", status="PASS_RESIDENT_TRAINING" if wk is None
                           else "PASS_NATIVE_EVALUATION")
                    for g in group:
                        subset(g["source"], "signed source", sha256=digest, receipt=sha(raw))
                    yield z, group


def journal(blob):
    for n, line in enumerate(BytesIO(blob), 1):
        require(line.endswith(b"\n"), f"incomplete row {n}")
        yield n, decode(line)


def slot_games(z, group, bank, events):
    slot = group[0]["slot"]
    base = "evidence/run/output/"+slot+"/"
    cap = base+"capture/"
    runtime = z.read(cap+"runtime.jsonl")
    runtime_sha = sha(runtime)
    actions = z.read(cap+"actions.jsonl")
    actions_sha = sha(actions)
    table = iter(journal(actions))
    require(len(group) == 2, "two games in slot")
    rt = BytesIO(runtime)
    prefix, offset = hashlib.sha256(), 0
    for i, g in enumerate(group):
        src = g["source"]
        subset(g, "slot order", index=i, slot=slot)
        subset(src, "runtime coordinate", runtime=runtime_sha, firstLine=offset+1)
        game = g["game"]
        reg = decode(z.read(cap+game+".registration"))
        if bank == "main":
            subset(reg, game, game=game, opening=main.OPENING, geometry=main.GEOMETRY)
        else:
            subset(reg, game, game=game, opening="dda-duty-"+str(g["opening"]))
            require(reg["geometry"].startswith(w1.W1+":"), "W1 geometry")
        start = g["firstLine"]-1
        original = events[start:start+g["rows"]]
        stop = src["lastLine"]

        def segment():
            for line, raw in enumerate(islice(rt, stop-offset), offset+1):
                require(raw.endswith(b"\n"), "runtime line")
                prefix.update(raw)
                yield line, decode(raw)

        rows = scan(g, bank, original, segment(), table, reg["opening"], reg["geometry"])
        gate = decode(z.read(base+f"gate{i}.ready"))
        subset(gate, "gate", episode=game, index=i, runtime=prefix.hexdigest())
        offset = stop
        yield g, rows, actions_sha
    require(not rt.read(1) and next(table, None) is None, "unclaimed runtime or actions")


def counts(games, rows):
    result = {}
    for split in ("train", "validation", "replay-only"):
        gs = [g for g in games if g["split"] == split]
        part = [r for r in rows if r["split"] == split]
        usable = [r for r in part if r["label"] is not None]
        info = dict(games=len(gs), enters=sum(g["eventRows"] for g in gs), rows=len(part),
                    withOpportunity=sum(g["rows"] > 0 for g in gs), usable=len(usable),
                    withLabel=len({r["game"] for r in usable}), unlabeled=len(part)-len(usable))
        if split == "train":
            info.update(positive=sum(r["label"] == 1 for r in usable),
                        negative=sum(r["label"] == 0 for r in usable),
                        excluded=dict(Counter(f"{r['outcome']}/{r['reason']}" if r["actionLine"] else
                                              "missing_action" for r in part if r["label"] is None)))
        result[split] = info
    return result


def extract():
    entries, rows, sources, seen = [], [], {}, set()
    path = main.LIB/PACKAGE
    with path.open("rb") as file:
        require(file_hash(file) == PIN, "patrol-intent SHA")
        file.seek(0)
        with ZipFile(file) as package:
            for bank, (directory, pin) in BANKS.items():
                games, events = bank_data(package, bank)
                sources[bank] = dict(directory=directory, manifest=pin, games=len(games),
                                     events=sha(package.read(directory+"/events.jsonl")))
                for z, group in archives(bank, games):
                    for _, pair in groupby(group, key=lambda g: g["slot"]):
                        for g, part, actions_sha in slot_games(z, list(pair), bank, events):
                            game = g["game"]
                            require(game not in seen, "duplicate episode")
                            seen.add(game)
                            entries.append(dict(game=game, split=g["split"], bank=bank,
                                slot=g["slot"], index=g["index"], eventFirstLine=g["firstLine"],
                                eventRows=g["rows"], firstLine=len(rows)+1, rows=len(part),
                                seats={s: sum(r["seat"] == s for r in part) for s in SEATS},
                                source=dict(g["source"], actions=actions_sha)))
                            rows.extend(part)
    require(len(seen) == 136 and len({(r["game"], r["seat"], r["seq"]) for r in rows}) == len(rows),
            "coverage or duplicate opportunity")
    payload = b"".join((json.dumps(r, separators=(",", ":"), allow_nan=False)+"\n").encode()
                       for r in rows)
    manifest = dict(schema="intent-opportunities/1", minAgeFrames=MIN_AGE,
                    source=dict(archive=PACKAGE, sha256=PIN, banks=sources),
                    opportunities=dict(file="opportunities.jsonl", rows=len(rows), sha256=sha(payload)),
                    counts=counts(entries, rows), games=entries)
    return payload, manifest


def main_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new directory outside repository")
    out = parser.parse_args().out.expanduser().resolve()
    require(not out.exists() and out.parent.is_dir(), "use a new directory with an existing parent")
    for root in (Path(__file__).resolve().parents[3], main.LIB.resolve()):
        require(out != root and root not in out.parents, "protected location")
    rows, manifest = extract()
    data = (json.dumps(manifest, indent=2, allow_nan=False)+"\n").encode()
    out.mkdir(mode=0o700)
    for name, blob in (("opportunities.jsonl", rows), ("manifest.json", data)):
        with (out/name).open("xb") as f:
            f.write(blob)
    print(json.dumps(dict(out=str(out), opportunities=manifest["opportunities"],
                          manifestSHA256=sha(data), counts=manifest["counts"]), indent=2))


if __name__ == "__main__":
    main_cli()
