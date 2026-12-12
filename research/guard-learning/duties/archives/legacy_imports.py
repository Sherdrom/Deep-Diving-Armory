"""Write import aliases to a new temporary directory for scripts in frozen archives."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory to add to PYTHONPATH")
    destination = parser.parse_args().directory
    destination.mkdir()
    # Frozen scripts select their own duties checkout on sys.path, including in child processes.
    for module in (
        "harness.maps", "harness.native",
        "patrol.fit_squad", "patrol.handoff", "patrol.route_native",
        "perception.door_probe", "perception.obstacle_replay", "perception.obstacle_transfer",
        "station.station_benchmark", "station.station_native", "station.station_shifts",
    ):
        group, name = module.split(".")
        (destination / f"{name}.py").write_text(
            f"import sys\nfrom {group} import {name}\nsys.modules[__name__] = {name}\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
