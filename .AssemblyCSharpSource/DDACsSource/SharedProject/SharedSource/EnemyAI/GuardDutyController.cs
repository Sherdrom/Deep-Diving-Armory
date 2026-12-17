namespace DDA.EnemyAI;

// Per-guard experimental assignment. Navigation uses the boat's authored path nodes.
internal sealed class GuardDutyController(Character actor, bool hunter, DutyAction[] table, PatrolStyle style = PatrolStyle.Original,
    HandoffPolicy? handoff = null)
{
    internal readonly GuardHandoff? Relay = handoff == null ? null : new(actor, hunter, handoff);
    internal readonly HunterPatrol? Route = style != PatrolStyle.Original && (hunter || style == PatrolStyle.Learned)
        ? new(actor, style, sector: !hunter) : null;
    private readonly Hull? home = actor.CurrentHull;
    internal readonly GuardPlace Post = GuardPlace.At(actor.Submarine, actor.WorldPosition);
    private readonly Dictionary<Hull, double> visited = new();
    private Hull? destination;
    private double destinationSince, nextCheck = GuardSystem.SparringMode ? 0 : (actor.ID * 13 % 11) * 0.22, coveredUntil = -1;
    private GuardAction current;
    private CueKind oldCue;
    private int key = -1, decisions;
    private DutyAction selected;
    internal bool HomeContains(Character ally) => home != null && ally.CurrentHull == home;
    internal void SeeCover(double time) => coveredUntil = time + 3;
    internal Vector2 Destination => Relay is { Inspecting: true } relay ? relay.Destination :
        Route?.Goal ?? destination?.WorldPosition ?? actor.WorldPosition;

    internal void ResetNeural()
    {
        if (style != PatrolStyle.Learned || Route == null) return;
        Route.ResetNeural();
        nextCheck = 0;
        destination = null;
        current = GuardAction.Guard;
    }

    internal GuardAction Decide(GuardObservation o, GuardAction rule, GuardPlace clue, int losses, StationDuty? station = null)
    {
        // New contact and native awareness/weapon timers always have priority.
        if (Route?.Brain != null && actor.IsIncapacitated)
        {
            nextCheck = 0;
            return rule;
        }
        if (o.Contact != 0 || rule == GuardAction.Listen || actor.CurrentHull == null || home == null)
        {
            nextCheck = 0;
            if (o.Contact == 0 && rule == GuardAction.Listen && current == GuardAction.Patrol &&
                Relay?.Inspecting != true && Route?.HearWhileMoving(destination, o.CueDuration) == true)
                return current;
            return rule;
        }
        if (Relay?.Decide(actor.CurrentHull, home) is { } assignment)
        {
            nextCheck = 0;
            return assignment;
        }
        if (o.Time < nextCheck && oldCue == o.Cue &&
            (current == GuardAction.Guard ? (o.Cue == CueKind.None || o.CueAge >= 4) :
                (current != GuardAction.Patrol || (Route?.Brain != null
                    ? Route.MayThrottle(destination, GameMain.GameSession.RoundDuration)
                    : destination != actor.CurrentHull)))) return current;
        // Offset quiet updates by actor and tier (N8-N9 fast, N6-N7 moderate, N3-N5 slow).
        double baseCadence = Route?.Brain == null ? 0.25 : GuardCombatPolicy.DecisionCadence(GuardSystem.TierOf(actor));
        nextCheck = o.Time + baseCadence + actor.ID % 7 / 60d;
        oldCue = o.Cue;
        var room = actor.CurrentHull;
        visited[room] = o.Time;
        bool fresh = o.Cue != CueKind.None && o.CueAge < 4;
        var clueHull = fresh ? Hull.FindHull(clue.World, room) : null;
        var observation = new DutyObservation(hunter, fresh, clueHull == home, room == home,
            coveredUntil >= o.Time, losses >= 2 && o.SameDoorway, o.Cue == CueKind.Report, clueHull == room);
        key = observation.Key & (table.Length - 1);
        selected = table[key];
        decisions++;
        if (!hunter && room.Submarine != home.Submarine) return current = GuardAction.Return;
        bool sectorNeural = !hunter && Route?.Brain != null;
        if (!sectorNeural && selected == DutyAction.Anchor && !(hunter && !fresh)) return current = room == home ? GuardAction.Hold : GuardAction.Return;
        int graphClue = Route?.ClueIndex(clueHull) ?? -1;
        if (graphClue < 0 && selected == DutyAction.Follow && fresh && (hunter || clue.Sub == home.Submarine))
            return current = o.AtCue ? GuardAction.Search : GuardAction.Investigate;
        if (Route is { CanPlan: true })
        {
            if (Route.Brain?.Final != true && Route.Survey(GameMain.GameSession.RoundDuration)) return current = GuardAction.Search;
            destination = Route.Choose(GameMain.GameSession.RoundDuration, graphClue, o, station);
            return current = destination == null ? GuardAction.Search : GuardAction.Patrol;
        }
        if (destination == null || destination == room || destination.Removed || destination.Submarine != room.Submarine || o.Time - destinationSince > 5)
        {
            // Mark a timed-out transition as attempted so another reachable neighbor can be tried.
            if (destination != null) visited[destination] = o.Time;
            Hull? next = null;
            double oldest = double.PositiveInfinity;
            foreach (var wp in WayPoint.WayPointList)
            {
                if (wp.CurrentHull != room || wp.SpawnType != SpawnType.Path || wp.IsDisabled) continue;
                foreach (var link in wp.linkedTo)
                {
                    if (link is not WayPoint { CurrentHull: { } h } target || target.SpawnType != SpawnType.Path ||
                        target.IsDisabled || h == room || h.Removed || h.Submarine != room.Submarine) continue;
                    double time = visited.GetValueOrDefault(h, -1);
                    if (next == null || time < oldest || (time == oldest && h.ID < next.ID)) { next = h; oldest = time; }
                }
            }
            destination = next;
            destinationSince = o.Time;
        }
        return current = destination == null ? GuardAction.Search : GuardAction.Patrol;
    }
    internal string Describe() =>
        $"DDADUTY role={(hunter ? "hunter" : "outpost")} key={key} choice={selected} decisions={decisions} post={home?.ID ?? 0} dest={destination?.ID ?? 0}{Route?.Describe()}{Relay?.Describe()}";
}
