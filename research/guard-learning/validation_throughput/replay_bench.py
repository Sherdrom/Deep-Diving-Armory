"""Timing only. Reads a pinned, already verified archive. Cannot publish or sign a result."""
import ctypes  # Loaded before the original read-only hook forbids dynamic loads.
import hashlib
import importlib.util
from itertools import permutations
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile

FILENAME = "resident-four-20261215-lw133b9a545cfa.zip"
ARCHIVE = "8704c497fd9d7c8f1a42e04b0b20b46c0f8295e82b4f9e75bd7a4fdff692ef01"
REQUEST = "a103c7f62f9ff316d3a77ebef8fb80fd70b4598ebc3f87f5d27d81565e54110e"
RECEIPT = "2cea7db6fe90a674d9b09c8915897ccabcaebe731d5f7d8ec952b402843bc55f"
VERIFIER = "48da3f3f37f5fad74ec54b9e239787f244efb1c891416038024edada76c1ed30"
LEGACY_ROWS = "f41b2aa56c5457b410c80030087a5084f83d6a1473a1fc7728a16d7d5aa910dd"
PASSES = ("system", "other", "decoder")


def require(test, label):
    if not test:
        raise ValueError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decode_rows(path, strict):
    # Same strict object-pair hook, every record, every read. No parsed row cache.
    raw = path.read_bytes()
    require(raw.endswith(b"\n"), "incomplete line")
    # Preserve bytes-oriented json.loads handling of BOMs, UTF-16 and UTF-32.
    if b"\0" in raw or b"\xef\xbb\xbf" in raw:
        return [json.loads(line,object_pairs_hook=strict) for line in raw.splitlines()]
    decoder = json.JSONDecoder(object_pairs_hook=strict)
    return [decoder.decode(line.decode("utf-8","surrogatepass")) for line in raw.splitlines()]


def child(root, variant):
    """Compare the bytes internally. The diagnostic process never exports a receipt."""
    require(variant in PASSES and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site,
            "isolated child required")
    verify = root/"verify.py"
    require(not verify.is_symlink() and digest(verify.read_bytes())==VERIFIER, "reader pin")
    spec = importlib.util.spec_from_file_location("pinned_offline", verify)
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    run = root/"run"
    expected = (root/"receipt.json").read_bytes()
    require(digest(expected)==RECEIPT, "comparison target")
    approval = json.loads(expected)["approval"]
    stat = dict(files=0,lines=0)

    def raw_only(event,args):
        if event.startswith(("subprocess.", "socket.", "ctypes.", "os.spawn", "os.exec", "os.posix_spawn")):
            raise RuntimeError("read-only timing")
        if event in ("os.system","os.fork","os.kill","os.remove","os.rename","os.mkdir","os.rmdir",
                     "os.chmod","os.truncate","os.link","os.symlink") or (event=="open" and args[2] & 3):
            raise RuntimeError("read-only timing")

    sys.addaudithook(raw_only)
    v = reader.checked(run,REQUEST)
    require(v["files"]["source/journal.py"]==LEGACY_ROWS and v["files"]["source/verify.py"]==VERIFIER,
            "source mismatch")
    if variant=="decoder":
        # Child-local experiment. Only the JSONL parser changes, before any consumer imports it.
        # The earlier signature is authoritative; nothing from this trial is admitted for training.
        sys.path.insert(0,str(run/"pending/source"))
        import journal
        def shadow_rows(path):
            records = decode_rows(path,journal.strict)
            stat["files"]+=1
            stat["lines"]+=len(records)
            return records
        journal.rows = shadow_rows
    import io
    capture=io.BytesIO()
    original_stdout=sys.stdout
    class Sink:
        buffer=capture
    try:
        sys.stdout=Sink()
        reader.main(run,REQUEST,approval)
    finally:
        sys.stdout=original_stdout
    require(capture.getvalue()==expected, "byte mismatch")
    if variant=="decoder":
        require(stat["files"]==40 and stat["lines"]>0, "reader path incomplete")
    print(json.dumps(dict(variant=variant, version=sys.version.split()[0], identical=True,
                          candidate=stat, rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))


def trial(archive, other):
    require(sys.platform=="darwin","RSS unit is bytes only on the tested Mac")
    interpreters=dict(system=Path("/usr/bin/python3"), other=other.resolve(), decoder=other.resolve())
    require(digest(archive.read_bytes())==ARCHIVE, "input archive")
    results=[]
    with tempfile.TemporaryDirectory(prefix="four-read-") as name:
        root=Path(name).resolve()/"evidence"
        with zipfile.ZipFile(archive) as z:
            z.extractall(name)
        for order in permutations(PASSES):
            records={}
            for variant in order:
                cmd=[str(interpreters[variant]),"-I","-B","-S",str(Path(__file__).resolve()),
                     "--child",str(root),variant]
                start=time.monotonic_ns()
                report=subprocess.check_output(cmd,timeout=90)
                seconds=(time.monotonic_ns()-start)/1e9
                record=json.loads(report)
                require(record["variant"]==variant and record["identical"] and seconds>0,"incomplete result")
                records[variant]=dict(record,seconds=seconds)
            results.append(dict(order=order,results=records))
            print("verified", len(results), "of 6", file=sys.stderr, flush=True)
    summary={}
    for variant in PASSES:
        data=[r["results"][variant] for r in results]
        values=[r["seconds"] for r in data]
        summary[variant]=dict(median=statistics.median(values),low=min(values),high=max(values),
                              peakBytes=max(r["rss"] for r in data),version=data[0]["version"])
    print(json.dumps(dict(schema="replay-cost-experiment/1", diagnosticOnly=True, archive=ARCHIVE,
                          receipt=RECEIPT, summary=summary, rounds=results),sort_keys=True,separators=(",",":")))


if __name__=="__main__":
    if sys.argv[1:2]==["--child"] and len(sys.argv)==4:
        child(Path(sys.argv[2]).resolve(),sys.argv[3])
    elif len(sys.argv)==3:
        trial(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        raise SystemExit("usage: replay_bench.py ARCHIVE_PATH OTHER_PYTHON")
