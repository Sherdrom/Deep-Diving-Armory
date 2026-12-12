"""Movement metrics for the 60 Hz ladder intervention, independent of mission scoring."""
from collections import defaultdict, deque
from itertools import groupby


def repeat_onsets(hulls):
    """First one-based frame with ten crossings in 600 frames, per unordered boundary."""
    recent = defaultdict(lambda: deque(maxlen=10))
    found = set()
    previous = None
    for tick, hull in enumerate(hulls, 1):
        if previous and hull and previous != hull:
            pair = min(previous, hull), max(previous, hull)
            if pair not in found:
                crossings = recent[pair]
                crossings.append(tick)
                if len(crossings) == 10 and tick - crossings[0] < 600:
                    found.add(pair)
                    yield pair, tick
        previous = hull


def repeats(hulls, boundary=None):
    """Ten crossings by one actor on one boundary in any 600 consecutive frames."""
    return any(boundary is None or pair == boundary for pair, _ in repeat_onsets(hulls))


def first_landing(track):
    """Follow the first observed upward crossing until ground contact, exit or cutoff."""
    entered = False
    previous = None
    for frame in track:
        if previous and previous[0] == 158 and previous[7] and frame[0] == 115:
            entered = True
        if entered:
            if frame[0] != 115:
                return "left"
            if frame[13]:
                return "ground"
        previous = frame
    return "cutoff" if entered else "absent"


def movement(row, *, targeted):
    traces = [[frame[i:i+18] for frame in row["frames"]]
              for i in range(0, 18 * len(row["hunters"]), 18)]
    boundary = (115, 158) if targeted else None
    return {
        "repeat": any(repeats((f[0] for f in track), boundary) for track in traces),
        "landings": [first_landing(track) for track in traces] if targeted else [],
        "longest": max((sum(group) for track in traces
                        for active, group in groupby(f[16] for f in track) if active), default=0),
    }
