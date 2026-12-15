"""Offline handoff for the already completed first G3 capture. No runner or grant writer."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import runpy
import sys

RUN = "ig390c14dab3f56"
REQUEST = "6ff9ec30bf2778805bea564d5ad7f0f82251ddde4a45b238727ad03e499b0b3e"
APPROVAL = "70d5dd2bb4e868b32e5bc85fd841c8ee3984fe2053fb13c8df27faf07581b627"
KIT = "c48fcbc0b17df4a390146789c20fc19ddb1a5c71b0ebde52a7f47617a4e49743"
WINDOW = "7ce0dd8e5402476870fbd090f1cc4056b33a7b326dce77c00b0c8334e7afe6a4"
PACK = "cde0f566aea989f52f588df040d1353ed44e2adbe40e816fd90e8befd3ab87b1"
VERIFIER = "76ccaabdadd514e71eb71dd60f00a6e8a3081ef32463b1eae62836249fac7ae1"
PROGRAM = "137e7c54d09a35bc3c0d023dd05c96e518eb22034fdf0e4b3983f061fd49742c"
INVENTORY = "797a84d38cee5784f25df1d8bc147d86d7613d414a900b9ba151a3c9bca15803"
FAILURE = "737007524bb9af86dde7b6c6da9a2772aa55ac5cc2d594e2e4fd896f41156013"


def need(ok, what):
    if not ok:
        raise ValueError(what)


def digest(p):
    need(p.is_file() and p.resolve() == p and p.stat().st_nlink == 1, "file identity")
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def manifest(items):
    return hashlib.sha256("".join(digest(p)+"  "+n+"\n" for n,p in sorted(items)).encode()).hexdigest()


def check(m, t, log):
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "use -I -B -S")
    need("pack" not in sys.modules and digest(log) == FAILURE, "unexpected process or failure")
    need(t.name == RUN and m.resolve() == m and t.resolve() == t, "original roots")
    kit = m/"kit"
    src = t/"pending"
    dest = m/f"patrol-g3-{RUN}.zip"
    need(not os.path.lexists(dest) and not list(m.glob(".g3-pack-*")), "existing output")
    need(manifest([(p.name,p) for p in kit.iterdir()]) == KIT, "kit identity")
    need(digest(kit/"window.py") == WINDOW and digest(kit/"pack.py") == PACK, "dispatch")
    need(digest(src/"source/verify.py") == VERIFIER and digest(src/"request.json") == REQUEST,
         "request and verifier")
    need(digest(src/"g3-program.json") == digest(kit/"g3-program.json") == PROGRAM, "inventory")
    need(json.loads((kit/"g3-program.json").read_bytes())["files"]["g3_host/pack.py"] == PACK,
         "collector pack source")
    lib = Path(pwd.getpwuid(os.getuid()).pw_dir)/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
    need(digest(lib/"patrol-g3-approvals"/(RUN+".json")) == APPROVAL and
         digest(lib/"patrol-g3-claims"/(RUN+".json")) == digest(t/"ig3-claim.json"), "custody")
    need(json.loads((src/"request.json").read_bytes())["root"] == str(t), "frozen origin")
    need(not any(os.path.lexists(t/k) for k in ("revoked","failed.json","unit-a","unit-b","unit-c","unit-d")),
         "unclean window")
    report = json.loads((t/"summary.json").read_bytes())
    need(report["status"] == "PASS" and report["request"] == REQUEST and report["jobs"] == 100
         and len(set(report["workers"])) == 4 and report["updates"] == 0, "incomplete capture")
    paths = [t/n for n in ("summary.json","spent.json","window.json","ig3-claim.json")]
    for folder in ("pending","output","wave-a-b-c-d"):
        paths.extend(f for f in (t/folder).rglob("*") if f.is_file())
    need(len(paths) == 1522 and manifest([("run/"+p.relative_to(t).as_posix(),p) for p in paths])
         == INVENTORY, "changed original")
    return kit, dest


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for k in ("work","root","failure"):
        ap.add_argument(k, type=Path)
    ap.add_argument("--publish", action="store_true")
    a = ap.parse_args()
    kit, dest = check(a.work, a.root, a.failure)
    spec = importlib.util.spec_from_file_location("pack", kit/"pack.py")
    pack = importlib.util.module_from_spec(spec)
    sys.modules["pack"] = pack
    spec.loader.exec_module(pack)
    need(Path(pack.make.__code__.co_filename) == kit/"pack.py" and digest(kit/"pack.py") == PACK,
         "bound module")
    print("checked", INVENTORY, "module", PACK, flush=True)
    if not a.publish:
        return
    with (a.work/"offline-dispatch.json").open("x") as f:
        json.dump(dict(archiveInput=INVENTORY,firstError=FAILURE,dispatcher=digest(Path(__file__).resolve())),
                  f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    sys.argv = [str(kit/"window.py"), str(a.work), "pack", str(a.root), REQUEST, APPROVAL, str(dest)]
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    main()
