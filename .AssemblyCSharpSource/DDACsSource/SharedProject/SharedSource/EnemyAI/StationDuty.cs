namespace DDA.EnemyAI;

internal enum StationRole { Outpost, Ordinary, Hunter }

// Each order belongs to one pair. Progress is reported by the NPC standing in the room.
internal sealed class StationDuty(Character actor, StationRole role, string? mission)
{
    internal readonly Character Actor = actor;
    internal readonly StationRole Role = role;
    private readonly string? missionId = mission;
    private readonly Hull home = actor.CurrentHull!;
    private Order? order;
    private Hull? lastReport;
    private double retryAt, returnUntil;
    private int accepted, covered, checkedRooms, failures;
    private string lastResult = "none";
    internal Hull? Destination { get; private set; }
    private Hull? cachedRoom;
    private WayPoint? waypoint;
    private Vector2 progressPosition;
    private double progressAt;
    internal Vector2? WaypointPosition => Destination == null ? null : waypoint?.WorldPosition ?? Destination.WorldPosition;
    private GuardAction Go(Hull room)
    {
        Destination = room;
        if (cachedRoom != room || waypoint is { IsDisabled: true } or { Removed: true })
        {
            cachedRoom = room;
            waypoint = GuardHandoff.CheckPoint(room);
            progressPosition = Actor.Position;
            progressAt = Now;
        }
        else if (Vector2.DistanceSquared(Actor.Position,progressPosition) >= 35 * 35)
        {
            progressPosition = Actor.Position;
            progressAt = Now;
        }
        else if (order != null && Now - progressAt > 3.5)
        {
            Cancel("blocked");
            return GuardAction.Hold;
        }
        return GuardAction.Patrol;
    }
    internal bool Busy => order != null;

    private sealed class Order(StationDuty owner, StationDuty other, Hull room, bool relief, double now)
    {
        internal readonly StationDuty Owner = owner, Other = other;
        internal readonly Hull Goal = room;
        internal readonly bool Relief = relief;
        internal double Until = now + 12, LastOwner = now, LastOther = now, ReportAt = now;
        internal bool Covered;
        internal string? ReturnReason;
        internal void ReturnToPost(string reason, double time)
        {
            ReturnReason = reason;
            Until = time + 12;
        }
    }

    private static double Now => GameMain.GameSession.RoundDuration;
    internal bool CanAnswer(StationDuty caller, Hull goal) =>
        Role != StationRole.Outpost && (Role == StationRole.Hunter || missionId == caller.missionId) &&
        order == null && Now >= retryAt && Actor.CurrentHull?.Submarine == goal.Submarine &&
        !Actor.LockHands && Linked(Actor,caller.Actor);

    private static bool Linked(Character a, Character b)
    {
        if (a.CurrentHull == null || b.CurrentHull == null || a.Submarine != b.Submarine ||
            a.Removed || b.Removed || a.IsIncapacitated || b.IsIncapacitated ||
            a.IsOnPlayerTeam || b.IsOnPlayerTeam || !GuardSystem.SameSquad(a,b)) return false;
        if (GuardSystem.Radio(a) is { } tx && GuardSystem.Radio(b) is { } rx &&
            rx.CanReceive(tx) && tx.CanReceive(rx)) return true;
        return a.CurrentHull == b.CurrentHull && GuardSenses.CanSee(a,b) && GuardSenses.CanSee(b,a);
    }

    internal void Offer(Hull goal)
    {
        double now = Now;
        if (Role != StationRole.Outpost || Busy || goal == home || goal.Submarine != home.Submarine ||
            Actor.CurrentHull != home || now < retryAt || goal == lastReport) return;
        retryAt = now + 1;
        var peer = GuardSystem.FindStationPartner(this,goal);
        if (peer == null) return;
        Hull volunteer = peer.Actor.CurrentHull!;
        bool relief = peer.Role == StationRole.Hunter
            ? volunteer == home && Vector2.DistanceSquared(home.WorldPosition,goal.WorldPosition) <= 600 * 600
            : volunteer == home || volunteer != goal && Vector2.DistanceSquared(volunteer.WorldPosition,home.WorldPosition) <
                Vector2.DistanceSquared(volunteer.WorldPosition,goal.WorldPosition);
        lastReport = goal;
        order = peer.order = new(this,peer,goal,relief,now);
        cachedRoom = peer.cachedRoom = null;
        accepted++;
        peer.accepted++;
    }

