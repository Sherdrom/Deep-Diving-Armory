"""Recheck one pinned, archived pair and compute its unsigned successor."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "probe129"))
import resume
from bridge import archive, canon, encode, key, need, sha

CORE = "66b88af01396802fab3481371ce7ee1929bb15f53136f66b67986a9b372a437e"
READER = ROOT / "validation134" / "review.py"


def request(n, pairs):
    prefix = f"p{n}-27255"
    return dict(scope="native", batch=prefix + "-pair-01",
                episodes=[prefix + "-P1-L", prefix + "-P2-L"], pairs=pairs)


def window(n, review, state, model, start, step):
    req = review["request"]
    return dict(schema="training-window/1", algorithm="132-V", code=CORE,
                round=n, batch=req["batch"], games=req["episodes"], seed=110,
                state=state, model=model, start=start, step=step, limit=1,
                review=key(review), approval=key(resume.approval(review)),
                plan=review["plan"], permit=review["permit"],
                update="both-accepted-clean-sealed-and-recomputed-only")


def lock_names(w):
    return {"dda-striped-parent-" + key(w["state"]), "dda-striped-batch-" + key(w["batch"]),
            *("dda-striped-slot-" + key(g) for g in w["games"]),
            "dda-pair-spent-" + w["permit"], "dda-pair-update-" + w["state"]}


def check_ledger(s, consumed, reentry):
    need(all(type(reentry[k]) is int and reentry[k] == 0
             for k in ("consumed", "forwards", "updates")), "reentry")
    counts = s["counts"]
    need(len(counts) == 2 and all(type(c) is int and 0 <= c <= 1_000_000 for c in counts)
         and 0 < sum(counts) == s["draws"], "draw count")
    start = s["start"]
    drawn = sorted(start + 2*k + i for i, count in enumerate(counts) for k in range(count))
    end = start + 2*max(counts)
    retired = [start + 2*k + counts.index(min(counts)) for k in range(min(counts), max(counts))]
    need(s["next"] == end and consumed["counters"] == drawn and
         retired == s["retired"] == consumed["retired"] and
         consumed["remainingAuthorization"] == 0, "consumption")


def check_successor(store, w, review, replay, locks=Path("/private/tmp")):
    # Read-only snapshot. The existing launcher must still acquire its own exclusive locks.
    directory = store / "probe129-reviews"
    name = w["review"] + ".json"
    for root in (directory, store / "probe129-approvals"):
        need(root.is_dir() and not root.is_symlink(), "registry missing")
    if replay:
        need(not (directory / name).is_symlink() and
             (directory / name).read_bytes() == encode(review), "replay mismatch")
        resume.gate(review, store / "probe129-approvals")
        return
    need(not os.path.lexists(store / "probe129-approvals" / name), "already approved")
    for path in directory.glob("*.json"):
        need(path.is_file() and not path.is_symlink(), "review file")
        registered = resume.get(path)
        need(path.stem == key(registered), "registry digest")
        prior = registered["request"]
        need(prior["batch"] != w["batch"] and set(w["games"]).isdisjoint(prior["episodes"])
             and registered["hops"][-1]["update"]["state"] != w["state"], "already reviewed")
    need(not any(os.path.lexists(locks / k) for k in lock_names(w)), "occupied")


def propose(finished, pin, replay=False):
    store = resume.ARCH
    need(finished.parent == store and finished.is_file() and not finished.is_symlink(), "archive")
    raw = finished.read_bytes()
    need(sha(raw) == pin, "finished pin")
    f = canon(raw)
    need(f["status"] == "PASS" and f["update"] and
         f["externalReadback"]["updatesInReview"] == 0, "incomplete batch")
    need(key(resume.code()) == CORE, "changed collection code")
    match = re.fullmatch(r"p([1-9][0-9]*)-27255-pair-01", f["batch"])
    need(match is not None, "batch name")
    n = int(match[1])
    with archive(store, dict(file=f["collection"], sha256=f["capture"])) as z:
        old = canon(z.read("evidence/source/review.json"))
        plan = canon(z.read("evidence/native/plan.json"))
        w = window(n, old, plan["state"], plan["model"], plan["cursor"], plan["step"])
        need(z.read("evidence/audit/window.json") == encode(w) and
             sha(z.read("evidence/native/approval.json")) == w["approval"] and
             key(plan) == w["plan"] and old["code"] == resume.code(), "previous window")
        prior_pairs = old["request"]["pairs"]
        need(old["request"] == request(n, prior_pairs), "previous jobs")
        registered = store / "probe129-reviews" / (w["review"] + ".json")
        need(not registered.parent.is_symlink() and not registered.is_symlink()
             and registered.read_bytes() == encode(old), "previous registration")
        resume.gate(old, store / "probe129-approvals")
        capture = canon(z.read("evidence/receipt.json"))
        locks = canon(z.read("evidence/audit/locks.json"))
        need(key(capture) == f["captureReceipt"] and capture["accepted"] == 2 and
             capture["status"] == "PASS" and capture["trainingEligible"] is True
             and capture["updates"] == 0 and capture["reuseApproved"] is False, "capture")
    pairs = prior_pairs + [dict(capture=dict(file=f["collection"], path="evidence/native",
                                            sha256=f["capture"]), update=f["update"])]
    with archive(store, dict(file=f["proof"], sha256=f["proofSHA"])) as z:
        def read(k):
            return canon(z.read("evidence/" + k + ".json"))
        r, hop, consumed = read("receipt"), read("hop"), read("consumed")
        s = hop["source"]
        need(read("window") == w and read("pairs") == pairs and
             key(r) == f["receipt"] == consumed["receipt"] and
             r["status"] == "PASS" and r["updates"] == 1 and r["denominator"] == 2 and
             r["activeAuthorization"] is False and r["games"] == w["games"] and
             r["step"] == w["step"] + 1 and r["reload"] == read("reload"), "update")
        need(key(read("claim")) == consumed["claim"] and
             set(locks) == lock_names(w) - {"dda-pair-update-" + w["state"]}, "claims")
        check_ledger(s, consumed, read("reentry"))
    # Use the unchanged read-only verifier for both receipts, reload and update arithmetic.
    check = subprocess.run([sys.executable, "-I", "-B", "-S", READER, finished, pin],
                           check=True, stdout=subprocess.PIPE, timeout=600)
    result = json.loads(check.stdout)
    need(result["verified"] == f["batch"] and result["receipt"] == f["receipt"]
         and result["updatesInReview"] == 0, "external verification")
    new, tree, plan = resume.draft(store, request(n + 1, pairs), old["code"])
    need(new["hops"] == old["hops"] + [hop] and
         (plan["previous"], plan["parent"]) == (w["state"], w["model"]) and
         (plan["state"], plan["model"], plan["step"], plan["cursor"]) ==
         (f["checkpoint"], f["model"], r["step"], f["next"]), "lineage")
    permit = resume.permit(plan, tree)
    need(permit["prior"] == f["captureReceipt"] and permit["source"] == f["receipt"] and
         permit["gamesPerProcess"] == 1 and permit["engineStarts"] == 2 and
         permit["retries"] == permit["updates"] == 0 and permit["training"] is False, "limits")
    successor = window(n + 1, new, plan["state"], plan["model"], plan["cursor"], plan["step"])
    check_successor(store, successor, new, replay)
    summary = dict(status="REPLAY_ONLY" if replay else "UNAPPROVED", finished=pin,
                   parentReceipt=f["receipt"], windowSHA=key(successor), window=successor)
    if not replay:
        summary["proposal"] = new
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("finished", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--replay", action="store_true", help="only compare a registered successor")
    args = parser.parse_args()
    sys.stdout.buffer.write(encode(propose(args.finished, args.sha256, args.replay)))
