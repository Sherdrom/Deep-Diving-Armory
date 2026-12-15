"""Emit an external timer mark. No subprocess, authorization or engine access."""
import json
from pathlib import Path
import sys
import time

PHASES = ('draft','prepare','inspect','execute','pack','unpack')


def mark(phase, edge):
    if phase not in PHASES or edge not in ('begin','end'):
        raise ValueError('bad timer mark')
    # time.monotonic() on the older system interpreter has a per-process epoch.
    wall = time.time_ns()
    mono = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
    return dict(phase=phase,edge=edge,wall=wall,mono=mono,python=sys.version.split()[0])


def totals(path):
    records = [json.loads(line) for line in path.read_bytes().splitlines()]
    order = [(p,e) for p in PHASES for e in ('begin','end')]
    if [(r['phase'],r['edge']) for r in records] != order:
        raise ValueError('incomplete or repeated phase')
    for left,right in zip(records,records[1:]):
        if any(right[n] < left[n] for n in ('mono','wall')):
            raise ValueError('clock reversal')
    def measure(clock):
        by = {a['phase']:b[clock]-a[clock] for a,b in zip(records[::2],records[1::2])}
        elapsed = records[-1][clock]-records[0][clock]
        return dict(phaseSeconds={p:v/1e9 for p,v in by.items()},workSeconds=sum(by.values())/1e9,
                    elapsedSeconds=elapsed/1e9,gapSeconds=(elapsed-sum(by.values()))/1e9)
    return dict(wall=measure('wall'),monotonic=measure('mono'))


if __name__ == '__main__':
    _,name,value = sys.argv
    result = totals(Path(value)) if name == 'report' else mark(name,value)
    print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False))
