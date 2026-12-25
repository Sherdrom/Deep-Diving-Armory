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
    internal Hull Home => home;
    internal readonly GuardPlace Post = GuardPlace.At(actor.Submarine, actor.WorldPosition);
    private Order? order;
    private TacticalOrder? tactical;
    private Hull? lastReport, lastPatrolRoom, lastPatrolGoal;
    private double retryAt, returnUntil, nextPatrolReport, nextCombatCommand;
    internal double LastAlertAt { get; private set; } = double.NegativeInfinity;
    internal void MarkAlert(double now) => LastAlertAt = now;
    internal bool RunInTransit => tactical?.Directive == 2;
    internal bool IsIdleOrdinary => Role == StationRole.Ordinary && order == null && tactical == null &&
        Now >= retryAt && !Actor.LockHands && Actor.CurrentHull != null && !Actor.Removed && !Actor.IsIncapacitated;
    internal bool LinkedTo(StationDuty other) => Linked(Actor, other.Actor);
    private readonly record struct TacticalOrder(StationDuty Owner, Hull Goal, int Directive, double Until, Hull? Watch);
    internal Hull? WatchTarget => tactical?.Watch;
    internal Hull? Overwatch => tactical is { Watch: { } target } tac && Actor.CurrentHull == tac.Goal ? target : null;
    private int accepted, covered, checkedRooms, failures;
    private string lastResult = "none";
    private readonly Dictionary<Hull,double>? roundAttempts = cadence > 0 ? new() : null;
    private readonly Dictionary<Hull,double> probeHistory = new();
    private readonly Dictionary<Hull,double> blockedRooms = new();
    private double lastEvidence = Now, nextRound, doorNudgeAt;
    internal bool IsRoomBlocked(Hull room) => blockedRooms.TryGetValue(room, out double until) && Now < until;
    internal void BlockRoom(Hull room, double until) =>
        blockedRooms[room] = Math.Max(until, blockedRooms.GetValueOrDefault(room));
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
    private double progressAt, lastGoAt = double.NegativeInfinity;
    internal Vector2? WaypointPosition => Destination == null ? null : waypoint?.WorldPosition ?? Destination.WorldPosition;
    private GuardAction Go(Hull room)
    {
        if (Actor.CurrentHull != room && IsRoomBlocked(room))
        {
            Cancel("blocked");
            returnUntil = 0;
            return GuardAction.Hold;
        }
        Destination = room;
        bool resumed = Now - lastGoAt > 0.5;
        lastGoAt = Now;
        if (cachedRoom != room || resumed || waypoint is { IsDisabled: true } or { Removed: true })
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
        else if (Now - progressAt > 1.5 && Now >= doorNudgeAt &&
            Actor.CurrentHull is { } curRoom && curRoom != room)
        {
            doorNudgeAt = Now + 1.5;
            GuardCombatTactics.TryOpenBlockingDoor(Actor, curRoom, room);
        }
        if (Now - progressAt > 3.5)
        {
            BlockRoom(room, Now + 20.0);
            GuardController.ResetStalledPath(Actor);
            Cancel("blocked");
            Destination = null;
            returnUntil = 0;
            return GuardAction.Hold;
        }
        return GuardAction.Patrol;
    }
    internal bool Busy => order != null || tactical != null;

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
        !Busy && !IsRoomBlocked(goal) && Now >= retryAt && Actor.CurrentHull?.Submarine == goal.Submarine &&
        !Actor.LockHands && Linked(Actor,caller.Actor);

    private static bool Linked(Character a, Character b)
    {
        if (a.CurrentHull == null || b.CurrentHull == null || a.Submarine != b.Submarine ||
            a.Removed || b.Removed || a.IsIncapacitated || b.IsIncapacitated ||
            !GuardSystem.IsManagedTeam(a) || !GuardSystem.IsManagedTeam(b) || !GuardSystem.SameSquad(a,b)) return false;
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
        if (tactical != null)
        {
            tactical = null;
            Destination = null;
            lastResult = reason;
            // A cached directive can span many simulation ticks. Do not reissue it on every tick.
            retryAt = Now + (reason == "blocked" ? 3 : .75);
        }
        if (order is not { } job) return;
        // A disconnected peer will independently time out its last message.
        StationDuty peer = job.Owner == this ? job.Other : job.Owner;
        Finish(job,reason);
        if (peer.order == job && Linked(Actor,peer.Actor)) peer.Finish(job,reason);
    }

    internal void WriteCommandFeatures(HunterPatrol.Map map, int sectorHome, int eliteHere, int targetIdx,
        bool clueKnown, bool clueConfirmed, double now, Span<double> local)
    {
        GuardSystem.QueryOrdinarySquad(this, map, sectorHome, targetIdx, now,
            out int idleCount, out int bestGoalHops, out int bestHomeHops, out bool anyAlert,
            out bool hasSniper, out double squadLowAmmo);
        int eliteHomeHops = eliteHere == sectorHome ? 0 : (map.Distance[sectorHome, eliteHere] > 0 ? map.Distance[sectorHome, eliteHere] : 4);
        Hull targetRoom = map.Rooms[targetIdx];
        GuardCombatTactics.RoomHazard(targetRoom, out double water, out double fire, out double breach);
        local[0] = idleCount > 0 ? 1 : 0;
        local[1] = Math.Min(1, idleCount / 4d);
        local[2] = bestGoalHops == 0 ? 1 : (bestGoalHops < 99 ? 1d / bestGoalHops : 0);
        local[3] = bestHomeHops < 99 ? 1d / (1 + bestHomeHops) : 0;
        local[4] = clueKnown ? 1 : 0;
        local[5] = clueConfirmed ? 1 : 0;
        local[6] = Math.Min(1, eliteHomeHops / 4d);
        local[7] = anyAlert ? 1 : 0;
        local[8] = hasSniper ? 1 : 0;
        local[9] = Math.Max(Math.Max(water, fire), breach);
        local[10] = squadLowAmmo;
        local[11] = GuardSystem.CombatHeat(targetRoom, now);
    }

    private bool CanReachOrder(Hull goal) => GuardSystem.SparringMode ||
        GuardSystem.WithinAlertZone(Actor, goal.WorldPosition, goal) &&
        (GuardHandoff.CheckPoint(goal) is not { } point || GuardSystem.WithinAlertZone(Actor, point.WorldPosition, goal));

    private void ApplyDirective(int directive, Hull? clueRoom, Vector2 clueWorld, Hull? eliteGoal, double now)
    {
        if (Role != StationRole.Outpost || directive is < 0 or > 3) return;
        var idle = GuardSystem.CollectIdleOrdinaries(this);
        if (idle.Count == 0) return;
        if (directive == 0)
        {
            StationDuty? best = null;
            float closest = float.MaxValue;
            foreach (var peer in idle)
            {
                if (peer.Actor.CurrentHull is not { } room || room == home || room.Submarine != home.Submarine ||
                    !GuardSystem.WithinAlertZone(peer.Actor, clueWorld, clueRoom) ||
                    peer.IsRoomBlocked(home) || !peer.CanReachOrder(home)) continue;
                float d = Vector2.DistanceSquared(room.WorldPosition, home.WorldPosition);
                if (d < closest) { closest = d; best = peer; }
            }
            if (best == null) return;
            best.AssignTactical(this, home, null, 0, now + 9.0 + (best.Actor.ID % 7) * 0.35);
            GuardSystem.Counters(Actor).CmdHold++;
            return;
        }
        Hull? target = clueRoom;
        if (target == null && directive == 1)
            target = HunterPatrol.NextRoundRoom(home, eliteGoal ?? home, probeHistory) ?? eliteGoal;
        else target ??= eliteGoal;
        if (target == null || target.Removed || target.Submarine != home.Submarine) return;
        int limit = GuardSystem.SparringMode ? (directive >= 2 ? 2 : 1) :
            GuardCombatPolicy.DirectiveDispatchLimit(directive, GuardSystem.CountLocalPlayers(target.Submarine, target.WorldPosition));
        int sent = 0;
        for (int pass = 0; pass < limit; pass++)
        {
            StationDuty? best = null;
            Hull? bestGoal = null, bestWatch = null;
            float closest = float.MaxValue;
            foreach (var peer in idle)
            {
                if (!peer.IsIdleOrdinary || peer.Actor.CurrentHull is not { } room || room.Submarine != target.Submarine) continue;
                if (!GuardSystem.WithinAlertZone(peer.Actor, clueWorld, clueRoom) ||
                    !GuardSystem.WithinAlertZone(peer.Actor, target.WorldPosition, target, Actor.CurrentHull)) continue;
                if (directive != 3 && room == target) continue;
                float d = Vector2.DistanceSquared(room.WorldPosition, target.WorldPosition);
                if (directive == 1 && GuardSystem.IsSniper(peer.Actor)) d += 1e10f;
                if (directive == 3 && GuardSystem.IsSniper(peer.Actor)) d -= 1e10f;
                if (d >= closest) continue;
                Hull goal = peer.ResolveGoal(target, directive, out var watch);
                if (goal == target && GuardSystem.IsHotspotSaturated(peer.Actor, target)) continue;
                if (room != goal && peer.IsRoomBlocked(goal) || !peer.CanReachOrder(goal)) continue;
                closest = d;
                best = peer;
                bestGoal = goal;
                bestWatch = watch;
            }
            if (best == null || bestGoal == null) break;
            best.AssignTactical(this, bestGoal, bestWatch, directive, now + 9.0 + (best.Actor.ID % 7) * 0.35);
            sent++;
        }
        if (sent > 0)
        {
            if (directive == 1)
            {
                probeHistory[target] = now;
                GuardSystem.Counters(Actor).CmdPush += sent;
            }
            else if (directive == 2) GuardSystem.Counters(Actor).CmdConverge += sent;
            else GuardSystem.Counters(Actor).CmdOverwatch += sent;
        }
    }

    private Hull ResolveGoal(Hull goal, int directive, out Hull? watch)
    {
        watch = null;
        if (directive >= 2 && GuardSystem.IsSniper(Actor))
        {
            var perch = HunterPatrol.Overwatch(Actor, goal);
            if (perch != goal || directive == 3)
            {
                watch = goal;
                goal = perch != goal ? perch : HunterPatrol.DryChoke(Actor, goal, home);
            }
        }
        else if (directive == 3)
        {
            var choke = HunterPatrol.DryChoke(Actor, goal, home);
            goal = GuardSystem.IsHotspotSaturated(Actor, choke) ? home : choke;
        }
        return goal;
    }

    private void AssignTactical(StationDuty owner, Hull goal, Hull? watch, int directive, double until)
    {
        if (watch != null) GuardSystem.Counters(Actor).SniperOverwatch++;
        tactical = new(owner, goal, directive, until, watch);
        cachedRoom = null;
        accepted++;
        owner.accepted++;
        if (Actor.CurrentHull is { } here)
            GuardSystem.ReportPatrol(Actor, here, goal, Now);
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

    internal GuardAction? Step(GuardObservation obs, GuardAction rule, GuardPlace clue, bool urgent,
        bool neuralSector = false, int directive = -1, Hull? neuralGoal = null)
    {
        Destination = null;
        var here = Actor.CurrentHull;
        double now = Now;
        bool fresh = obs.Cue != CueKind.None && obs.CueAge < 4;
        if (fresh || obs.Contact != 0 || urgent) lastEvidence = now;
        if (fresh && order is { Quiet: true } quiet)
        {
            // Keep the relief at the post while the commander recalls a covered patrol.
            if (quiet.Relief && quiet.Covered && quiet.Owner.order == quiet.Other.order && Linked(quiet.Owner.Actor,quiet.Other.Actor))
            {
                if (quiet.ReturnReason == null) quiet.ReturnToPost("cue", now);
            }
            else Cancel("cue");
        }
        if (!fresh) lastReport = null;
        if (urgent || here == null || Actor.LockHands || !GuardSystem.IsManagedTeam(Actor) || here.Submarine != home.Submarine)
        {
            Cancel("interrupted");
            return null;
        }
        if (Role == StationRole.Ordinary)
        {
            Hull? ordGoal = tactical?.Goal ?? order?.Goal;
            if (now >= nextPatrolReport || here != lastPatrolRoom || ordGoal != lastPatrolGoal)
            {
                nextPatrolReport = now + 1.25;
                lastPatrolRoom = here;
                lastPatrolGoal = ordGoal;
                GuardSystem.ReportPatrol(Actor, here, ordGoal, now);
            }
        }
        if (obs.Contact != 0)
        {
            if (tactical != null) Cancel("contact");
            if (Role == StationRole.Outpost && neuralSector)
            {
                if (order != null) Cancel("neural");
                if (now >= nextCombatCommand && clue.Sub == home.Submarine &&
                    Hull.FindHull(clue.World, here) is { } contactHull)
                {
                    nextCombatCommand = now + 1.5;
                    ApplyDirective(2, contactHull, clue.World, neuralGoal, now);
                }
                return null;
            }
            if (sweep && order is { Quiet:true, Covered:true } active && here != home &&
                active.Other.order == active && Linked(Actor,active.Other.Actor) && now < active.Until)
            {
                active.LastOwner = now;
                if (active.ReturnReason == null) active.ReturnToPost("contact", now);
            }
            else Cancel("contact");
            return null;
        }
        if (rule == GuardAction.Listen) return null;
        if (Role == StationRole.Ordinary && tactical is { } tac)
        {
            if (tac.Goal.Removed || tac.Watch is { Removed: true } || tac.Goal.Submarine != here.Submarine || now >= tac.Until ||
                !Linked(Actor, tac.Owner.Actor))
            {
                Cancel(now >= tac.Until ? "expired" : "lost");
                return null;
            }
            if (here == tac.Goal)
            {
                // Stay assigned while covering the reported room, including when already in position.
                if (tac.Watch != null) return GuardAction.Hold;
                checkedRooms++;
                Cancel("checked");
                return tac.Directive == 0 ? GuardAction.Hold : GuardAction.Search;
            }
            return Go(tac.Goal);
        }
        if (Role == StationRole.Outpost && neuralSector)
        {
            if (order != null) Cancel("neural");
            if (directive >= 0)
            {
                Hull? clueHull = fresh && clue.Sub == home.Submarine ? Hull.FindHull(clue.World, here) : null;
                // Only dispatch wartime Converge/Overwatch overrides when an actual threat clue exists (or in sparring arena).
                // In peaceful idle patrol, let squadmates disperse naturally via their own G1 + radio anti-stacking memory.
                if (clueHull != null || GuardSystem.SparringMode)
                {
                    int effective = directive == 0 && clueHull != null && GuardSystem.IsBloodRushActive(Actor) ? 2 : directive;
                    ApplyDirective(effective, clueHull, clue.World, neuralGoal, now);
                }
            }
            return null;
        }
        if (order == null && Role == StationRole.Outpost && fresh && clue.Sub == home.Submarine &&
            Hull.FindHull(clue.World,here) is { } room && room != home)
        {
            Offer(room);
            if (order == null) return here == home ? GuardAction.Hold : Go(home);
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
        $" interrupted={failures} result={lastResult} order={(order is { } job ? (job.Quiet ? "round" : job.Relief ? "relief" : "check") : "none")}" +
        $" stationHome={home.ID} stationDest={Destination?.ID ?? 0} returning={order?.ReturnReason ?? "none"}" +
        $" timeBids={(timeBids ? 1 : 0)} timedChecks={timedChecks} timedReliefs={timedReliefs} cadence={cadence} sweep={(sweep ? 1 : 0)} squadSteps={(squadSteps ? 1 : 0)} routeReports={routeReports} rounds={roundsIssued} roundsDone={roundsDone} matchedSteps={matchedSteps} roundResult={roundResult} roundGoal={(order is { Quiet:true } jobRound ? jobRound.Goal.ID : 0)}";
}
