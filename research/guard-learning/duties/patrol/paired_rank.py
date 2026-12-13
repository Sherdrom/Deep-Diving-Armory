"""Optional research build: instrument(home, out, extra, seed=...) for all paired runs."""
from pathlib import Path
import shutil

from patrol import action_smoke


def instrument(home, out, extra=None, *, seed=None):
    """Keep the fixture's seat assignment. None uses the native ID, including in the log."""
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**32):
        raise ValueError("Expected an independent uint32 experiment seed or None")
    if home.resolve().parent != Path("/private/tmp") or not home.name.startswith("dda-action."):
        raise ValueError("Use a staged action_smoke scratch directory")
    literal = "null" if seed is None else f"{seed}u"

    def attach(code, patch):
        if extra:
            extra(code, patch)
        shutil.copyfile(action_smoke.D/"training/PatrolSalt.cs", code/"PatrolSalt.cs")
        patch("ActionExecutor", "internal int Count {", "internal string Seat => actor;\n    internal int Count {")
        patch("PatrolBridge", "internal static void Start(", """
    internal static int RankSalt(Character actor, Hull[] rooms)
    {
        if (!seats.TryGetValue(actor, out var ex)) return actor.ID;
        var input = PatrolSalt.Resolve(ex.Seat, actor.ID, __SEED__);
        Write("rank_inputs", new { episode, frame, seq = ex.Count + 1, input,
            orderedRooms = rooms.Select(h => h.ID).ToArray() });
        return input.Salt;
    }

    internal static void Start(""".replace("__SEED__", literal))
        patch("HunterPatrol", "map.Distance,now,actor.ID,weights,",
              "map.Distance,now,PatrolBridge.RankSalt(actor,map.Rooms),weights,")

    action_smoke.instrument(home, out, attach)
