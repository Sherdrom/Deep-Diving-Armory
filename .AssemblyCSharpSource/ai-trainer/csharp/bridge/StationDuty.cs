namespace DDA.EnemyAI;

internal enum StationRole { Outpost, Ordinary, Hunter }

// Each order belongs to one pair. Progress is reported by the NPC standing in the room.
internal sealed class StationDuty(Character actor, StationRole role, string? mission, int cadence = 0,
    bool sweep = false, bool squadSteps = false, bool timeBids = false)
{
    internal readonly Character Actor = actor;
    internal readonly StationRole Role = role;
    internal bool MissionCombat { get; } = role == StationRole.Hunter
        ? GuardSystem.HunterPrefab(actor) : mission?.StartsWith("deep_destory_",StringComparison.Ordinal) == true;
    private readonly string? missionId = mission;
    private readonly Hull home = actor.CurrentHull!;
    private Order? order;
    private Hull? lastReport;
    private double retryAt, returnUntil;
    private int accepted, covered, checkedRooms, failures;
    private string lastResult = "none";
    private readonly Dictionary<Hull,double>? roundAttempts = cadence > 0 ? new() : null;
    private double lastEvidence = Now, nextRound;
    private int roundsIssued, roundsDone, matchedSteps;
    private int routeReports;
    internal bool UsesRouteReports => sweep;
    internal void ReceivePatrol(Hull from, Hull? goal, double time)
    {
        if (!sweep || roundAttempts == null) return;
        roundAttempts[from] = time;
        if (goal != null) roundAttempts[goal] = time;
        routeReports++;
    }
    private string roundResult = "none";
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

    // The shared station still owns commands. Each elite has its own unassigned patrol memory.
    private GuardDutyController? freePatrol;
    private int level, freeInput, quietFrames, weakFrames, switches;
    internal bool UsingFree { get; private set; }
    internal void ConfigurePatrol(int setting)
    {
        level = setting;
        freePatrol = setting == 0 ? null : new GuardDutyController(Actor, Role == StationRole.Hunter,
            Enumerable.Repeat(DutyAction.Patrol, 64).ToArray());
        freeInput = quietFrames = weakFrames = switches = 0;
        UsingFree = false;
    }
    internal GuardDutyController? SelectPatrol(GuardObservation obs, GuardAction rule)
    {
        freeInput = 0;
        if (freePatrol == null || order != null || Now < returnUntil || Actor.CurrentHull?.Submarine != home.Submarine ||
            obs.Contact != 0 || rule == GuardAction.Listen) return null;
        if (obs.Cue == CueKind.None || obs.CueAge >= 4) freeInput = 1;
        else if (level == 2 && obs.Cue is CueKind.Footstep or CueKind.Thermal) freeInput = 2;
        return freeInput == 0 ? null : freePatrol;
    }
    internal void RecordPatrol(bool accepted)
    {
        bool active = freeInput != 0 && accepted;
        if (active != UsingFree) switches++;
        UsingFree = active;
        if (active && freeInput == 1) quietFrames++;
        if (active && freeInput == 2) weakFrames++;
    }
    internal string PatrolStatus => $"mix={level} quietFrames={quietFrames} weakFrames={weakFrames} switches={switches}";

    private sealed class Order(StationDuty owner, StationDuty other, Hull room, bool relief, double now, bool quiet = false)
    {
        internal readonly StationDuty Owner = owner, Other = other;
        internal readonly Hull Goal = room;
        internal readonly bool Relief = relief;
        internal readonly bool Quiet = quiet;
        internal double SurveySince = double.NaN;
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
    internal bool CanAnswer(StationDuty caller, Hull goal, bool quiet) =>
        Role != StationRole.Outpost && (Role == StationRole.Hunter || missionId == caller.missionId) &&
        (!quiet || Role == StationRole.Ordinary && Now - lastEvidence >= 1) &&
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

    internal bool UsesTravelBids => timeBids;
    private int timedChecks, timedReliefs;
    internal float EstimateResponse(StationDuty peer, Hull goal, out bool relief)
    {
        Hull from = peer.Actor.CurrentHull!;
        float direct = HunterPatrol.ArrivalSeconds(from,goal);
        float covered = HunterPatrol.ArrivalSeconds(from,home) + HunterPatrol.ArrivalSeconds(home,goal);
        relief = (peer.Role == StationRole.Ordinary || from == home) && covered <= direct;
        return relief ? covered : direct;
    }

    internal void Offer(Hull goal)
    {
        double now = Now;
        if (Role != StationRole.Outpost || Busy || goal == home || goal.Submarine != home.Submarine ||
            Actor.CurrentHull != home || now < retryAt || goal == lastReport) return;
        retryAt = now + 1;
        var peer = GuardSystem.FindStationPartner(this,goal);
        if (peer == null) return;
        bool relief;
        if (timeBids)
        {
            EstimateResponse(peer,goal,out relief);
            if (relief) timedReliefs++; else timedChecks++;
        }
        else
        {
            Hull volunteer = peer.Actor.CurrentHull!;
            relief = peer.Role == StationRole.Hunter
                ? volunteer == home && Vector2.DistanceSquared(home.WorldPosition,goal.WorldPosition) <= 600 * 600
                : volunteer == home || volunteer != goal && Vector2.DistanceSquared(volunteer.WorldPosition,home.WorldPosition) <
                    Vector2.DistanceSquared(volunteer.WorldPosition,goal.WorldPosition);
        }
        lastReport = goal;
        order = peer.order = new(this,peer,goal,relief,now);
        cachedRoom = peer.cachedRoom = null;
        accepted++;
        peer.accepted++;
    }

    private void OfferRound(double now)
    {
        if (roundAttempts == null || Actor.CurrentHull != home || now < retryAt || now < nextRound ||
            now - lastEvidence < cadence) return;
        nextRound = now + 1;
        var peer = GuardSystem.FindStationPartner(this,home,quiet:true);
        if (peer?.Actor.CurrentHull is not { } from) return;
        Hull? room = sweep ? HunterPatrol.NextSweepRoom(home,roundAttempts) :
            HunterPatrol.NextRoundRoom(from,home,roundAttempts);
        if (room == null) return;
        roundAttempts[room] = now;
        order = peer.order = new(this,peer,room,sweep,now,quiet:true);
        cachedRoom = peer.cachedRoom = null;
        roundsIssued++;
        peer.roundsIssued++;
    }

    internal bool ConfirmFriendlyStep(GuardPlace heard)
    {
        if (squadSteps && GuardSystem.AccountForSquadStep(this,heard))
        {
            matchedSteps++;
            return true;
        }
        StationDuty? peer;
        if (order is { Quiet:true } job)
            peer = job.Owner == this ? job.Other : job.Owner;
        else if (roundAttempts != null && order == null && Actor.CurrentHull == home)
            peer = GuardSystem.FindStationPartner(this,home,quiet:true);
        else return false;
        if (peer == null || !Linked(Actor,peer.Actor) || !GuardSenses.CanAccountForStep(peer.Actor,heard)) return false;
        matchedSteps++;
        return true;
    }

    internal bool CanConfirmStep(StationDuty listener, GuardPlace heard) =>
        this != listener && squadSteps && GuardSenses.CanAccountForStep(Actor,heard) && Linked(Actor,listener.Actor);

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
        if (job.Quiet)
        {
            roundResult = reason;
            if (reason == "checked") roundsDone++;
            if (job.Relief && this == job.Owner && Actor.CurrentHull != home) returnUntil = Now + 12;
            nextRound = Now + cadence;
            return;
        }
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
        if (fresh || obs.Contact != 0 || urgent) lastEvidence = Now;
        if (fresh && order is { Quiet: true } quiet)
        {
            // Keep the relief at the post while the commander recalls a covered patrol.
            if (quiet.Relief && quiet.Covered && quiet.Owner.order == quiet.Other.order && Linked(quiet.Owner.Actor,quiet.Other.Actor))
            {
                if (quiet.ReturnReason == null) quiet.ReturnToPost("cue", Now);
            }
            else Cancel("cue");
        }
        if (!fresh) lastReport = null;
        if (urgent || here == null || Actor.LockHands || Actor.IsOnPlayerTeam || here.Submarine != home.Submarine)
        {
            Cancel("interrupted");
            return null;
        }
        if (obs.Contact != 0)
        {
            if (sweep && order is { Quiet:true, Covered:true } active && here != home &&
                active.Other.order == active && Linked(Actor,active.Other.Actor) && Now < active.Until)
            {
                active.LastOwner = Now;
                if (active.ReturnReason == null) active.ReturnToPost("contact", Now);
            }
            else Cancel("contact");
            return null;
        }
        double now = Now;
        if (rule == GuardAction.Listen) return null;
        if (order == null && Role == StationRole.Outpost && fresh && clue.Sub == home.Submarine &&
            Hull.FindHull(clue.World,here) is { } room && room != home)
        {
            Offer(room);
            if (order == null && freeInput == 0) return here == home ? GuardAction.Hold : Go(home);
        }
        if (!fresh && order == null && roundAttempts != null) OfferRound(now);
        if (order is { } job)
        {
            bool owner = this == job.Owner;
            StationDuty peer = owner ? job.Other : job.Owner;
            bool linked = peer.order == job && Linked(Actor,peer.Actor);
            if (owner && job.ReturnReason == null && fresh && clue.Sub == home.Submarine && Hull.FindHull(clue.World,here) == job.Goal)
                job.ReportAt = now - obs.CueAge;
            bool stale = !job.Quiet && owner && job.ReturnReason == null && now - job.ReportAt >= 5.5;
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
                    if (inspecting) job.SurveySince = double.NaN;
                    if (!owner && job.Relief && job.Covered && linked)
                    {
                        Cancel("vacated");
                        return null;
                    }
                    return Go(target);
                }
                if (inspecting && job.Quiet)
                {
                    var moving = Go(target);
                    if (order == null) return moving;
                    Vector2 delta = WaypointPosition!.Value - Actor.WorldPosition;
                    if (Math.Abs(delta.X) > 110 || Math.Abs(delta.Y) > 160)
                    {
                        job.SurveySince = double.NaN;
                        return moving;
                    }
                    Destination = null;
                    progressAt = now;
                    if (double.IsNaN(job.SurveySince)) job.SurveySince = now;
                    if (now - job.SurveySince < 1.2) return GuardAction.Search;
                }
                if (!owner && job.Relief && !job.Covered && linked)
                {
                    job.Covered = true;
                    covered++;
                    peer.covered++;
                    if (job.Quiet) GuardSystem.ReportPatrol(peer.Actor,post,job.Goal,now);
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
        if (roundAttempts != null)
        {
            if (here != home) return Go(home);
            return fresh ? GuardAction.Search : GuardAction.Hold;
        }
        return null;
    }

    internal string Describe() => $" station={Role} orders={accepted} covered={covered} checkedRooms={checkedRooms}" +
        $" {PatrolStatus} interrupted={failures} result={lastResult} order={(order is { } job ? (job.Quiet ? "round" : job.Relief ? "relief" : "check") : "none")}" +
        $" stationHome={home.ID} stationDest={Destination?.ID ?? 0} returning={order?.ReturnReason ?? "none"}" +
        $" timeBids={(timeBids ? 1 : 0)} timedChecks={timedChecks} timedReliefs={timedReliefs} cadence={cadence} sweep={(sweep ? 1 : 0)} squadSteps={(squadSteps ? 1 : 0)} routeReports={routeReports} rounds={roundsIssued} roundsDone={roundsDone} matchedSteps={matchedSteps} roundResult={roundResult} roundGoal={(order is { Quiet:true } jobRound ? jobRound.Goal.ID : 0)}";
}
