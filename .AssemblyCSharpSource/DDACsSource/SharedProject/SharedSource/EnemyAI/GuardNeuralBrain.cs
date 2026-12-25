namespace DDA.EnemyAI;

// Owned exclusively by one learned patrol. The map is shared, the recurrent state never is.
internal sealed class GuardNeuralBrain
{
    private readonly Character actor;
    private readonly HunterPatrol.Map map;
    private readonly GuardNeuralModel model;
    private readonly GuardNeuralModel.Scratch state = new();
    private readonly int sectorHome, sectorRadius;
    private readonly GuardPlace post;
    private readonly GuardCombatPolicy.AlertScope scope;
    private readonly bool[] legal, sectorLegal;
    private readonly double[] retryAfter;
    private readonly int[] queue, hops;
    private readonly HashSet<ushort> attempted = new();
    private int task = -1;
    private double startedAt, enteredAt = -1, lastGap, lastTime = -1, interactionAt = -1;
    private Vector2 stuckAnchor;
    private double stuckSince = -1, doorNudgeAt;
    private bool? pathOpen;

    internal WayPoint? Point { get; private set; }
    internal bool Issued { get; private set; }
    internal bool Started { get; private set; }
    internal bool Replan { get; private set; }
    internal bool Final => enteredAt >= 0;
    internal bool Blocked => pathOpen == false;
    internal bool Reserve { get; private set; }
    internal bool Run { get; private set; }
    internal int Directive { get; private set; } = -1;
    internal bool IsSector => sectorHome >= 0;

    internal GuardNeuralBrain(Character actor, HunterPatrol.Map map, GuardNeuralModel model,
        GuardPlace post, int sectorHome, int sectorRadius)
    {
        this.actor = actor;
        this.map = map;
        this.model = model;
        this.sectorHome = sectorHome;
        this.post = post;
        scope = GuardSystem.ScopeOf(actor);
        this.sectorRadius = GuardSystem.SparringMode ? sectorRadius
            : GuardCombatPolicy.AdaptiveSectorRadius(map.Rooms.Length, sectorRadius);
        state.Reserve(map.Rooms.Length);
        legal = new bool[map.Rooms.Length];
        sectorLegal = new bool[map.Rooms.Length];
        retryAfter = new double[map.Rooms.Length];
        queue = new int[map.Points.Value.Nodes.Length];
        hops = new int[queue.Length];
    }

    internal void Cancel()
    {
        task = -1;
        Point = null;
        enteredAt = -1;
        Started = Issued = Run = Reserve = false;
        Directive = -1;
        pathOpen = null;
        stuckSince = -1;
        attempted.Clear();
    }

    internal bool Observe(int here, int destination, double now, bool moved, StationDuty? station)
    {
        Started = false;
        Replan |= moved;
        if (task < 0) return false;
        var target = map.Rooms[task];
        if (task != destination || retryAfter[task] > now || station?.IsRoomBlocked(target) == true ||
            !Valid(Point ?? map.Goals[task], target) || !CanKeepPoint(task, Point ?? map.Goals[task]) ||
            Point != null && (!Interior(Point, target) || !HasLiveLink(Point)) || actor.IsIncapacitated)
        {
            Cancel();
            return false;
        }
        if (here == task)
        {
            if (!Final)
            {
                if (Issued) GuardSystem.Counters(actor).ReachedRoom++;
                enteredAt = now;
            }
            if (Issued)
            {
                var goalPoint = Point ?? map.Goals[task];
                if (Gap(goalPoint) <= 70)
                {
                    if (Point != null) GuardSystem.Counters(actor).ReachedPoint++;
                }
                else if (now - enteredAt < 2) return true;
            }
        }
        else if (!Final && map.Distance[here, task] is >= 1 and <= 6)
        {
            if (Issued)
            {
                if (stuckSince < 0 || Vector2.DistanceSquared(actor.Position, stuckAnchor) >= 30f * 30f ||
                    GuardSystem.BreachingTo(actor,target))
                {
                    stuckAnchor = actor.Position;
                    stuckSince = now;
                }
                else
                {
                    double stalled = now - stuckSince;
                    if (stalled >= 1.5 && now >= doorNudgeAt)
                    {
                        doorNudgeAt = now + 1.5;
                        GuardCombatTactics.TryOpenBlockingDoor(actor, map.Rooms[here], target);
                    }
                    if (now - stuckSince >= 2.5)
                    {
                        retryAfter[task] = now + 20.0;
                        station?.BlockRoom(target, retryAfter[task]);
                        GuardController.ResetStalledPath(actor);
                        GuardSystem.Counters(actor).BlockedReplans++;
                        Cancel();
                        Replan = true;
                        return false;
                    }
                }
            }
            return true;
        }
        Cancel();
        return false;
    }

