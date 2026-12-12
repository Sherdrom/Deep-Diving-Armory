"""Run the archived two-map movement benchmark on four temporary macOS dedicated servers."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp
from time import monotonic
from xml.etree import ElementTree

from patrol.replay_clock import DUTIES, unpack


MOD = DUTIES.parents[2]
MOD_DLL = Path("bin/Mac/Server/Deep-Diving-ArmoryServer.dll")
RELATIVE_DLL = Path("LocalMods/Deep-Diving-Armory") / MOD_DLL
BUILD = "5d6727bc68c45f9844028b3cd78959fd94de71a8a03304382fd4a605ece57667"


def check_copy(game, i):
    settings = ElementTree.parse(game / "serversettings.xml").getroot().attrib
    expected = dict(port=str(29830+2*i), queryport=str(29831+2*i), IsPublic="False",
                    RequireAuthentication="False", enableupnp="false")
    if any(settings.get(k) != v for k, v in expected.items()) or not settings.get("password"):
        raise RuntimeError("Unexpected sandbox server settings")
    if sha256((game / RELATIVE_DLL).read_bytes()).hexdigest() != BUILD:
        raise RuntimeError("Unexpected sandbox DLL")


def prepare(work):
    tests = work / "test"
    tests.mkdir()
    unpack(tests)
    for filename in ("prepare.py", "platform_copies.py", "reset_run.py"):
        shutil.copyfile(tests / filename, work / filename)
    subprocess.run([sys.executable, "-B", work / "prepare.py"], cwd=MOD, check=True)
    target = work / "game" / RELATIVE_DLL
    if not target.resolve().is_relative_to(work / "game") or target.samefile(MOD / MOD_DLL):
        raise RuntimeError("Sandbox DLL is not isolated")
    shutil.copyfile(tests / "floor-server.dll", target)
    subprocess.run([sys.executable, "-B", work / "platform_copies.py"], cwd=work, check=True)
    for i in range(4):
        check_copy(work / f"w{i}/game", i)


def benchmark(output):
    if sys.platform != "darwin" or not __debug__:
        raise RuntimeError("Use macOS, APFS and Python with assertions enabled")
    if output.exists() or not output.parent.is_dir():
        raise ValueError("Supply an unused JSONL path in an existing directory")
    work = Path(mkdtemp(prefix="dda-quiet-")).resolve()
    start = monotonic()
    try:
        prepare(work)
        subprocess.run([sys.executable, "-B", work / "reset_run.py"], cwd=work, check=True)
        combined = work / "collected.jsonl"
        with combined.open("xb") as dest:
            for i in range(4):
                with (work / f"w{i}/reset.jsonl").open("rb") as source:
                    shutil.copyfileobj(source, dest)
        subprocess.run([sys.executable, "-B", work / "test/reset_trials.py",
                        DUTIES, "report", combined], cwd=DUTIES, check=True)
        with output.open("xb") as dest, combined.open("rb") as source:
            shutil.copyfileobj(source, dest)
        processes = subprocess.check_output(["/bin/ps", "-axo", "command="], text=True)
        if any(str(work) in line and ("DedicatedServer" in line or "BarotraumaMCPHost.dll" in line)
               for line in processes.splitlines()):
            raise RuntimeError("A benchmark process is still running")
    except BaseException:
        print(f"Kept the isolated run and worker logs in {work}", file=sys.stderr)
        raise
    shutil.rmtree(work)
    print(f"Verified {output} in {monotonic()-start:.2f} seconds including setup and teardown.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New JSONL file for the measured movement tracks")
    benchmark(parser.parse_args().output.resolve())
