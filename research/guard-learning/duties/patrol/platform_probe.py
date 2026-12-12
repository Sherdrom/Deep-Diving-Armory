"""Measure movement past a ladder using the quiet, single-actor 60 Hz trace."""


def platform_times(frames, *, upper, ladder, ladder_x, target_x=None):
    """One-based timestamps. Keep failures and incomplete 15-frame holds visible."""
    mounted = entered = off = grounded = arrived = None
    stable = 0
    for tick, frame in enumerate(frames, 1):
        room, x, climbing, selected, on_ground = (frame[i] for i in (0, 1, 7, 8, 13))
        if climbing and selected == ladder and mounted is None:
            mounted = tick
        if mounted is None or room != upper:
            stable = 0
            continue
        if entered is None:
            entered = tick
        if not climbing and off is None:
            off = tick
        if not climbing and on_ground:
            if grounded is None:
                grounded = tick
            if abs(x - ladder_x) >= 80 and (target_x is None or abs(x - target_x) <= 65):
                stable += 1
                if stable == 15:
                    arrived = tick
                    break
                continue
        stable = 0
    return dict(mounted=mounted, entered=entered, off=off, grounded=grounded, arrived=arrived)


def load_pairs(rows):
    """Match previous-map treatments at the same slot, seed, destination and offset."""
    by_slot = {(r["worker"], r["slot"]): r for r in rows}
    if len(rows) != len(by_slot):
        raise ValueError("Duplicate instance and slot")
    pairs = {}
    for row in rows:
        if row["slot"] == 0:
            continue
        previous = by_slot.get((row["worker"], row["slot"] - 1))
        if previous is None:
            raise ValueError("Missing previous map")
        key = row["key"], row["slot"], row["seed"], row["dx"]
        arm = "same" if previous["key"] == row["key"] else "changed"
        pair = pairs.setdefault(key, {})
        if arm in pair:
            raise ValueError("Duplicate map transition")
        pair[arm] = row["load"]
    if any(len(pair) != 2 for pair in pairs.values()):
        raise ValueError("Incomplete map transition pair")
    return pairs