    private double Gap(WayPoint point)
    {
        var d = point.WorldPosition - actor.WorldPosition;
        return Math.Sqrt((double)d.X * d.X + (double)d.Y * d.Y);
    }

    private bool Valid(WayPoint w, Hull h) => !h.Removed && h.Submarine == actor.Submarine &&
        !w.Removed && !w.IsDisabled && w.SpawnType == SpawnType.Path && w.CurrentHull == h &&
        float.IsFinite(w.WorldPosition.X) && float.IsFinite(w.WorldPosition.Y);

    private bool HasLiveLink(WayPoint point)
    {
        foreach (var entity in point.linkedTo)
            if (entity is WayPoint { CurrentHull: { } room } next && next != point && Valid(next, room))
                return true;
        return false;
    }

    private static bool Interior(WayPoint w, Hull h) => w.Ladders == null && w.Stairs == null && w.ConnectedGap == null &&
        Math.Abs((double)w.WorldPosition.X - h.WorldPosition.X) * 2 <= h.Rect.Width &&
        Math.Abs((double)w.WorldPosition.Y - h.WorldPosition.Y) * 2 <= h.Rect.Height;

    private int HopsBetween(int a, int b)
    {
        if (a == b) return 0;
        int d = map.Distance[a, b];
        return d > 0 ? d : 99;
    }

    private bool CanKeepPoint(int index, WayPoint point) =>
        sectorHome < 0 || GuardSystem.SparringMode ||
        GuardCombatPolicy.WithinPatrolSector(false, scope, sectorRadius, HopsBetween(sectorHome, index),
            Vector2.DistanceSquared(post.World, point.WorldPosition), false, false);

