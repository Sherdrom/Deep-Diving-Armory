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
    private static readonly Identifier BlindHardId = "blind_hard".ToIdentifier();
    private static readonly Identifier SmokeId = "m18_smoke".ToIdentifier();
    private AIObjectiveCombat? combat;
    private bool registered, environmentalEmergency, fleeingGrenade, evadingSensory, doubleStackCrouching;
    private Vector2 fleePoint, coverPoint;
    private Submarine? fleeSub, coverSub;
    private Hull? previousHull;
    private double fleeUntil, nextWeaponCheck, coverActiveUntil = double.NegativeInfinity, lastHitTurnAt = double.NegativeInfinity;
    private float lastVitality = float.NaN;
    private GuardCombatCover cover;
    internal bool FleeingGrenade => fleeingGrenade;
    internal bool EvadingSensory => evadingSensory;
    internal bool IsTakingCover => cover.Active && Visible != null && !fleeingGrenade && !environmentalEmergency;
    internal bool OwnsRegistered(AIObjectiveCombat objective) => registered && combat == objective;

    internal void ReleaseCombat()
    {
        environmentalEmergency = false;
        cover.Clear();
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
        if (Visible == null || next is not (GuardAction.Aim or GuardAction.Engage) || hazard || fleeingGrenade)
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

    internal void Hear(CueKind kind, GuardPlace place)
    {
        if (Visible != null) { return; }
        if (kind == CueKind.Footstep && Station?.ConfirmFriendlyStep(place) == true) return;
        // A new faint step cannot erase a recent sighting or gunshot.
        if (now - clueTime < 0.85 && kind < Cue) { return; }
        if (kind != Cue || now - clueTime > 0.85) { clueSince = now; }
        Cue = kind;
        clue = place;
        clueTime = now;
        sameDoorway = hasLoss && Vector2.DistanceSquared(clue.World, lastLoss.World) < 220 * 220;
        if (kind is CueKind.Footstep or CueKind.Gunshot)
        {
            if (Duty?.Relay?.CanOffer == true)
                GuardSystem.Report(guard, place);
            else if (Station?.Role == StationRole.Ordinary && now >= reportAt)
            {
                GuardSystem.Report(guard, place);
                Station.MarkAlert(GameMain.GameSession?.RoundDuration ?? now);
                GuardSystem.Neural.OrdReports++;
                reportAt = now + 1.25;
            }
        }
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
        if (guard.CurrentHull is { } curHull)
        {
            if (previousHull != null && curHull != previousHull && now <= coverActiveUntil &&
                GuardCombatTactics.TryCloseDoorBehind(guard, previousHull, curHull))
            {
                GuardSystem.Neural.DoorCloses++;
                coverActiveUntil = double.NegativeInfinity;
                Record(now, "closedoor");
            }
            previousHull = curHull;
        }
        if (!float.IsNaN(lastVitality) && guard.Vitality < lastVitality - 2f && Visible == null && now >= lastHitTurnAt + 0.6 &&
            guard.LastAttacker is { Removed: false } attacker && attacker != guard && attacker.IsOnPlayerTeam && !ai.IsFriendly(attacker))
        {
            lastHitTurnAt = now;
            int dir = GuardCombatPolicy.ComputeHitTurnDir(guard.WorldPosition.X, attacker.WorldPosition.X, guard.AnimController.Dir >= 0 ? 1 : -1);
            guard.AnimController.TargetDir = dir >= 0 ? Direction.Right : Direction.Left;
            ai.AutoFaceMovement = false;
            scanAt = Math.Min(scanAt, now);
            Cue = CueKind.Gunshot;
            clue = GuardPlace.At(guard.Submarine, guard.WorldPosition + new Vector2(dir * 220f, 0f));
            clueTime = now;
            clueSince = now - 0.35;
            if (now >= reportAt)
            {
                GuardSystem.Report(guard, GuardPlace.At(guard.Submarine, guard.WorldPosition));
                if (Station?.Role == StationRole.Ordinary)
                {
                    Station.MarkAlert(GameMain.GameSession.RoundDuration);
                    GuardSystem.Neural.OrdReports++;
                }
                reportAt = now + 1.25;
            }
            GuardSystem.Neural.HitTurns++;
            Record(now, $"hitturn dir={dir}");
        }
        lastVitality = guard.Vitality;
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
                    bool sameSquadDown = !c.IsOnPlayerTeam && GuardSystem.SameSquad(guard, c);
                    if ((Breach != null || sameSquadDown) && GuardSenses.CanSee(guard, c, includeIncapacitated: true))
                    {
                        var downPlace = GuardPlace.At(c.Submarine, c.WorldPosition);
                        Breach?.Heat.Protect(c.ID, downPlace, now);
                        if (sameSquadDown && GuardSystem.TryMarkDownReported(c.ID))
                        {
                            if (Visible == null)
                            {
                                Hear(CueKind.Report, downPlace);
                                clueSince = Math.Min(clueSince, now - 0.35);
                            }
                            GuardSystem.Report(guard, downPlace);
                            if (Station?.Role == StationRole.Ordinary)
                            {
                                Station.MarkAlert(GameMain.GameSession.RoundDuration);
                                GuardSystem.Neural.OrdReports++;
                            }
                            GuardSystem.Neural.BuddyDownAlerts++;
                            Record(now, $"buddydown {c.ID}");
                        }
                    }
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
        var observation = new GuardObservation(now, Visible == null ? 0 : contactNumber, Cue, Math.Min(60, now - clueTime),
            atCue, away, anotherResponding, sameDoorway, Math.Min(60, now - clueSince));
        GuardAction next = Policy.Decide(observation);
        recording?.Add(observation, next);
        bool Emergency() => environmentalEmergency || manager.CurrentObjective is AIObjectiveFindSafety safety &&
            safety.Priority >= AIObjectiveManager.EmergencyObjectivePriority;
        bool preUrgent = Trial == null && Duty != null && Emergency();
        if (Trial != null)
        {
            next = Trial.Decide(observation, next, Policy.RecentLosses, Vector2.Distance(guard.WorldPosition, clue.World),
                Vector2.Distance(guard.WorldPosition, post.World), Vector2.Distance(clue.World, post.World), lastMotion);
        }
        else if (Duty != null)
        {
            double time = GameMain.GameSession.RoundDuration;
            Duty.Route?.Observe(guard.CurrentHull, time);
            if (preUrgent)
            {
                if (Duty.Route?.Brain != null) GuardSystem.Neural.SafetySkips++;
            }
            else next = Duty.Decide(observation, next, clue, Policy.RecentLosses, Station);
        }
        bool registerCombat = GuardSystem.RegisterCombat(this);
        if (registerCombat) UpdateRegisteredCombat(manager,next);
        // Registration can discover a hazard or clear a previous one. Respect both observations.
        bool urgent = preUrgent || Emergency();
        if (urgent && Trial == null && Duty?.Route?.Brain is { Started: true })
            GuardSystem.Neural.SameFrameSafetyYield++;
        bool neuralSector = Duty?.Route?.Brain is { IsSector: true };
        if (Trial == null && Station?.Step(observation,next,clue,urgent,neuralSector,
            neuralSector ? Duty!.Route!.Directive : -1, neuralSector ? Duty!.Route!.CurrentGoalHull : null) is { } order) next = order;
        if (Trial == null)
            Duty?.Route?.Broadcast(!urgent && next == GuardAction.Patrol && Duty.Relay?.Inspecting != true &&
                Station?.Busy != true && Station?.Destination == null, GameMain.GameSession.RoundDuration);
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
            if (Station?.Role == StationRole.Ordinary)
            {
                Station.MarkAlert(GameMain.GameSession.RoundDuration);
                GuardSystem.Neural.OrdReports++;
            }
            reportAt = now + 1.25;
        }
        bool obstacles = Breach != null && Trial == null && !urgent && !fleeingGrenade && !NeedsSafety();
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
            fleeingGrenade = false;
            evadingSensory = false;
            doubleStackCrouching = false;
            if (!registerCombat) combat = null;
            return true;
        }
        if (TryFleeGrenade())
        {
            evadingSensory = false;
            doubleStackCrouching = false;
            return false;
        }
        if (TryEvadeSensory())
        {
            doubleStackCrouching = false;
            return false;
        }
        if (Action == GuardAction.Guard)
        {
            Cue = CueKind.None;
            doubleStackCrouching = false;
            // Retain native idle/patrol and life-support behavior, never its combat target selection.
            return manager.CurrentObjective is AIObjectiveIdle or AIObjectiveFindSafety;
        }
        if (Action is GuardAction.Aim or GuardAction.Engage && Visible != null)
        {
            if (registerCombat)
            {
                UpdateCombatTactics();
                combat?.TryComplete(deltaTime);
                ApplyDoubleStackCrouch();
                return false;
            }
            combat ??= new AIObjectiveCombat(guard, Visible, AIObjectiveCombat.CombatMode.Offensive, manager);
            if (combat.Abandon || combat.IsCompleted) { combat = null; cover.Clear(); doubleStackCrouching = false; return false; }
            UpdateCombatTactics();
            combat.Update(deltaTime);
            combat.TryComplete(deltaTime);
            ApplyDoubleStackCrouch();
            return false;
        }
        cover.Clear();
        doubleStackCrouching = false;
        if (Action == GuardAction.Notice) { ai.SteeringManager.Reset(); return false; }
        Vector2 destination = Action switch
        {
            GuardAction.Return => Duty?.Post.World ?? post.World,
            GuardAction.Patrol => Station?.WaypointPosition ?? Duty!.Destination,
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
            Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(destination, guard.Submarine, targetSub);
            if (ai.SteeringManager is IndoorsSteeringManager indoors)
            {
                var previousPath = indoors.CurrentPath;
                indoors.SteeringSeek(sim, 1f, startNodeFilter: indoors.IsStartNodeOnCharactersSide,
                    checkVisiblity: false);
                if (Action == GuardAction.Patrol && Trial == null)
                    Duty?.Route?.Brain?.AfterSeek(indoors, !ReferenceEquals(previousPath, indoors.CurrentPath));
            }
            else { ai.SteeringManager.SteeringSeek(sim); }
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
    private void UpdateCombatTactics()
    {
        if (Visible == null) { cover.Clear(); return; }
        if (combat != null && now >= nextWeaponCheck)
        {
            nextWeaponCheck = now + 0.20;
            if (combat.Weapon is { } active && GuardCombatTactics.ShouldReevaluateWeapon(guard, active, Visible))
            {
                if (!GuardCombatTactics.IsGrenadeWeapon(active)) GuardSystem.Neural.SidearmSwaps++;
                GuardCombatTactics.TriggerWeaponReeval(combat);
            }
        }
        bool dry = GuardCombatTactics.IsReloadingDry(guard, combat?.Weapon);
        float hpRatio = guard.Vitality / MathF.Max(1f, guard.MaxVitality);
        bool wasCover = cover.Active;
        if (cover.Update(now, dry, hpRatio, guard.Bleeding >= GuardCombatPolicy.HeavyBleedThreshold, guard.CurrentHull != null))
        {
            if (!wasCover) GuardSystem.Neural.CoverDucks++;
            coverActiveUntil = now + 0.8;
            coverPoint = ChooseAwayPoint(Visible.WorldPosition);
            coverSub = guard.Submarine;
        }
    }

    private void ApplyDoubleStackCrouch()
    {
        if (Visible == null || IsTakingCover || !GuardCombatTactics.ShouldCrouchDoubleStack(guard, Visible))
        {
            doubleStackCrouching = false;
            return;
        }
        if (!doubleStackCrouching)
        {
            doubleStackCrouching = true;
            GuardSystem.Neural.DoubleStackCrouches++;
        }
        guard.SetInput(InputType.Crouch, hit: false, held: true);
    }

    private bool TryEvadeSensory()
    {
        if (Visible != null)
        {
            evadingSensory = false;
            return false;
        }
        bool blinded = guard.CharacterHealth.GetAfflictionStrengthByIdentifier(BlindHardId) > 0.5f;
        bool inSmoke = guard.CharacterHealth.GetAfflictionStrengthByIdentifier(SmokeId) > 0.05f;
        var (evade, crouchFallback) = GuardCombatPolicy.ShouldEvadeSensoryHazard(blinded, inSmoke, thermalRange);
        if (!evade)
        {
            evadingSensory = false;
            return false;
        }
        if (!evadingSensory)
        {
            evadingSensory = true;
            GuardSystem.Neural.SensoryEvades++;
        }
        Vector2 threatPos = inSmoke && !blinded && GuardSenses.TryGetNearestSmoke(guard, out var smokePos)
            ? smokePos
            : (Cue != CueKind.None ? clue.World : guard.WorldPosition + new Vector2(guard.AnimController.Dir * 240f, 0f));
        Vector2 away = ChooseAwayPoint(threatPos);
        if (crouchFallback && Vector2.DistanceSquared(guard.WorldPosition, away) < 72f * 72f)
        {
            ai.SteeringManager.Reset();
            guard.SetInput(InputType.Crouch, hit: false, held: true);
            return true;
        }
        ai.AutoFaceMovement = true;
        Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(away, guard.Submarine, guard.Submarine);
        if (ai.SteeringManager is IndoorsSteeringManager indoors)
            indoors.SteeringSeek(sim, 1f, startNodeFilter: indoors.IsStartNodeOnCharactersSide, checkVisiblity: false);
        else
            ai.SteeringManager.SteeringSeek(sim);
        return true;
    }

    internal void SteerCover()
    {
        ai.AutoFaceMovement = true;
        Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(coverPoint, guard.Submarine, coverSub);
        if (ai.SteeringManager is IndoorsSteeringManager indoors)
            indoors.SteeringSeek(sim, 1f, startNodeFilter: indoors.IsStartNodeOnCharactersSide, checkVisiblity: false);
        else
            ai.SteeringManager.SteeringSeek(sim);
    }

    private bool TryFleeGrenade()
    {
        if (GuardSystem.FindGrenadeThreat(guard, out var grenade) && grenade != null)
        {
            if (!fleeingGrenade)
            {
                GuardSystem.Neural.GrenadeFlees++;
                Record(now, $"flee {grenade.Prefab.Identifier}");
            }
            fleeingGrenade = true;
            fleePoint = ChooseAwayPoint(grenade.WorldPosition);
            fleeSub = guard.Submarine;
            fleeUntil = now + 0.6;
        }
        else if (fleeingGrenade)
        {
            if (now >= fleeUntil || fleeSub != guard.Submarine ||
                Vector2.DistanceSquared(guard.WorldPosition, fleePoint) <= 64f * 64f)
            {
                fleeingGrenade = false;
                return false;
            }
        }
        else return false;

        ReleaseCombat();
        Breach?.Cancel();
        guard.ClearInput(InputType.Shoot);
        guard.ClearInput(InputType.Aim);
        ai.AutoFaceMovement = true;
        Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(fleePoint, guard.Submarine, fleeSub);
        if (ai.SteeringManager is IndoorsSteeringManager indoors)
            indoors.SteeringSeek(sim, 1f, startNodeFilter: indoors.IsStartNodeOnCharactersSide, checkVisiblity: false);
        else
            ai.SteeringManager.SteeringSeek(sim);
        return true;
    }

    private Vector2 ChooseAwayPoint(Vector2 threatPos)
    {
        if (guard.CurrentHull is { } here)
        {
            Hull? bestHull = null;
            float bestScore = Vector2.DistanceSquared(here.WorldPosition, threatPos);
            var gaps = here.ConnectedGaps;
            for (int i = 0; i < gaps.Count; i++)
            {
                var gap = gaps[i];
                if (gap.Removed || !gap.IsRoomToRoom) continue;
                if (gap.ConnectedDoor is { IsOpen: false, IsBroken: false } door &&
                    ai.SteeringManager is IndoorsSteeringManager s && !s.CanAccessDoor(door)) continue;
                var linked = gap.linkedTo;
                for (int j = 0; j < linked.Count; j++)
                {
                    if (linked[j] is not Hull next || next == here || next.Removed || next.Submarine != here.Submarine) continue;
                    if (next.FireCount > 0 || (next.LethalPressure > 0 && !guard.IsProtectedFromPressure)) continue;
                    float score = Vector2.DistanceSquared(next.WorldPosition, threatPos);
                    if (score > bestScore)
                    {
                        bestScore = score;
                        bestHull = next;
                    }
                }
            }
            if (bestHull != null) return bestHull.WorldPosition;
            float margin = Math.Min(48f, here.WorldRect.Width * 0.25f);
            float minX = here.WorldRect.X + margin;
            float maxX = here.WorldRect.Right - margin;
            float targetX = guard.WorldPosition.X >= threatPos.X ? maxX : minX;
            if (Math.Abs(targetX - guard.WorldPosition.X) < 80f)
                targetX = Math.Abs(maxX - threatPos.X) >= Math.Abs(minX - threatPos.X) ? maxX : minX;
            return new Vector2(targetX, guard.WorldPosition.Y);
        }
        Vector2 away = guard.WorldPosition - threatPos;
        if (away.LengthSquared() < 1f) away = Vector2.UnitX * guard.AnimController.Dir;
        else away.Normalize();
        return guard.WorldPosition + away * 500f;
    }

    internal bool CanFire => CanFireWeapon(null);
    internal bool CanFireWeapon(Item? weapon) => !environmentalEmergency && !fleeingGrenade &&
        (Action == GuardAction.Engage || (Action == GuardAction.Aim && GuardSystem.IsInstantWeapon(weapon))) &&
        Visible is { IsOnPlayerTeam: true } && !ai.IsFriendly(Visible) && GuardSenses.CanSee(guard, Visible) &&
        (!GuardCombatTactics.IsLethalGrenade(weapon) ||
            GuardCombatPolicy.AllowLethalGrenadeFire(Vector2.Distance(guard.WorldPosition, Visible.WorldPosition))) &&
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
