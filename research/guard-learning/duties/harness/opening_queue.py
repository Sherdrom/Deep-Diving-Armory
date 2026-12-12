"""Local, process-safe dispatch for interchangeable headless workers on one host."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re


@contextmanager
def lock(path,*,wait=True):
    import fcntl
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield None
            return
        yield handle


def collect(path,worker,schedule,protocol,play,*,verify=None):
    """Hold a seed lease across arms, a short write lock across each JSON line.

    Output is the progress log. A partial opening stays with the worker that
    started it even after a crash. No other worker may fill in its controls.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]+",worker):
        raise ValueError("Expected a simple worker name")
    groups = {}
    for seed,arm in schedule:
        if type(seed)!=int or arm in groups.setdefault(seed,[]):
            raise ValueError("Invalid or duplicate opening arm")
        groups[seed].append(arm)
    path = Path(path).resolve()
    jobs = path.with_name(path.name+".queue")
    jobs.mkdir(exist_ok=True)
    signature = json.dumps([schedule,protocol],sort_keys=True,separators=(",",":"))
    with lock(jobs/"protocol") as manifest:
        manifest.seek(0)
        saved = manifest.read()
        if not saved:
            if path.exists() and path.stat().st_size:
                raise ValueError("New queue requires a new output")
            manifest.write(signature)
        elif saved!=signature:
            raise ValueError("Different schedule, build, maps or model")
        elif not path.exists():
            raise ValueError("Queue lost its output")
        path.touch(exist_ok=True)

    progress = {}
    offset = 0
    def refresh(log):
        nonlocal offset
        log.seek(0,os.SEEK_END)
        if log.tell()<offset:
            raise ValueError("Queue output was truncated")
        log.seek(offset)
        for line in log:
            if not line.endswith("\n"):
                raise ValueError("Incomplete queue row")
            row = json.loads(line)
            if verify:
                verify(row)
            seed = row["seed"]
            owner,index = progress.get(seed,(row["worker"],0))
            if (owner!=row["worker"] or seed not in groups or index>=len(groups[seed])
                    or groups[seed][index]!=row["arm"]):
                raise ValueError("Unpaired or out-of-order queue result")
            progress[seed] = owner,index+1
        offset = log.tell()

    with lock(jobs/("worker-"+worker),wait=False) as active:
        if active is None:
            raise RuntimeError("This worker is already running")
        with lock(path) as output:
            refresh(output)
        for seed,arms in groups.items():
            if seed in progress and (progress[seed][0]!=worker or progress[seed][1]==len(arms)):
                continue
            with lock(jobs/str(seed),wait=False) as lease:
                if lease is None:
                    continue
                with lock(path) as output:
                    refresh(output)
                owner,index = progress.get(seed,(worker,0))
                if owner!=worker:
                    continue
                for j in range(index,len(arms)):
                    row = play(seed,arms[j],len(arms)-j if j==index else 0)
                    if (row["seed"],row["arm"])!=(seed,arms[j]):
                        raise ValueError("Result does not match the leased opening")
                    if verify:
                        verify(row)
                    line = json.dumps(dict(row,worker=worker),separators=(",",":"),allow_nan=False)
                    with lock(path) as output:
                        output.write(line+"\n")
                        output.flush()
                        os.fsync(output.fileno())
        with lock(path) as output:
            refresh(output)
        return {s:owner for s,(owner,n) in progress.items() if n<len(groups[s])}