    internal int Choose(int here, int destination, PatrolRoute visits, double now, double deadline,
        int clue, GuardObservation observation, StationDuty? station = null, bool expandedSearch = false)
    {
        Replan = false;
        bool hotspotSaturated = clue >= 0 && GuardSystem.IsHotspotSaturated(actor, map.Rooms[clue]);
        bool keep = task >= 0 && task == destination && now < deadline && !(hotspotSaturated && task == clue) &&
            retryAfter[task] <= now && station?.IsRoomBlocked(map.Rooms[task]) != true &&
            CanKeepPoint(task, Point ?? map.Goals[task]);
        bool confirmedClue = clue >= 0 && (observation.Cue is CueKind.Report or CueKind.LastSeen ||
            observation.CueDuration - observation.CueAge >= 0.15);
        int count = 0;
        bool anySectorLegal = false;
        double gap = 0;
        bool freshClaim = false;
        for (int i = 0; i < map.Rooms.Length; i++)
        {
            var room = map.Rooms[i];
            int distance = map.Distance[here, i];
            bool candidate = distance is >= 1 and <= 6 && map.Links[i].Length > 0;
            if (candidate) count++;
            bool ok = candidate && !(hotspotSaturated && i == clue) && !(keep && (Final || i == task)) && Valid(map.Goals[i], room) &&
                retryAfter[i] <= now && station?.IsRoomBlocked(room) != true;
            legal[i] = ok;
            if (sectorHome >= 0)
            {
                sectorLegal[i] = ok &&
                    GuardCombatPolicy.WithinPatrolSector(GuardSystem.SparringMode, scope,
                        sectorRadius, HopsBetween(sectorHome, i), Vector2.DistanceSquared(post.World, map.Goals[i].WorldPosition),
                        expandedSearch, i == clue && confirmedClue);
                if (sectorLegal[i]) anySectorLegal = true;
            }
            var x = state.Node(i);
            visits.WriteVisits(i, now, x);
            if ((distance > 0 || i == here) && x[5] == 1 && x[4] < 1) freshClaim = true;
            x[6] = distance > 0 ? 1d / distance : 0;
            x[7] = Math.Min(1, map.Links[i].Length / 5d);
            x[8] = i == here ? 1 : 0;
            x[9] = keep && i == task ? 1 : 0;
            x[10] = i == clue ? 1 : 0;
            x[11] = Math.Clamp(room.Rect.Width / 2000d, 0, 1);
            x[12] = Math.Clamp(room.Rect.Height / 500d, 0, 1);
            double d = Gap(keep && i == task && Point != null ? Point : map.Goals[i]);
            if (keep && i == task) gap = d;
            x[13] = Math.Min(1, d / 1500);
            GuardCombatTactics.RoomHazard(room, out double water, out double fire, out double breach);
            x[14] = water;
            x[15] = fire;
            x[16] = breach;
            x[17] = GuardSystem.CombatHeat(room, now);
        }
        var scene = state.Scene;
        scene[0] = keep ? 1 : 0;
        scene[1] = keep ? Math.Clamp((deadline - now) / 6, 0, 1) : 0;
        scene[2] = keep ? Math.Clamp((now - startedAt) / 6, 0, 1) : 0;
        scene[3] = keep ? state.Node(task)[13] : 0;
        scene[4] = keep ? 1 : 0;
        scene[5] = keep ? Math.Clamp((lastGap - gap) / 375, -1, 1) : 0;
        scene[6] = keep && Issued && pathOpen.HasValue ? 1 : 0;
        scene[7] = keep && Issued && Blocked ? 1 : 0;
        scene[8] = keep && Final ? 1 : 0;
        scene[9] = lastTime < 0 ? 0 : Math.Clamp(now - lastTime, 0, 1);
        scene[10] = clue >= 0 ? 1 : 0;
        scene[11] = clue >= 0 ? Math.Clamp(observation.CueAge / 4, 0, 1) : 0;
        scene[12] = clue >= 0 ? Math.Clamp(observation.CueDuration, 0, 1) : 0;
        scene[13] = confirmedClue ? 1 : 0;
        scene[14] = clue >= 0 && observation.AnotherGuardResponding ? 1 : 0;
        scene[15] = keep && Issued ? 1 : 0;

        var extra = state.Extra;
        bool health = actor.CharacterHealth != null;
        double vitality = health ? actor.Vitality : double.NaN;
        double max = health ? actor.MaxVitality : double.NaN;
        double oxygen = health ? actor.Oxygen : double.NaN;
        bool known = double.IsFinite(vitality) && double.IsFinite(max) && max > 0;
        extra[0] = known ? Math.Clamp(vitality / max, 0, 1) : 0;
        extra[1] = known ? 1 : 0;
        extra[2] = double.IsFinite(oxygen) ? Math.Clamp(oxygen / 100, 0, 1) : 0;
        extra[3] = double.IsFinite(oxygen) ? 1 : 0;
        extra[4] = Math.Min(1, count / 64d);
        extra[5] = freshClaim ? 1 : 0;
        extra[6] = GuardCombatTactics.AmmoRatio(actor);
        var tactRole = GuardSystem.RoleOf(actor);
        extra[7] = tactRole == GuardTacticalRole.Sniper ? 1 : 0;
        extra[8] = tactRole == GuardTacticalRole.Heavy ? 1 : 0;
        extra[9] = tactRole == GuardTacticalRole.Grenadier ? 1 : 0;
        extra[10] = tactRole == GuardTacticalRole.Medic ? 1 : 0;
        extra[11] = tactRole == GuardTacticalRole.Assault ? 1 : 0;
        extra[12] = GuardCombatTactics.IsWaterSafe(actor) ? 1 : 0;

        model.Forward(state, map.Links);
        GuardSystem.Counters(actor).Inferences++;
        lastTime = now;
        var activeMask = sectorHome >= 0 && GuardCombatPolicy.UseSectorMask(GuardSystem.SparringMode, anySectorLegal)
            ? sectorLegal : legal;
        int tier = GuardSystem.TierOf(actor);
        int chosen = PatrolRoute.Select(state.Scores, activeMask, retryAfter, keep ? task : -1, now,
            GuardCombatPolicy.DecisionTemperature(tier), actor.ID, visits, clue < 0 ? 1.0 : 0.0);
        if (clue >= 0 && !keep && GuardSystem.IsSniper(actor))
        {
            int perch = HunterPatrol.OverwatchIndex(map, here, clue, activeMask, retryAfter, now);
            if (perch >= 0)
            {
                if (perch == here) { Cancel(); return -1; }
                chosen = perch;
                GuardSystem.Counters(actor).SniperOverwatch++;
            }
        }
        if (chosen < 0) { Cancel(); return -1; }
        if (!keep || chosen != task)
        {
            Cancel();
            task = chosen;
            startedAt = now;
            Started = true;
            Point = ChoosePoint(map.Rooms[chosen]);
            if (Point != null) GuardSystem.Counters(actor).SpatialPicks++;
            gap = Gap(Point ?? map.Goals[chosen]);
        }
        lastGap = gap;
        var node = state.Node(task);
        Reserve = model.Score(1, state, task, [node[0], node[2], node[3], node[4], node[5], node[6],
            scene[13], scene[14]]) > 0;
        Run = known && extra[3] == 1 && model.Score(2, state, task, [extra[0], 1, extra[2], 1,
            node[13], node[6], scene[7], scene[13]]) > 0;
        if (sectorHome >= 0 && model.HasCommand && station is { Role: StationRole.Outpost })
        {
            Span<double> cmdLocal = stackalloc double[12];
            int targetIdx = clue >= 0 ? clue : task;
            station.WriteCommandFeatures(map, sectorHome, here, targetIdx, clue >= 0, confirmedClue, now, cmdLocal);
            Directive = model.Command(state, task, cmdLocal);
            GuardSystem.Counters(actor).CommandCalls++;
        }
        else Directive = -1;
        return task;
    }

