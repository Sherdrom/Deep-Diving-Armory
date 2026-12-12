"""Calibrate two announced stops using only routes available at accepted deliveries."""
from collections import defaultdict
import json
from statistics import mean
from time import monotonic

from patrol import duet, onset, transit

FILE = onset.FILE.with_name("patrol-promises.json")


def observe(track):
    frames = duet.frames_of(track)
    for i, tick, room, goal, path in duet.receipts(track,frames):
        if tick+onset.TIMES[-1] > len(frames[i]):
            continue
        route = path.changes(room,goal)
        actual = duet.changed_rooms(frames[i],tick) if route else []
        for n in range(1,min(len(route),2)+1):
            matches = tuple(r for r,_ in actual[:n]) == route[:n]
            yield n-1, tuple(int(matches and actual[n-1][1] <= tick+t) for t in onset.TIMES)


def observations(rows):
    result = [defaultdict(list),defaultdict(list)]
    for row in rows:
        for track in row["tracks"]:
            for leg, outcomes in observe(track):
                result[leg][row["seed"]].append(outcomes)
    return result


def empirical(samples):
    means = [onset.average(y for values in groups.values() for y in values) for groups in samples]
    return [means[0], tuple(map(min,*means))]


def reference():
    moves = json.loads((onset.MODELS/"patrol-moves.json").read_bytes())
    weights = json.loads((onset.MODELS/"patrol-order.json").read_bytes())
    if weights != {"Strength":1.6,"Continue":.75,"Grace":0}:
        raise ValueError("Changed overlap controls")
    # ArrivalForecast counts every diversion as a move even at a dead end.
    def probabilities(profile):
        clock = tuple((120*t,kind,p) for t,kind,p in onset.weights(moves[profile]))
        return onset.events(clock,(2,2),0,None,0)
    p = onset.average(probabilities(k) for k in ("regular","slow"))
    return [p[::2], tuple(x*weights["Continue"] for x in p[1::2])]


def score(samples, estimates):
    def by_seed(legs):
        errors = defaultdict(list)
        for i in legs:
            for seed, observations in samples[i].items():
                errors[seed].extend(onset.loss(estimates[i],y) for y in observations)
        return mean(mean(block) for block in errors.values())
    return dict(loss=by_seed(range(2)), byLeg=[by_seed([i]) for i in range(2)])


def evaluate(records=None):
    if records is None:
        records = transit.cohorts(choices=True)
    training, original, base = map(observations,records)
    control, calibrated = reference(), empirical(training)
    report = dict(control=control, calibrated=calibrated)
    for key,samples in (("training",training),("original",original),("base",base)):
        report[key] = dict(seeds=[len(s) for s in samples],
                           counts=[sum(map(len,s.values())) for s in samples],
                           actual=[onset.average(y for block in s.values() for y in block) for s in samples],
                           old=score(samples,control), new=score(samples,calibrated))
    report["pass"] = all(report[k]["seeds"][1] >= 8 and report[k]["new"]["loss"] < report[k]["old"]["loss"]
                         for k in ("original","base"))
    return report


def verified(records=None):
    report = evaluate(records)
    if transit.serialize(report) != FILE.read_text():
        raise ValueError("Changed report forecasts or cohorts")
    return report


if __name__ == "__main__":
    begin = monotonic()
    print(transit.serialize(verified()))
    print(f"Verified in {monotonic()-begin:.2f}s")
