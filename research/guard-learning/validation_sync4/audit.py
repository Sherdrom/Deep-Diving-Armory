"""Independent, read-only audit of a completed four-slot synchronous study."""
import argparse
import json
import math
from pathlib import Path
import re
import sys
import zipfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from validation_endurance import audit as old
from validation_endurance.four import PUBLICATION
from validation_endurance.streams import check, fields, decode, sha
from validation_sync4 import ledger, lanes, timing
from validation_sync4.ledger import CAP, LIMITS, SLOTS, WAVE, SCOPE, SCHEMA, STATUS


def material(src, req, study):
    # Read archive bytes as data only. No import, extraction or host-path access.
    for name, digest in req["files"].items():
        check(not name.startswith("/") and not {"", ".", ".."}.intersection(name.split("/")),
              "pending filename")
        with src.z.open(old.ROOT+"pending/"+name) as f:
            check(old.digest(f) == digest, "pending content "+name)
    check({"build.json", "engine.json", "host.json", "source/host115.c"} <= req["files"].keys(),
          "missing host inputs")
    engine = src.obj("pending/engine")
    proof = src.obj("pending/host")
    host = study["limits"]["host"]
    fields(proof, "host", host=host, source=req["files"]["source/host115.c"],
           old="6e837e799404788f3d470df9e3739c45ca7482614bec008cdc16a321d6c20888",
           original=dict(files=4391, digest="9f65fbc39f701c4676feee218c8523e47f67fc76428f144def72631f326c6ef4"))
    check(src.obj("pending/build")["host"] == engine["Probe"] == host and
          proof["deployed"]["files"] == 4391, "study host")
    for s in SLOTS:
        fields(src.obj(f"output/{s}/freeze"), "worker inventory", inventory=proof["deployed"],
               engine=req["files"]["engine.json"], host=host, engineStarts=1,
               exe=req["root"]+"/unit-"+s+"/game/Probe")


def envelope(src):
    receipt = decode(src.z.read("evidence/receipt.json"))
    fields(receipt, "receipt", status=STATUS, distinctGames=20, privateUpdates=5, slotsSwitched=16,
           parent=old.PARENT, approvedForTraining=False, officialUpdates=0)
    req, pin = src.read("pending/request.json")
    study, tag = src.read("pending/study.json")
    fields(req, "request", schema=SCHEMA, mode="series", model="hot/1",
           groups=[list(SLOTS)], cap=CAP, parent=old.PARENT,
           privateUpdates=CAP, officialUpdates=0, training=False, updates=0, delay=4, study=tag)
    check("authorization" not in req and req["files"]["study.json"] == tag, "non-study request")
    run = study["run"]
    check(re.fullmatch(r"sf[a-f0-9]{12}", run), "run name")
    domain = SCHEMA+"/"+run
    fields(study, "study", schema="sync-four-study/1", run=run, domain=domain, groups=[list(SLOTS)],
           batch=348, delay=4, approved=False, lifeRule="n8-single-life/1",
           cursor=2**52 + 2**51 + (int(run[2:], 16) % 2**28)*2**23,
           archive="d5a568e8801b40444f5630951fc572f0a39a1a6df57314e39eafe6425cf37474",
           receipt="49c193f5f4bcfeb1306de7c8351916275ca5a50ac3deeed8201ff04fdce76f03",
           publication=PUBLICATION, parent=old.PARENT, model=old.MODEL, step=219, seed=110,
           scope=SCOPE, engineStarts=4, retries=0, games=20, cap=CAP, privateUpdates=CAP,
           opening=27255, training=False, holdout=False, officialUpdates=0)
    fields(study["limits"], "limits", watch=565, **LIMITS)
    root = Path(req["root"])
    check(root.parent.parent == Path("/private/tmp") and root.name == run and
          re.fullmatch(r"dda-resident\.[a-zA-Z0-9]{8}", root.parent.name),
          "study root")
    material(src, req, study)
    for s in SLOTS:
        fields(req["table"][s], "job keys", keys=[
            f"res-{root.parent.name[-8:]}-{run}-{s}-{i}-L" for i in range(CAP)])
    check(set(req["table"]) == set(SLOTS) and
          len(set(g for s in SLOTS for g in req["table"][s]["keys"])) == 20, "four slots/20 keys")
    fields(receipt, "receipt", study=tag, request=pin)
    claim, claim_id = src.read("claim.json")
    fields(claim, "claim", schema="sync-four-claim/1", request=pin, run=run,
           approval=receipt["approval"], keys=req["table"], study=tag)
    # Compare the archived reference only. No registry, signature or approval side effects.
    check(type(claim["expires"]) is int and ledger.key(dict(
        schema="sync-four-approval/1", request=pin, study=tag, run=run, parent=old.PARENT,
        fork=req["fork"], engineStarts=4, cap=5, games=20, delay=4, retries=0, privateUpdates=5,
        process=600, total=900, officialUpdates=0, training=False, expires=claim["expires"]
    )) == claim["approval"], "claim digest")
    window, win_id = src.read("window.json")
    complete = src.obj("complete")
    fields(complete, "complete", claim=claim_id, window=win_id)
    check(complete["at"] < claim["expires"], "late completion")
    summary, summary_id = src.read("summary.json")
    fields(window, "window", request=pin, summary=summary_id)
    fields(summary, "summary", status="PASS", authorized=False, training=False, updates=0,
           jobs=20, request=pin)
    fields(receipt, "engine", engine=summary)
    signed = src.obj(WAVE+"/signed")
    spent = src.obj("spent")
    fields(spent, "spent", keys=req["table"], request=pin, training=False)
    check(window["begin"] <= spent["at"] <= signed["begin"], "consumption clock")
    for s in SLOTS:
        owner = src.obj("output/"+s+"/claim")
        lanes.labeled(owner, "worker claim", s, freeze=req["table"][s]["freeze"], request=pin)
        check(spent["at"] <= owner["at"] <= signed["begin"], "worker reservation")
    check(complete["begin"] <= complete["consumed"] <= window["begin"] <= signed["begin"] <
          signed["end"] <= window["end"] <= complete["end"] < complete["begin"]+LIMITS["total"]
          and signed["end"]-signed["begin"] < LIMITS["process"],
          "timing envelope")
    check(len(signed["members"]) == 4, "four members")
    return receipt, req, pin, domain, window, complete, signed