    // Reuse G2 interaction head (slot 3, patrol-modules/1 8-dim schema) for non-emergency tactical door seals.
    internal bool ShouldCloseDoor(double dxNorm, double threatOrHazard, bool emergency, double progress)
    {
        if (emergency || task < 0) return true;
        var health = state.Extra;
        if (health[1] != 1 || health[3] != 1) return true;
        double score = model.Score(3, state, task, [health[0], 1, health[2], 1,
            Math.Clamp(dxNorm, 0, 1), Math.Clamp(threatOrHazard, 0, 1), 1, Math.Clamp(progress, -1, 1)]);
        return score > -0.25;
    }

    // Reuse G2 interaction head (slot 3, up=-1 distinguishes offensive breach from defensive door close).
    internal bool ShouldBreachDoor(double ammoRatio, double stuckOrPursuit, bool aggressivePursuit)
    {
        if (task < 0) return aggressivePursuit;
        var health = state.Extra;
        if (health[1] != 1 || health[3] != 1) return aggressivePursuit;
        double score = model.Score(3, state, task, [health[0], 1, health[2], 1,
            Math.Clamp(ammoRatio, 0, 1), Math.Clamp(stuckOrPursuit, 0, 1), -1, aggressivePursuit ? 1 : 0]);
        return score > -0.15;
    }

    internal ReadOnlySpan<double> HiddenState => state.Hidden;

    // Cache only authored topology. Live waypoints are checked on each walk.
    internal sealed class PointMap
    {
        internal readonly WayPoint[] Nodes;
        internal readonly int[][] Links;

        internal PointMap(WayPoint[] nodes)
        {
            Nodes = nodes.OrderBy(w => w.Position.X).ThenBy(w => w.Position.Y).ThenBy(w => w.ID).ToArray();
            var index = Nodes.Select((w, i) => (w, i)).ToDictionary(p => p.w, p => p.i);
            Links = Nodes.Select(w => w.linkedTo.OfType<WayPoint>().Where(t => t != w && index.ContainsKey(t))
                .Select(t => index[t]).Distinct().ToArray()).ToArray();
        }
    }

    private WayPoint? ChoosePoint(Hull target)
    {
        if (target.Rect.Width <= 0 || target.Rect.Height <= 0 || actor.CurrentHull is not { } here) return null;
        var topology = map.Points.Value;
        var nodes = topology.Nodes;
        int root = -1;
        double nearest = double.PositiveInfinity;
        for (int i = 0; i < nodes.Length; i++)
        {
            if (!Valid(nodes[i], here)) continue;
            double d = Gap(nodes[i]);
            if (d < nearest || d == nearest && root >= 0 && nodes[i].ID < nodes[root].ID)
            {
                root = i;
                nearest = d;
            }
        }
        if (root < 0) return null;
        Array.Fill(hops, -1);
        queue[0] = root;
        hops[root] = 0;
        int end = 1;
        for (int j = 0; j < end; j++)
        {
            int current = queue[j];
            foreach (int next in topology.Links[current])
            {
                var w = nodes[next];
                if (hops[next] >= 0 || w.CurrentHull is not { } h || !Valid(w, h)) continue;
                hops[next] = hops[current] + 1;
                queue[end++] = next;
            }
        }

        int count = 0;
        double best = double.NegativeInfinity;
        WayPoint? selected = null, previous = null;
        Span<double> local = stackalloc double[8];
        for (int i = 0; i < nodes.Length; i++)
        {
            var w = nodes[i];
            if (hops[i] < 0 || !Valid(w, target) || !Interior(w, target) || previous?.Position == w.Position ||
                !CanKeepPoint(task, w)) continue;
            int degree = 0;
            foreach (int next in topology.Links[i]) if (hops[next] >= 0) degree++;
            if (degree == 0) continue;
            if (++count > 64) return null;
            previous = w;
            double u = 2 * ((double)w.WorldPosition.X - target.WorldPosition.X) / target.Rect.Width;
            double v = 2 * ((double)w.WorldPosition.Y - target.WorldPosition.Y) / target.Rect.Height;
            local[0] = u;
            local[1] = v;
            local[2] = Math.Abs(u);
            local[3] = Math.Abs(v);
            local[4] = Math.Min(1, Gap(w) / 1500);
            local[5] = Math.Min(1, degree / 4d);
            local[6] = Math.Min(1, hops[i] / 24d);
            local[7] = 1 - Math.Max(Math.Abs(u), Math.Abs(v));
            double score = model.Score(0, state, task, local);
            if (score > best) { best = score; selected = w; }
        }
        return count > 1 ? selected : null;
    }

