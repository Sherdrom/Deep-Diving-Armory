"""Check fresh openings, previously visited rooms and the unchanged migration gates."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import contact_history, contact_pair, continuation, first_fork, readiness, schedule

FILES = {k:schedule.FILE.with_name(f"keep-{k}.jsonl") for k in ("train","validation","test")}
DIGEST = dict(train="7979b0afbc7689650b5a2227385eb788b7a06d88c36c2711f05c43a2bc0df4f2",
              validation="f9003029d4cf974f2dd5990f99ee9a88c4fea2a428407e05a952e454f22dfe19",
              test="74daa6539300f01f16a4f0023138bc0d66b49abc3570091cabe2c97739f8c360")


def migration(rows,reference):
    if len(rows)!=len(reference):
        raise ValueError("Incomplete transfer comparison")
    for r,old in zip(rows,reference):
        # All outcomes other than full and next must be identical on the same trials.
        def fixed(t):
            return [sum(t["joint"][k+offset] for offset in (0,4,8,12))
                    for k in range(64) if not k&12]
        if (fixed(r)!=fixed(old) or r["expected"][4:]!=old["expected"][4:] or
                (not r["duo"] or not r["local"] and not r["radio"]) and r!=old):
            raise ValueError("Silent or solo patrol changed with continuation enabled")
    return contact_history.transfer(rows)


def verified(rebuild=False):
    cal,_ = readiness.verified()
    _,winner,_,passed = continuation.verified()
    if winner!=6 or passed:
        raise ValueError("Prior continuation trial changed")
    base = list(map(json.loads,contact_pair.FILE.read_bytes().splitlines()))
    screens = {}
    for split,file in FILES.items():
        raw = file.read_bytes()
        if sha256(raw).hexdigest()!=DIGEST[split]:
            raise ValueError("Revised model archive changed")
        rows = list(map(json.loads,raw.splitlines()))
        if split=="test":
            transfer = migration(rows,list(map(json.loads,contact_history.SCREEN.read_bytes().splitlines())))
            continue
        continuation.verify_table(rows,split,[0,6,12],base,fresh=True)
        summary = continuation.summarize(rows)
        if summary[-1]["id"]!=12 or summary[-1]["margin"]<=0:
            raise ValueError("Ineligible continuation on new openings")
        screens[split] = summary
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            for split,file in FILES.items():
                params = dict(continuation.settings(cal),Choice="keep-"+split)
                if schedule.run(work,graph,params)!=file.read_bytes():
                    raise ValueError(f"Changed replay on {split}")
    return screens,transfer


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    screens,transfer = verified(parser.parse_args().rebuild)
    for split,summary in screens.items():
        print(split,json.dumps(summary))
    print(json.dumps(transfer))
    print(f"Verified in {monotonic()-start:.2f}s")
