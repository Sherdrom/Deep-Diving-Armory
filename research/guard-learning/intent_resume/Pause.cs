// Nested in the per-game patrol bridge. Never retains a world object, route or callback.
private readonly record struct Pause(int Seq, int Stop, int Origin, int Goal);
private static void ListenTick(Character c, GuardAction old, bool contact, bool emergency)
{
    if (seats.ContainsKey(c) && (contact || emergency || old != GuardAction.Listen))
        LiveIntent.Forget(c);
}

private static void ListenSwitch(Character c, GuardAction next, bool safety)
{
    if (!seats.TryGetValue(c, out var ex)) return;
    if (next != GuardAction.Listen || safety) LiveIntent.Forget(c);
    else if (ex.Active != 0) LiveIntent.Suspend(c, ex);
}

internal static int AfterListen(Character c, bool noGoal, Hull[] rooms, int room, int[,] dist,
                                int[][] links, bool beforeDeadline)
{
    if (!seats.TryGetValue(c, out var ex)) return -1;
    return LiveIntent.Resume(c, ex, noGoal, rooms, room, dist, links, beforeDeadline);
}

private sealed partial class IntentRound
{
    internal void Forget(Character c) => Owner(c).Pending = null;

    // Before the original Yield, consult only this actor's already observed steering state.
    // Yield still closes the action. This marker is not an outstanding request.
    internal void Suspend(Character c, ActionExecutor ex)
    {
        var p = Owner(c);
        p.Pending = null;
        if (p.Dead || p.Rejected || p.Resumed || p.Issued is null || c.CurrentHull == null ||
            p.Last is not { } prior || prior.Seq != ex.Active || prior.Goal != ex.Target ||
            !ex.CanSuspend(frame, c.CurrentHull.ID)) return;
        p.Pending = new Pause(ex.Active, frame, c.CurrentHull.ID, ex.Target);
    }

    // The first subsequent choose consumes the marker even when it cannot restore the goal.
    // Restore the old index only. Keep the original deadline and the original game priority.
    internal int Resume(Character c, ActionExecutor ex, bool noGoal, Hull[] rooms, int room,
                        int[,] dist, int[][] links, bool beforeDeadline)
    {
        var p = Owner(c);
        if (p.Pending is not { } x) return -1;
        p.Pending = null;
        var r = Current(c);
        if (!noGoal || !beforeDeadline || p.Dead || p.Resumed || p.Rejected || !ex.Ready ||
            c.IsDead || c.IsIncapacitated || c.Removed || Ended113(c) ||
            ex.Count != x.Seq || p.Seq != x.Seq || r.Prior is not { } prior ||
            prior.Seq != x.Seq || prior.Goal != x.Goal || frame - prior.Frame >= 360 ||
            frame - x.Stop is < 1 or > 60 || (uint)room >= rooms.Length ||
            !ReferenceEquals(c.CurrentHull, rooms[room]) || rooms[room].Removed ||
            rooms[room].ID != x.Origin || rooms[room].Submarine == null) return -1;
        int i = Array.FindIndex(rooms, h => h.ID == x.Goal);
        if (i < 0 || i == room || rooms[i].Removed || rooms[i].Submarine != rooms[room].Submarine ||
            dist[room,i] is < 1 or > 6 || links[i].Length == 0) return -1;
        r.PauseAt = x.Stop;
        r.Restored = mode == "resume";
        return r.Restored ? i : -1;
    }
}