    internal void Interacted(ushort id)
    {
        interactionAt = Timing.TotalTime;
        if (task < 0) return;
        attempted.Add(id);
    }

    internal void AfterSeek(IndoorsSteeringManager steering, bool newPath, StationDuty? station)
    {
        if (task < 0) return;
        Issued = true;
        var path = steering.CurrentPath;
        // The engine can still expose the previous task's failed search after a new seek.
        if (newPath && path != null && !Final)
        {
            retryAfter[task] = path.Unreachable ? GameMain.GameSession.RoundDuration + 30 : 0;
            pathOpen = !path.Unreachable;
            if (path.Unreachable)
            {
                GuardSystem.Counters(actor).BlockedReplans++;
                station?.BlockRoom(map.Rooms[task], retryAfter[task]);
                Replan = true;
            }
        }
        if (path == null || path.Finished && !path.Unreachable) pathOpen = null;

        // Native interactions (including unsuccessful attempts) always have first refusal.
        if (Final || interactionAt == Timing.TotalTime || state.Node(task)[9] != 1 ||
            state.Scene[15] != 1 || state.Scene[6] != 1 || state.Scene[7] != 0 ||
            actor.IsClimbing || !actor.CanClimb || actor.BothHandsDisabled || actor.SelectedItem != null ||
            actor.SelectedSecondaryItem != null || actor.SelectedCharacter != null ||
            actor.AnimController == null || actor.AnimController.InWater ||
            path is not { Unreachable: false, Finished: false } || path.Nodes.Count < 2 ||
            path.CurrentNode is not { } a || path.NextNode is not { } b ||
            actor.CurrentHull is not { } here || b.CurrentHull is not { } next ||
            !Valid(path.Nodes[^1], map.Rooms[task]) || !Valid(a, here) || !Valid(b, next) || !a.linkedTo.Contains(b) ||
            a.ConnectedGap != null || b.ConnectedGap != null || a.Ladders is not { } ladder ||
            b.Ladders != ladder || steering.GetCurrentLadder() != ladder || steering.GetNextLadder() != ladder ||
            ladder.Item is not { Removed: false } item || item.Submarine != actor.Submarine ||
            item.ParentInventory != null || item.Condition <= 0 || attempted.Contains(item.ID)) return;
        double dx = Math.Abs((double)actor.WorldPosition.X - item.WorldPosition.X);
        double dy = (double)b.WorldPosition.Y - a.WorldPosition.Y;
        if (!double.IsFinite(dx) || dx > 50 || Math.Abs(dy) < 50 || Math.Abs(a.WorldPosition.X - b.WorldPosition.X) > 20 ||
            Math.Abs(a.WorldPosition.Y - actor.WorldPosition.Y) > 100 ||
            (b.WorldPosition.Y - actor.WorldPosition.Y) * Math.Sign(dy) <= 0 ||
            !item.IsInteractable(actor) || !actor.CanInteractWith(item, checkLinked: false)) return;
        var health = state.Extra;
        if (health[1] == 1 && health[3] == 1 && model.Score(3, state, task,
            [health[0], 1, health[2], 1, dx / 200, Math.Min(1, Math.Abs(dy) / 400), dy > 0 ? 1 : 0,
             state.Scene[5]]) > 0)
        {
            attempted.Add(item.ID);
            item.TryInteract(actor, forceSelectKey: true);
        }
    }
}