    internal void Cancel(string reason)
    {
        if (order is not { } job) return;
        // A disconnected peer will independently time out its last message.
        StationDuty peer = job.Owner == this ? job.Other : job.Owner;
        Finish(job,reason);
        if (peer.order == job && Linked(Actor,peer.Actor)) peer.Finish(job,reason);
    }

    private void Finish(Order job, string reason)
    {
        order = null;
        Destination = null;
        lastResult = reason;
        if (reason == "checked") checkedRooms++;
        else failures++;
        retryAt = Now + 3;
        if (this == job.Owner && Actor.CurrentHull != home) returnUntil = Now + 12;
    }

    internal GuardAction? Step(GuardObservation obs, GuardAction rule, GuardPlace clue, bool urgent)
    {
        Destination = null;
        var here = Actor.CurrentHull;
        bool fresh = obs.Cue != CueKind.None && obs.CueAge < 4;
        if (!fresh) lastReport = null;
        if (urgent || here == null || Actor.LockHands || Actor.IsOnPlayerTeam || here.Submarine != home.Submarine)
        {
            Cancel("interrupted");
            return null;
        }
        if (obs.Contact != 0)
        {
            Cancel("contact");
            return null;
        }
        double now = Now;
        if (rule == GuardAction.Listen) return null;
        if (order == null && Role == StationRole.Outpost && fresh && clue.Sub == home.Submarine &&
            Hull.FindHull(clue.World,here) is { } room && room != home)
        {
            Offer(room);
            if (order == null) return here == home ? GuardAction.Hold : Go(home);
        }
        if (order is { } job)
        {
            bool owner = this == job.Owner;
            StationDuty peer = owner ? job.Other : job.Owner;
            bool linked = peer.order == job && Linked(Actor,peer.Actor);
            if (owner && job.ReturnReason == null && fresh && clue.Sub == home.Submarine && Hull.FindHull(clue.World,here) == job.Goal)
                job.ReportAt = now - obs.CueAge;
            bool stale = owner && job.ReturnReason == null && now - job.ReportAt >= 5.5;
            if (stale && job.Relief && job.Covered && here != home && linked)
                job.ReturnToPost("stale", now);
            if (stale && job.ReturnReason == null)
                Cancel("stale");
            else if (now >= job.Until || now - (owner ? job.LastOther : job.LastOwner) > 1.5)
                Cancel(now >= job.Until ? "expired" : "lost");
            else
            {
                if (linked)
                {
                    if (owner) job.LastOwner = now;
                    else job.LastOther = now;
                }
                Hull post = job.Owner.home;
                bool inspecting = owner ? job.Relief && job.Covered && job.ReturnReason == null : !job.Relief;
                Hull target = inspecting ? job.Goal : post;
                if (here != target)
                {
                    if (!owner && job.Relief && job.Covered && linked)
                    {
                        Cancel("vacated");
                        return null;
                    }
                    return Go(target);
                }
                if (!owner && job.Relief && !job.Covered && linked)
                {
                    job.Covered = true;
                    covered++;
                    peer.covered++;
                }
                if (owner && inspecting && linked)
                {
                    job.ReturnToPost("checked", now);
                    return Go(post);
                }
                if ((inspecting || owner && job.ReturnReason != null) && linked) Cancel(job.ReturnReason ?? "checked");
                else return GuardAction.Hold;
            }
        }
        if (now < returnUntil && here != home)
        {
            return Go(home);
        }
        returnUntil = 0;
        return null;
    }

    internal string Describe() => $" station={Role} orders={accepted} covered={covered} checkedRooms={checkedRooms}" +
        $" interrupted={failures} result={lastResult} order={(order is { } job ? (job.Relief ? "relief" : "check") : "none")}" +
        $" stationHome={home.ID} stationDest={Destination?.ID ?? 0} returning={order?.ReturnReason ?? "none"}";
}
