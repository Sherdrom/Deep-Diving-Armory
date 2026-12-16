using Barotrauma.Items.Components;

namespace DDA.EnemyAI;

// A remembered place moves with its submarine. It never follows an unseen character.
internal readonly record struct GuardPlace(Submarine? Sub, Vector2 Local)
{
    internal static GuardPlace At(Submarine? sub, Vector2 world) => new(sub, world - (sub?.WorldPosition ?? Vector2.Zero));
    internal Vector2 World => Local + (Sub?.WorldPosition ?? Vector2.Zero);
}

internal sealed class GuardController
{
    private readonly Character guard;
    private readonly HumanAIController ai;
    private GuardPlace post;
    internal readonly GuardPolicy Policy;
    internal double Clock => now;
    internal GuardObstacleFire? Breach { get; private set; }
    internal void EnableBreach(bool enable)
    {
        Breach?.Cancel();
        Breach = enable ? new(guard,ai,Policy.Tier) : null;
    }
    internal GuardAction Action { get; private set; }
    internal Character? Visible { get; private set; }
    internal CueKind Cue { get; private set; }
    private GuardPlace clue, lastLoss;
    private double now, clueTime = double.NegativeInfinity, clueSince, scanAt, reportAt, actionSince;
    private float searchFacing;
    private ushort lastSeenId;
    private int contactNumber;
    private bool hasLoss, sameDoorway, anotherResponding;
    private AIObjectiveCombat? combat;
    private bool registered, environmentalEmergency;
    internal bool OwnsRegistered(AIObjectiveCombat objective) => registered && combat == objective;

    internal void ReleaseCombat()
    {
        environmentalEmergency = false;
        var old = combat;
        combat = null;
        if (old == null) return;
        bool wasRegistered = registered;
        registered = false;
        var manager = old.objectiveManager;
        if (wasRegistered) manager.Objectives.Remove(old);
        if (guard.Removed || guard.IsDead || GameMain.GameSession == null) return;
        if (wasRegistered)
        {
            if (!old.Abandon) old.Abandon = true;
            if (manager.CurrentObjective == old) manager.SortObjectives();
        }
        guard.ClearInput(InputType.Shoot);
    }

    private bool NeedsSafety()
    {
        if (guard.IsLowInOxygen) return true;
        var hull = guard.CurrentHull;
        if (hull != null && (hull.FireCount > 0 || hull.LethalPressure > 0 && !guard.IsProtectedFromPressure ||
            hull.linkedTo.Any(e => e is Hull neighbor && neighbor.FireCount > 0))) return true;
        if (!ai.NeedsDivingGear(hull,out bool suit)) return false;
        float air = AIObjectiveFindDivingGear.GetMinOxygen(guard);
        return suit ? !HumanAIController.HasDivingSuit(guard,air) : !HumanAIController.HasDivingGear(guard,air);
    }

    private void UpdateRegisteredCombat(AIObjectiveManager manager, GuardAction next)
    {
        bool hazard = Visible != null && NeedsSafety();
        if (Visible == null || next is not (GuardAction.Aim or GuardAction.Engage) || hazard)
        {
            ReleaseCombat();
            environmentalEmergency = hazard;
            return;
        }
        if (registered && combat is { Abandon: false, IsCompleted: false } && manager.Objectives.Contains(combat)) return;
        ReleaseCombat();
        combat = new AIObjectiveCombat(guard,Visible,AIObjectiveCombat.CombatMode.Offensive,manager);
        manager.AddObjective(combat);
        registered = true;
    }
    private readonly Queue<string> history = new();
    private readonly HashSet<string> knownFaces = new(StringComparer.Ordinal);
    private int projectiles;
    private readonly GuardRecording? recording;
    internal GuardTrial? Trial { get; set; }
    internal GuardDutyController? Duty { get; set; }
    internal StationDuty? Station { get; private set; }
    internal void AssignStation(StationDuty? station)
    {
        bool previous = GuardSystem.RegisterCombat(this);
        Station?.Cancel("reassigned");
        Station = station;
        if (previous != GuardSystem.RegisterCombat(this)) ReleaseCombat();
    }
    internal bool DutyDisabled { get; set; }
    private float lastMotion, thermalRange, scannerRange;
    private bool scannedBleeding;
    private Item? surveyWeapon;

    internal GuardController(Character guard, HumanAIController ai, int tier, GuardRecording? recording)
    {
        this.guard = guard;
        this.ai = ai;
        Policy = new GuardPolicy(tier);
        this.recording = recording;
        post = GuardPlace.At(guard.Submarine, guard.WorldPosition);
        clue = post;
    }

