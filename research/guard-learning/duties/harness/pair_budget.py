"""Bound the best possible final result without shortening an individual mission."""
from argparse import ArgumentParser
from fractions import Fraction
from hashlib import sha256
import json
from math import comb
from pathlib import Path
from zipfile import ZipFile


ARCHIVE = Path(__file__).resolve().parents[1] / "archives/crew-opposition-native.zip"
COHORTS = {
    "test": (17024, 32, "3741b07d080b48aac668ddef9668f7d668a1d43fa7436af96ef5f94dc5abb68e"),
    "hunt": (17152, 16, "96f66d381d192023f34b093136d0268125d2fd38a41061613c800f65f9b5bd27"),
}


def paired_p(up, down):
    n = up + down
    tail = sum(comb(n, i) for i in range(min(up, down)+1))
    return min(Fraction(1), Fraction(2*tail, 2**n))


def ceiling(total, completed, gained, lost, *, alpha=Fraction(1,20)):
    """Necessary conditions only. Never promote on an interim result."""
    if (any(type(n) is not int or n < 0 for n in (total, completed, gained, lost))
            or not total or not gained+lost <= completed <= total):
        raise ValueError("Expected disjoint gains and losses among complete pairs")
    if not isinstance(alpha,Fraction) or not 0<alpha<1:
        raise ValueError("Use an exact significance level between zero and one")
    best = gained + total - completed
    # At a positive gain the exact two-sided p decreases with extra gains and
    # increases with extra losses. At nonpositive gain the effect alone rules it out.
    p = paired_p(best, lost) if best > lost else None
    possible = 10*(best-lost) >= total and p is not None and p < alpha
    return dict(completed=completed, gained=gained, lost=lost, left=total-completed,
                maxNet=best-lost, pAtMax=None if p is None else float(p),
                status=("continue" if completed < total else "review") if possible else "ruled-out")


def paired(rows, name):
    """Use the recorded mission endpoint. The hunt's top-level win is only at 30 s."""
    start, total, _ = COHORTS[name]
    groups = {}
    for r in rows:
        group = groups.setdefault(r["seed"], {})
        if r["arm"] in group:
            raise ValueError("Duplicate arm")
        group[r["arm"]] = r
    if set(groups) != set(range(start, start+total)):
        raise ValueError("Unexpected opening set")
    for seed, group in sorted(groups.items()):
        if set(group) != {"patrol", "wing", "station"}:
            raise ValueError("Incomplete arm set")
        base = group["patrol"]
        wins = {}
        for arm, r in group.items():
            if (r["fixture"] != base["fixture"] or r["build"] != base["build"]
                    or loadout(r) != loadout(base)):
                raise ValueError("Unmatched opening")
            if name == "hunt":
                win = r["at90"]["win"]
                if type(win) is not bool:
                    raise ValueError("Invalid 90-second result")
            else:
                if r["end"] not in ("wipe", "withdraw", "draw"):
                    raise ValueError("Unknown result in archived station set")
                win = r["end"] in ("wipe", "withdraw")
            wins[arm] = win
        yield seed, wins["wing"], wins["patrol"]


def loadout(row):
    return [[actor[k] for k in ("kit", "mags", "rounds", "inGun")] for actor in row["prepared"]]


def observations(name):
    _, total, digest = COHORTS[name]
    with ZipFile(ARCHIVE) as archive:
        raw = archive.read(name+".jsonl")
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Unexpected input")
    yield from paired(map(json.loads, raw.splitlines()), name)


def audit(name, block):
    if block < 1:
        raise ValueError("Expected positive batch size")
    total = COHORTS[name][1]
    won = baseline = gained = lost = 0
    first = None
    for n, (seed, a, b) in enumerate(observations(name), 1):
        won += a
        baseline += b
        gained += a > b
        lost += a < b
        if n % block == 0 or n == total:
            bound = ceiling(total, n, gained, lost)
            if first is None and bound["status"] == "ruled-out":
                first = dict(bound, lastSeed=seed)
    return dict(cohort=name, block=block, total=total, first=first, actualWins=won,
                actualBaseline=baseline, actualP=float(paired_p(gained, lost)),
                unstartedRounds=3*first["left"] if first else 0)


def main():
    parser = ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--block", type=int, default=4, help="Replay old cohorts in seed order")
    options.add_argument("--counts", nargs=4, type=int, metavar=("TOTAL", "DONE", "GAINED", "LOST"),
                         help="Planned pairs, completed pairs, candidate-only wins, baseline-only wins")
    args = parser.parse_args()
    if args.counts:
        print(json.dumps(ceiling(*args.counts)))
    else:
        for name in COHORTS:
            print(json.dumps(audit(name, args.block)))


if __name__ == "__main__":
    main()