def throughput(seconds, frames, multi):
    if seconds is None:
        return None
    check(math.isfinite(seconds) and seconds > 0, "duration")
    return dict(seconds=seconds, gamesPerHour=72000/seconds, privateUpdatesPerHour=18000/seconds,
                framesPerSecond=frames/seconds, multiPerHour=3600*multi/seconds)


def report(src, work=None, elapsed=None):
    r, req, pin, domain, window, complete, signed = envelope(src)
    run_s = complete["end"]-complete["begin"]
    check(work is None or work >= run_s, "work below run")
    check(elapsed is None or elapsed >= (work or run_s), "elapsed below work")
    refs, resource = timing.resources(src, signed, [req["table"][s]["keys"][0] for s in SLOTS])
    workers = [lanes.lane(src, s, req, m, refs, domain) for s, m in zip(SLOTS, signed["members"])]
    check([w["pid"] for w in workers] == r["engine"]["workers"], "engine PIDs")
    gaps = timing.owners(src, signed, workers, refs, resource)
    batches, totals = ledger.history(src, req, pin, r, workers, domain)
    stages, switches = timing.timing(r, workers, batches, window, signed, complete, resource)
    games = [g for w in workers for g in w["games"]]
    counts = {k: sum(g["stats"][k] for g in games) for k in
              ("new", "cache", "resumed", "freshIssued", "freshFeedback", "callbackRows", "closed")}
    fields(r["counts"], "activity", **{k: v for k, v in counts.items() if k not in ("new", "resumed")})
    check(counts["new"]+counts["cache"] == sum(g["stats"]["choose"] for g in games), "call totals")
    check(counts["new"] == totals["draws"], "activity consumption")
    totals.update(games=len(games), frames=sum(g["frames"] for g in games), early=sum(
        g["frames"] < 5400 for g in games), privateUpdates=len(batches), officialUpdates=0,
        mapSetupWitnesses=sum(g["mapSetup"] is not None for g in games),
        switches=len(switches), deltaReceipts=len(games), cleanRounds=len(games),
        stoppedCallbacks=sum(g["stopped"] for g in games), reapedProcesses=len(workers))
    check(totals["mapSetupWitnesses"] in (0, 20), "partial mapSetup coverage")
    check(req["buildSeconds"] > 0 and r["buildSeconds"] == req["buildSeconds"], "build time")
    full = run_s + req["buildSeconds"]
    old.near(full, r["measurements"]["includingPreparationSeconds"], "build + run")
    clocks = dict(window=window["end"]-window["begin"], run=run_s,
                  buildAndRun=full, work=work, elapsed=elapsed)
    rates = {k: throughput(v, totals["frames"], totals["multi"]) for k, v in clocks.items()}
    old.near(rates["window"]["gamesPerHour"], r["jobsPerHour"], "window rate")
    old.near(rates["run"]["gamesPerHour"], r["measurements"]["runJobsPerHour"], "run rate")
    old.near(rates["buildAndRun"]["gamesPerHour"],
             r["measurements"]["includingPreparationJobsPerHour"], "run + preparation rate")
    # No identifiers from raw host paths, weights, observations or training payloads in output.
    for w in workers:
        del w["cold"], w["nonce"], w["owner"], w["exe"]
        w["created"] = w["created"]["at"]
        w["exit"] = 0
        w["deleted"] = True
        for g in w["games"]:
            del g["episode"], g["release"]["join"], g["release"]["own"]
            g["cuts"] = {k: g["cuts"][k] for k in ("events", "runtime")}
    return dict(status="SYNC4_AUDIT_MATCH", sourceStatus=STATUS, request=pin,
                receiptSHA256=sha(src.z.read("evidence/receipt.json")), domain=domain,
                publicParent=dict(state=old.PARENT, model=old.MODEL, step=219, cursor=12441),
                privateHead=batches[-1]["child"], totals=totals, activity=counts,
                rates=rates, launchGaps_s=gaps, resources=resource,
                window=window, build_s=req["buildSeconds"], stages=stages, switches=switches, batches=batches,
                externalGap_s=(elapsed-work if work is not None and elapsed is not None else None),
                gates=old.work(games), workers=dict(zip(SLOTS, workers)))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--sha256", required=True)
    p.add_argument("--work-seconds", type=float)
    p.add_argument("--elapsed-seconds", type=float)
    p.add_argument("--compact", action="store_true", help="omit per-game rows after checking")
    args = p.parse_args(argv)
    try:
        with args.archive.open("rb") as f:
            check(old.digest(f) == args.sha256, "external archive SHA256")
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                result = report(old.Evidence(z), args.work_seconds, args.elapsed_seconds)
        result["sha256"] = args.sha256
        if args.compact:
            for w in result["workers"].values():
                del w["games"]
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, KeyError, ValueError, TypeError, IndexError, ArithmeticError,
            AttributeError, zipfile.BadZipFile, EOFError, RuntimeError) as exc:
        print(json.dumps(dict(status="BLOCKED", firstDifference=str(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