    private int radioIn, radioAccepted, seeks;
    private readonly HashSet<ushort> observed = new();
    private GuardPlace? acceptedPlace, seekPlace;
    private ushort patrolGoal;
    private int traceTicks;
    internal string SurveyTrace()
    {
        if (guard.Removed) return "";
        var p = guard.WorldPosition - (guard.Submarine?.WorldPosition ?? Vector2.Zero);
        var path = (ai.SteeringManager as IndoorsSteeringManager)?.CurrentPath;
        var status = path == null ? "none" : path.Unreachable ? "unreachable" : path.Finished ? "finished" : "open";
        ushort Room(GuardPlace? place) => place is { } entry ? Hull.FindHull(entry.World,guard.CurrentHull)?.ID ?? 0 : (ushort)0;
        int age = (int)Math.Round(Math.Min(60,now-clueTime)*60);
        return $" demand={traceTicks},{(int)MathF.Round(p.X)},{(int)MathF.Round(p.Y)},{Action},{Cue},{age}," +
            $"{(Cue == CueKind.None ? 0 : Room(clue))},{radioIn},{radioAccepted},{Room(acceptedPlace)}," +
            $"{Visible?.ID ?? 0},{string.Join(".",observed.OrderBy(x=>x))},{patrolGoal},{seeks},{Room(seekPlace)}," +
            $"{status},{path?.CurrentNode?.ID ?? 0},{path?.CurrentNode?.CurrentHull?.ID ?? 0}," +
            $"{path?.Nodes.LastOrDefault()?.CurrentHull?.ID ?? 0},{(Station?.Busy == true ? 1 : 0)}";
    }

    internal void Hear(CueKind kind, GuardPlace place)
    {
        if (kind == CueKind.Report) radioIn++;
        if (Visible != null) { return; }
        if (kind == CueKind.Footstep && Station?.ConfirmFriendlyStep(place) == true) return;
        // A new faint step cannot erase a recent sighting or gunshot.
        if (now - clueTime < 0.85 && kind < Cue) { return; }
        if (kind != Cue || now - clueTime > 0.85) { clueSince = now; }
        if (kind == CueKind.Report) { radioAccepted++; acceptedPlace = place; }
        Cue = kind;
        clue = place;
        clueTime = now;
        sameDoorway = hasLoss && Vector2.DistanceSquared(clue.World, lastLoss.World) < 220 * 220;
        if (kind is CueKind.Footstep or CueKind.Gunshot && Duty?.Relay?.CanOffer == true)
            GuardSystem.Report(guard, place);
    }

    internal void Fired()
    {
        Breach?.Fired();
        projectiles++;
        if (projectiles == 1 || now - lastLoggedShot > 1) { Record(now, "shot"); lastLoggedShot = now; }
    }
    private double lastLoggedShot = double.NegativeInfinity;

