"""Verify the G1 handoff using only frozen bytes, current readers and isolated CPU fixtures."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
G1 = HERE.parent / "intent_graph"
ROOT = "evidence/"
ENGINEERING = "3448c404ecfd19a71e252bdb9bdded9c4d52f266dced49d9a3eccf64be9f9a04"
TRAINING = "6c56865e1a6525a2f913f8c9e7a404e8ab293718c831e90a75c0ca91c5ece864"
PINS = "a6d1d90d4998ee414cf1859877eced19f2ea3dde8d24d54ec34530da3d0cac6e"
IMAGE = "010afb6bc2c10d01c3b54db4d6a1388ad085b362f0a180296c3a0c4dd22d7b64"


def check(data, expected, name):
    if sha256(data).hexdigest() != expected:
        raise ValueError("hash " + name)


def verify_files(raw, folder):
    seen = set()
    for line in raw.decode("ascii").splitlines():
        pin, name = line.split("  ", 1)
        if not name or Path(name).name != name or name in seen:
            raise ValueError("manifest " + name)
        seen.add(name)
        check((folder / name).read_bytes(), pin, name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--archive", type=Path, help="frozen legacy spatial ZIP")
    parser.add_argument("--streams-only", action="store_true", help="skip CLR probes and synthetic counterfactuals")
    args = parser.parse_args()
    data = args.bundle.read_bytes()
    check(data, args.sha256, "G1 handoff")
    bcl, train = "g1-bcl.zip", "g1-2bec95e1-synthetic.zip"
    names = [bcl, train, "g1-17.sha256", "image.json", "review.json", "review.sha256"]
    with ZipFile(BytesIO(data)) as z:
        if sorted(z.namelist()) != sorted(ROOT + n for n in names + ["SHA256SUMS"]):
            raise ValueError("bundle members")
        members = {name: z.read(ROOT + name) for name in names}
        manifest = "".join(sha256(members[n]).hexdigest() + "  " + n + "\n" for n in sorted(names))
        if z.read(ROOT + "SHA256SUMS") != manifest.encode():
            raise ValueError("bundle checksums")
    for name, pin in ((bcl, ENGINEERING), (train, TRAINING), ("g1-17.sha256", PINS), ("image.json", IMAGE)):
        check(members[name], pin, name)
    verify_files(members["g1-17.sha256"], G1)
    verify_files(members["review.sha256"], HERE)
    with TemporaryDirectory() as base:
        for name in (bcl, train):
            (Path(base) / name).write_bytes(members[name])
        cmd = [sys.executable, "-I", "-B", "-S", str(HERE / "review.py"), "--bcl", bcl,
               "--sha256", ENGINEERING, "--training", train]
        if args.archive:
            cmd.extend(["--archive", str(args.archive.resolve())])
        if args.streams_only:
            cmd.append("--streams-only")
        actual = subprocess.check_output(cmd, cwd=base, timeout=240)
    if args.streams_only:
        import json
        recorded = json.loads(members["review.json"])
        keys = {"schema", "model", "architecture", "scope", "nativeStarts", "permission", "training", "stream"}
        if json.loads(actual) != {k: recorded[k] for k in keys}:
            raise ValueError("streams receipt")
    elif actual != members["review.json"]:
        raise ValueError("review receipt")
    sys.stdout.buffer.write(actual)


if __name__ == "__main__":
    main()