    internal bool Tick(AIObjectiveManager manager, float deltaTime)
    {
        now += deltaTime;
        // HumanAIController clears last frame's inputs before this decision. Only the same
        // held, powered scope may contribute the observation from our previous survey input.
        var previousAim = surveyWeapon ?? Breach?.AimedWeapon;
        surveyWeapon = null;
        if (Duty == null && Station?.Busy != true && Cue == CueKind.None && Visible == null) { post = GuardPlace.At(guard.Submarine, guard.WorldPosition); }
        // Check the tracked contact every tick, including ticks between wider scans.
        if (Visible != null && (!Visible.IsOnPlayerTeam || ai.IsFriendly(Visible) || !GuardSenses.CanSee(guard, Visible)))
        {
            sameDoorway = hasLoss && Vector2.DistanceSquared(lastLoss.World, clue.World) < 220 * 220;
            hasLoss = true;
            lastLoss = clue;
            Cue = CueKind.LastSeen;
            clueSince = clueTime = now;
            Visible = null;
            ReleaseCombat();
            guard.ClearInput(InputType.Shoot);
            Record(now, "lost");
        }
        if (now >= scanAt)
        {
            scanAt = now + 0.12 + guard.ID % 7 * 0.009;
            anotherResponding = false;
            Breach?.Heat.Prune(now);
            float best = float.MaxValue;
            Character? pendingContact = null;
            var scope = GuardOptics.HeldScope(guard, powered: true, previousAim);
            float helmetRange = GuardSenses.PrepareOptics(guard, Cue != CueKind.None && now - clueTime < 5.5);
            thermalRange = Math.Max(helmetRange,scope.Range);
            scannerRange = GuardSenses.ScannerRange(guard);
            var scanned = GuardOptics.ReadScanner(guard,scannerRange);
            scannedBleeding = scanned is { IsDead: false, Bleeding: > 0 };
            bool preferScanned = false;
            Character? heat = null;
            float nearestHeat = thermalRange * thermalRange;
            foreach (Character c in Character.CharacterList)
            {
                if (c == guard || c.Removed || !c.IsHuman) continue;
                if (c.IsIncapacitated)
                {
                    if (Breach != null && GuardSenses.CanSee(guard,c,includeIncapacitated:true))
                        Breach.Heat.Protect(c.ID,GuardPlace.At(c.Submarine,c.WorldPosition),now);
                    continue;
                }
                float distance = Vector2.DistanceSquared(guard.WorldPosition, c.WorldPosition);
                if (!GuardSenses.CanSee(guard, c))
                {
                    if (distance < nearestHeat && c.Enabled && !c.Params.HideInThermalGoggles &&
                        (distance < helmetRange * helmetRange || scope.Covers(guard,c.WorldPosition - guard.WorldPosition)))
                    {
                        heat = c;
                        nearestHeat = distance;
                    }
                    continue;
                }
                if (Breach != null && (ai.IsFriendly(c) || !c.IsOnPlayerTeam))
                    Breach.Heat.Protect(c.ID,GuardPlace.At(c.Submarine,c.WorldPosition),now);
                if (c.IsOnPlayerTeam && Visible == null)
                {
                    bool familiarDisguise = c.HideFace && c.Info != null && knownFaces.Contains(c.Info.DisplayName) &&
                        GameMain.NetworkMember?.ServerSettings.AllowDisguises != false && !c.IsKeyDown(InputType.Aim);
                    if (familiarDisguise) Breach?.Heat.Protect(c.ID,GuardPlace.At(c.Submarine,c.WorldPosition),now);
                    bool priority = scannedBleeding && c == scanned;
                    if ((priority || !preferScanned && distance < best) && !ai.IsFriendly(c) && !familiarDisguise)
                    {
                        preferScanned = priority;
                        pendingContact = c;
                        best = distance;
                    }
                }
                else if (GuardSystem.SameSquad(guard, c))
                {
                    if (Duty?.HomeContains(c) == true) { Duty.SeeCover(now); }
                    if (!c.HideFace && c.Info != null) { knownFaces.Add(c.Info.DisplayName); }
                    if (Policy.Tier >= 6 && Cue != CueKind.None && HeadingToClue(c)) { anotherResponding = true; }
                }
            }
            if (Visible == null && pendingContact != null)
            {
                Visible = pendingContact;
                if (lastSeenId != Visible.ID) { lastSeenId = Visible.ID; contactNumber++; }
                Record(now, $"saw {Visible.ID}");
            }
            else if (Visible == null && heat != null)
            {
                var place = GuardPlace.At(heat.Submarine, heat.WorldPosition);
                var cell = new Vector2(MathF.Round(place.Local.X / 280f), MathF.Round(place.Local.Y / 280f));
                Hear(CueKind.Thermal, new GuardPlace(place.Sub, cell * 280f));
            }
        }
        if (Visible != null)
        {
            clue = GuardPlace.At(Visible.Submarine, Visible.WorldPosition);
            Cue = CueKind.LastSeen;
            Breach?.Heat.SeeHostile(clue,now);
            clueTime = now;
            if (Trial != null)
            {
                Vector2 home = post.World - clue.World;
                lastMotion = home.LengthSquared() > 1
                    ? Vector2.Dot(Visible.AnimController.Collider.LinearVelocity, Vector2.Normalize(home)) / 2f : 0f;
            }
        }
        bool away = Vector2.DistanceSquared(guard.WorldPosition, post.World) > 140 * 140;
        bool atCue = Vector2.DistanceSquared(guard.WorldPosition, clue.World) < 110 * 110;
        traceTicks++;
        if (Visible != null) observed.Add(Visible.ID);
        var observation = new GuardObservation(now, Visible == null ? 0 : contactNumber, Cue, Math.Min(60, now - clueTime),
            atCue, away, anotherResponding, sameDoorway, Math.Min(60, now - clueSince));
        PatrolBridge.Sense(guard,observation); GuardAction next = Policy.Decide(observation);
        recording?.Add(observation, next);
        PatrolBridge.Context(guard,Cue,Visible!=null,Action,environmentalEmergency);
        PatrolBridge.Observe(guard);
        bool Emergency() => environmentalEmergency || manager.CurrentObjective is AIObjectiveFindSafety safety &&
            safety.Priority >= AIObjectiveManager.EmergencyObjectivePriority;
        bool preUrgent = Trial == null && Duty != null && Emergency();
        var movementDuty = Duty;
        if (Trial != null)
        {
            next = Trial.Decide(observation, next, Policy.RecentLosses, Vector2.Distance(guard.WorldPosition, clue.World),
                Vector2.Distance(guard.WorldPosition, post.World), Vector2.Distance(clue.World, post.World), lastMotion);
        }
        else if (Duty != null)
        {
            double time = GameMain.GameSession.RoundDuration;
            Duty.Route?.Observe(guard.CurrentHull, time);
            if (preUrgent) PatrolBridge.SkipUrgent(guard);
            else
            {
                movementDuty = Station?.SelectPatrol(observation, next) ?? Duty;
                next = movementDuty.Decide(observation, next, clue, Policy.RecentLosses);
            }
        }
        bool registerCombat = GuardSystem.RegisterCombat(this);
        if (registerCombat) UpdateRegisteredCombat(manager,next);
        // Combat registration can both discover a hazard and clear the previous hazard flag.
        bool urgent = preUrgent || Emergency();
        if (Trial == null && Station is { } station)
        {
            var order = station.Step(observation, next, clue, urgent);
            if (order.HasValue) next = order.Value;
            station.RecordPatrol(!urgent && !order.HasValue && next == GuardAction.Patrol && movementDuty != Duty);
        }
        patrolGoal = next == GuardAction.Patrol ? Station?.Destination?.ID ?? movementDuty?.TraceGoal ?? 0 : (ushort)0;
        if (Trial == null)
            Duty?.Route?.Broadcast(!urgent && movementDuty == Duty && next == GuardAction.Patrol && Duty.Relay?.Inspecting != true &&
                Station?.Busy != true && Station?.Destination == null, GameMain.GameSession.RoundDuration);
        bool ownPatrol = next == GuardAction.Patrol && movementDuty == Duty && Trial == null &&
            Duty?.Route?.Goal != null && Duty.Relay?.Inspecting != true && Station?.Busy != true &&
            Station?.Destination == null;
        if (urgent || !ownPatrol) PatrolBridge.Successor(guard,next,urgent);
        if (urgent || !ownPatrol) PatrolBridge.Yield(guard,urgent ? "safety" : Visible != null ? "contact" :
            Station?.Busy == true || Station?.Destination != null ? "station" : "policy_change");
        if (next != Action)
        {
            Action = next;
            actionSince = now;
            searchFacing = guard.AnimController.Dir;
            Record(now, $"{Action} cue={Cue} losses={Policy.RecentLosses} ally={anotherResponding}");
        }
        if (Policy.Tier >= 6 && Action is GuardAction.Aim or GuardAction.Engage && now >= reportAt)
        {
            GuardSystem.Report(guard, clue);
            reportAt = now + 1.25;
        }
        bool obstacles = Breach != null && Trial == null && !urgent && !NeedsSafety();
        if (obstacles)
        {
            Breach!.HelmetRange = GuardSenses.PrepareOptics(guard,Cue != CueKind.None && now - clueTime < 5.5);
            Breach.Scope = GuardOptics.HeldScope(guard,powered:true,previousAim);
            if (Visible != null && Action is GuardAction.Aim or GuardAction.Engage && Breach!.Window(Visible,now,deltaTime))
                return false;
            if (Visible == null && Breach.TryHeat(now,deltaTime)) return false;
        }
        if (!obstacles || Visible != null || Duty == null || Action is not (GuardAction.Investigate or GuardAction.Patrol))
            Breach?.Cancel();
        if (urgent)
        {
            if (!registerCombat) combat = null;
            return true;
        }
        if (Action == GuardAction.Guard)
        {
            Cue = CueKind.None;
            // Retain native idle/patrol and life-support behavior, never its combat target selection.
            return manager.CurrentObjective is AIObjectiveIdle or AIObjectiveFindSafety;
        }
        if (Action is GuardAction.Aim or GuardAction.Engage && Visible != null)
        {
            if (registerCombat)
            {
                combat?.TryComplete(deltaTime);
                return false;
            }
            combat ??= new AIObjectiveCombat(guard, Visible, AIObjectiveCombat.CombatMode.Offensive, manager);
            if (combat.Abandon || combat.IsCompleted) { combat = null; return false; }
            combat.Update(deltaTime);
            combat.TryComplete(deltaTime);
            return false;
        }
        if (Action == GuardAction.Notice) { ai.SteeringManager.Reset(); return false; }
        Vector2 destination = Action switch
        {
            GuardAction.Return => Duty?.Post.World ?? post.World,
            GuardAction.Patrol => Station?.WaypointPosition ?? movementDuty!.Destination,
            _ => clue.World
        };
        if (Action is GuardAction.Return or GuardAction.Investigate or GuardAction.Patrol)
        {
            if (obstacles && Duty != null && Action is GuardAction.Patrol or GuardAction.Investigate &&
                Breach!.Route(destination,now,deltaTime)) return false;
            Breach?.Cancel();
            if (Duty != null || Station?.Destination != null) { ai.AutoFaceMovement = true; }
            Submarine? targetSub = Action switch
            {
                GuardAction.Return => Duty != null ? Duty.Post.Sub : post.Sub,
                GuardAction.Patrol => guard.Submarine,
                _ => clue.Sub
            };
            seeks++;
            seekPlace = GuardPlace.At(targetSub,destination);
            Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(destination, guard.Submarine, targetSub);
            void NativeSeek()
            {
                if (ai.SteeringManager is IndoorsSteeringManager indoors)
            {
                indoors.SteeringSeek(sim, 1f, startNodeFilter: indoors.IsStartNodeOnCharactersSide,
                    checkVisiblity: false);
            }
            else { ai.SteeringManager.SteeringSeek(sim); }
            }
            if (ownPatrol && Duty!.Route!.Goal == destination)
                PatrolBridge.Seek(guard,patrolGoal,NativeSeek);
            else NativeSeek();
            return false;
        }
        ai.SteeringManager.Reset();
        if (Action == GuardAction.Search || Math.Abs(destination.X - guard.WorldPosition.X) > 12)
        {
            ai.AutoFaceMovement = false;
            float facing = Action == GuardAction.Search
                ? ((int)((now - actionSince) / 0.9) % 2 == 0 ? searchFacing : -searchFacing)
                : destination.X - guard.WorldPosition.X;
            guard.AnimController.TargetDir = facing >= 0 ? Direction.Right : Direction.Left;
            if (Action is GuardAction.Search or GuardAction.Hold && Cue != CueKind.None &&
                now - clueTime < 5.5 && GuardOptics.HeldScope(guard, powered: false).Weapon is { } weapon)
            {
                var point = Action == GuardAction.Search
                    ? guard.WorldPosition + new Vector2(Math.Sign(facing) * 500, 0) : destination;
                surveyWeapon = weapon;
                guard.CursorPosition = point - (guard.Submarine?.Position ?? Vector2.Zero);
                guard.SetInput(InputType.Aim, hit: false, held: true);
            }
        }
        return false;
    }
    private bool HeadingToClue(Character ally)
    {
        Vector2 direction = clue.World - ally.WorldPosition;
        return Vector2.DistanceSquared(clue.World, guard.WorldPosition) > direction.LengthSquared() &&
            Vector2.Dot(ally.AnimController.Collider.LinearVelocity, direction) > 20;
    }
    internal bool CanFire => !environmentalEmergency && Action == GuardAction.Engage && Visible is { IsOnPlayerTeam: true } &&
        !ai.IsFriendly(Visible) && GuardSenses.CanSee(guard, Visible) &&
        (Breach == null || Visible.Submarine != guard.Submarine ||
            !GuardBarrier.Trace(guard,Visible.AnimController.MainLimb.WorldPosition,out _));
    private void Record(double now, string message)
    {
        if (history.Count == 20) { history.Dequeue(); }
        history.Enqueue($"{now:F2} {message}");
    }
    internal string Describe() =>
        $"id={guard.ID} N{Policy.Tier} {Action} visible={Visible?.ID ?? 0} cue={Cue} " +
        $"estimateLocal=({clue.Local.X:F0},{clue.Local.Y:F0}) projectiles={projectiles} " +
        $"radio={GuardSystem.Radio(guard)?.Channel.ToString() ?? "off"} thermalRange={thermalRange:F0} scannerRange={scannerRange:F0} scanBleeding={scannedBleeding} executor={(GuardSystem.RegisterCombat(this) ? "registered" : "private")} registered={registered} hazard={environmentalEmergency} {Breach?.Describe()}| {string.Join(" | ", history)}";
}
