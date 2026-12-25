using Barotrauma.Items.Components;
using FarseerPhysics;
using CombatWeapon = DDA.EnemyAI.GuardCombatPolicy.CombatWeapon;
using RangeMove = DDA.EnemyAI.GuardCombatPolicy.RangeMove;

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
    internal int LocalPlayers { get; private set; } = 1;
    private double burstUntil, cooldownUntil;
    private double lastDirectFireSlot = double.NegativeInfinity;
    internal void ResetStaggeredBurst() => burstUntil = cooldownUntil = 0;
    internal bool AllowStaggeredBurst(double time) =>
        GuardCombatPolicy.AllowStaggeredBurst(time, ref burstUntil, ref cooldownUntil, guard.ID);
    internal void MarkDirectFireSlot(double time)
    {
        lastDirectFireSlot = time;
        ResetStaggeredBurst();
    }
    internal bool HeldDirectFireSlot(double time) => time - lastDirectFireSlot < 0.9;
    private int contactNumber;
    private bool hasLoss, sameDoorway, anotherResponding;
    private static readonly Identifier BlindHardId = "blind_hard".ToIdentifier();
    private static readonly Identifier SmokeId = "m18_smoke".ToIdentifier();
    private AIObjectiveCombat? combat;
    private Character? aimedAt;
    private Vector2 aimCursor;
    private Item? loadedGun, blockedGun;
    private bool firstCombatAct = true;
    private GuardCombatPolicy.FireLane fireLane;
    private bool registered, environmentalEmergency, fleeingGrenade, evadingSensory, doubleStackCrouching;
    private enum MoveReason { None, Landing, Cover, Grenade, Flash, Smoke, Pursuit, Hold, Step, SwimAway, Collect }
    private MoveReason moveReason;
    private GuardPlace moveGoal;
    private Hull? moveHull;
    private WayPoint? moveNode, failedNode;
    private Vector2 progressAnchor;
    private double pickedAt, progressAt, failedUntil;
    private Func<PathNode, bool>? startNodeFilter, landingFilter;
    private Item? fleeThreat;
    private Hull? previousHull;
    private bool yieldedToIdle;
    private Vector2 idleAnchor;
    private double idleStalledSince = -1;
    private double fleeUntil, nextWeaponCheck, nextCombatEval, coverActiveUntil = double.NegativeInfinity, lastHitTurnAt = double.NegativeInfinity, lastDamagedAt = double.NegativeInfinity, lastCombatAt = double.NegativeInfinity;
    private GuardCombatAction neuralCombatAction = GuardCombatAction.None;
    private GuardMovementIntent.Window movement;
    private float lastVitality = float.NaN;
    private GuardCombatCover cover;
    private GuardTacticalRole role;
    internal GuardTacticalRole TacticalRole => role;
    private Character? evaluatedTarget;
    private bool evaluatedThermal;
    internal int? CombatSteering { get; private set; }
    internal GuardCombatAction NeuralCombatAction => neuralCombatAction;
    private Item? chosenGun, requestedWeapon;
    private double switchReady;
    private GuardCombatAction pending = GuardCombatAction.None;
    private bool swinging;
    private Item? failedEquip;
    private double retryEquip;
    private float approachDistance;
    private double lastApproachProgress;
    private GuardNeuralModel.CombatModel? WeaponHead => Policy.Tier >= 6 && GuardSystem.NeuralEnabledFor(guard)
        ? GuardSystem.GetCombatModel(guard) : null;
    internal bool ControlsWeapon => Visible != null && Visible == evaluatedTarget &&
        neuralCombatAction != GuardCombatAction.None && WeaponHead?.OwnsWeapon(neuralCombatAction) == true;
    internal bool NativeWeapons => WeaponHead is { Fallback: true } && !ControlsWeapon;
    internal bool Controls(AIObjectiveCombat objective) => objective == combat && ControlsWeapon;
    internal bool Wants(Item? item) => item != null && item == requestedWeapon && !item.Removed && item.Condition > 0;
    internal bool WantsReload(Item? item) => neuralCombatAction == GuardCombatAction.Reload && Wants(item);

    private bool CanCommit(Item? item, bool melee)
    {
        if (item == null || (item == failedEquip && now < retryEquip) ||
            Visible is not { Removed: false, IsIncapacitated: false } ||
            combat == null || combat.Enemy != Visible || combat.Mode == AIObjectiveCombat.CombatMode.Retreat ||
            environmentalEmergency || fleeingGrenade || evadingSensory) return false;
        if (melee) return Action == GuardAction.Engage && GuardCombatTactics.CanStrike(guard, Visible, item);
        return !GuardCombatTactics.InHand(guard, item) && GuardCombatTactics.CanEquip(guard, item) &&
            item.GetComponent<RangedWeapon>() is { CombatPriority: >= 1 } gun &&
            GuardCombatTactics.HasLoadedRound(item) && !gun.IsEmpty(guard);
    }

    private void FinishWeapon(bool done)
    {
        if (pending == GuardCombatAction.None) return;
        ref var counters = ref GuardSystem.Counters(guard);
        if (pending == GuardCombatAction.SwitchWeapon)
        {
            if (done)
            {
                chosenGun = requestedWeapon;
                switchReady = now + 1.25;
                counters.SwitchDone++;
            }
            else counters.SwitchAbort++;
        }
        else if (done) counters.MeleeDone++;
        else counters.MeleeAbort++;
        swinging = false;
        pending = neuralCombatAction = GuardCombatAction.None;
        requestedWeapon = null;
        nextCombatEval = now;
    }

    internal void CancelWeapon() => FinishWeapon(false);

    internal void RejectWeapon()
    {
        if (pending == GuardCombatAction.None) return;
        failedEquip = requestedWeapon;
        retryEquip = now + 1.25;
        CancelWeapon();
    }

    internal void Equipped(Item? item, bool success)
    {
        if (pending == GuardCombatAction.None || !Wants(item)) return;
        if (!success) RejectWeapon();
        else if (pending == GuardCombatAction.SwitchWeapon && GuardCombatTactics.InHand(guard, item))
            FinishWeapon(true);
    }

    internal void SwingStarted(Item item)
    {
        if (pending == GuardCombatAction.Melee && Wants(item)) swinging = true;
    }

    internal void SwingEnded(Item item)
    {
        if (swinging && requestedWeapon == item)
            FinishWeapon(Wants(item) && GuardCombatTactics.InHand(guard, item));
    }

    private bool ContinueWeapon()
    {
        if (pending == GuardCombatAction.None) return false;
        if (ControlsWeapon && Wants(requestedWeapon))
        {
            if (swinging)
            {
                if (GuardCombatTactics.InHand(guard, requestedWeapon) &&
                    requestedWeapon!.GetComponent<MeleeWeapon>() is { Hitting: true }) return true;
            }
            else if (pending == GuardCombatAction.SwitchWeapon && GuardCombatTactics.InHand(guard, requestedWeapon))
            {
                FinishWeapon(true);
                return false;
            }
            else if (CanCommit(requestedWeapon, pending == GuardCombatAction.Melee))
            {
                if (combat!.Weapon != requestedWeapon) GuardCombatTactics.TriggerWeaponReeval(combat, immediate: true);
                return true;
            }
        }
        FinishWeapon(false);
        return false;
    }

    internal void Reloaded(Item gun)
    {
        chosenGun = gun;
        GuardSystem.Counters(guard).ReloadDone++;
        if (WeaponHead is { Fallback: true })
        {
            requestedWeapon = null;
            neuralCombatAction = GuardCombatAction.None;
            nextCombatEval = now;
        }
    }

    internal void Released(Item? item)
    {
        if (!ControlsWeapon || !Wants(item) ||
            neuralCombatAction is not (GuardCombatAction.ThrowFrag or GuardCombatAction.ThrowSmoke)) return;
        GuardSystem.Counters(guard).ThrowDone++;
        if (GuardCombatTactics.IsSmokeGrenade(item) && Visible?.CurrentHull is { } room)
            GuardSystem.SmokeThrown(guard, room);
        requestedWeapon = null;
        nextCombatEval = now;
    }
    internal double LastDamagedAt => lastDamagedAt;
    internal bool HasThermalOptics => thermalRange > 0f;
    internal bool IsDoubleStackCrouching => doubleStackCrouching;
    internal bool IsSniper => Policy.Tier >= 6 && role == GuardTacticalRole.Sniper;
    internal bool IsHeavy => Policy.Tier >= 6 && role is GuardTacticalRole.Heavy or GuardTacticalRole.Grenadier;
    internal string RoleName => role.ToString();
    private bool PostCombatSweep => now - lastCombatAt < 45.0;
    internal bool IsAlert => GuardSystem.SparringMode || Visible != null || bloodRushActive ||
        fleeingGrenade || evadingSensory || Duty?.IsHunter == true || Station?.Busy == true ||
        PostCombatSweep ||
        (Cue != CueKind.None && now - clueTime < 15.0) ||
        (Station != null && GameMain.GameSession != null && GameMain.GameSession.RoundDuration - Station.LastAlertAt < 15.0);
    internal bool WantsSprint => evadingSensory ? !AtMoveGoal : IsTakingCover || fleeingGrenade || bloodRushActive ||
        (Action == GuardAction.Patrol && (Duty?.Route?.RunInTransit == true || Station?.RunInTransit == true));
    internal Hull? CurrentGoalHull => Station?.Destination ?? Duty?.Route?.CurrentGoalHull;
    internal int CurrentDirective => Duty?.Route?.Directive ?? -1;
    internal Item? SpecialUse { get; private set; }
    internal Hull? PatrolEntry { get; private set; }
    private double lostAt = double.NegativeInfinity, burstAt, nextTreatment, nextLoot, lootSince, nextStagger;
    private double spacingUntil, spacingRetry, entrySince, syncRetry, entryRetry, holdUntil, chargeUntil;
    private double nextHazardSealAt, lastStandAlertAt = double.NegativeInfinity;
    private float spacingX;
    private Hull? spacingRoom, waitingAt, throwingAt, perch, pendingRoom;
    private Item? loot, entryGrenade, pendingThrow;
    private bool hit, visualReport, bloodRushActive, approachDoor;
    internal Hull? Perch => perch;
    internal bool IsBloodRushing => bloodRushActive;
    internal bool FleeingGrenade => fleeingGrenade;
    internal bool EvadingSensory => evadingSensory;
    internal bool EnvironmentalEmergency => environmentalEmergency;
    internal bool IsTakingCover => cover.Active && Visible != null && !fleeingGrenade && !environmentalEmergency;
    internal bool ReadyForDirectFire
    {
        get
        {
            if (Action != GuardAction.Engage || environmentalEmergency || fleeingGrenade || evadingSensory ||
                IsTakingCover || guard.LockHands || guard.BothHandsDisabled ||
                neuralCombatAction is GuardCombatAction.Reload or GuardCombatAction.SwitchWeapon) return false;
            var weapon = Breach?.AimedWeapon ?? combat?.Weapon;
            if (weapon != null) return GuardCombatTactics.InHand(guard, weapon) && IsDirectFireWeapon(weapon);
            return IsDirectFireWeapon(GuardCombatTactics.Hand(guard, 0)) ||
                IsDirectFireWeapon(GuardCombatTactics.Hand(guard, 1));
        }
    }
    private static bool IsDirectFireWeapon(Item? item) =>
        item is { Removed: false, Condition: > 0 } && item.GetComponent<MeleeWeapon>() == null &&
        !GuardCombatTactics.IsSmokeGrenade(item) &&
        (item.GetComponent<RangedWeapon>() != null ? GuardCombatTactics.HasLoadedRound(item) : GuardCombatTactics.IsLethalGrenade(item));
    internal bool OwnsRegistered(AIObjectiveCombat objective) => registered && combat == objective;

    internal void ReleaseCombat()
    {
        aimedAt = null;
        firstCombatAct = true;
        fireLane = default;
        ResetStaggeredBurst();
        FinishWeapon(false);
        cover.Clear();
        var old = combat;
        combat = null;
        if (old == null) return;
        bool wasRegistered = registered;
        registered = false;
        var manager = old.objectiveManager;
        if (wasRegistered) manager.Objectives.Remove(old);
        if (guard.Removed || guard.IsDead || GameMain.GameSession == null) return;
        if (moveReason is not (MoveReason.Grenade or MoveReason.Flash or MoveReason.Smoke)) EndManeuver();
        spacingRoom = null;
        if (doubleStackCrouching) StandUp();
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

    // AbandonedOutpostMission installs FightIntruders independently of AddCombatObjective.
    // On a retry there is also a manual order. Dismiss just that order, not the crew's other work.
    private void DismissIntruders(AIObjectiveManager manager, bool peaceful)
    {
        // The engine may enqueue job objectives up to half a second after a dismissal.
        // Check the list as well as the selected objective, without re-sorting an unchanged list.
        var order = manager.CurrentOrders.Find(static o => o.Objective is AIObjectiveFightIntruders);
        bool forced = manager.ForcedOrder is AIObjectiveFightIntruders;
        bool selected = manager.CurrentObjective is AIObjectiveFightIntruders;
        if ((order != null || forced || selected || manager.Objectives.Exists(static o => o is AIObjectiveFightIntruders) ||
             peaceful && manager.Objectives.Exists(static o => o is AIObjectiveCombat)) &&
            (peaceful && Station != null || GuardSystem.IsOutpostGuard(guard)))
        {
            if (forced) manager.ClearForcedOrder();
            if (order != null) guard.SetOrder(order.GetDismissal(), isNewOrder: true, speak: false, force: true);
            int removed = manager.Objectives.RemoveAll(static o => o is AIObjectiveFightIntruders);
            if (peaceful) removed += manager.Objectives.RemoveAll(static o => o is AIObjectiveCombat);
            if (selected) ResetManeuverPath();
            if (selected || forced || order != null || removed != 0) manager.SortObjectives();
        }
    }

    private void ResumePeace(AIObjectiveManager manager)
    {
        if (manager.CurrentObjective is not AIObjectiveIdle idle || idle.CurrentSubObjective != null ||
            manager.WaitTimer > 0 || ai.SteeringManager is not IndoorsSteeringManager steering)
        {
            idleStalledSince = -1;
            return;
        }
        // Don't reuse the pursuit path or a pre-combat idle destination on handoff.
        if (!yieldedToIdle)
        {
            yieldedToIdle = true;
            steering.ResetPath();
            idle.Reset();
        }
        // Passive and StayInHull deliberately stand still. Only watch failed navigation or a stuck climber/stairwalker.
        if (!guard.IsClimbing && guard.AnimController.Stairs == null && steering.CurrentPath is not { Unreachable: true })
        {
            idleStalledSince = -1;
            return;
        }
        if (idleStalledSince < 0 || Vector2.DistanceSquared(guard.Position, idleAnchor) >= 30f * 30f)
        {
            idleAnchor = guard.Position;
            idleStalledSince = now;
            return;
        }
        if (now - idleStalledSince < 3.5) return;
        idleStalledSince = -1;
        ResetStalledPath(guard);
        idle.Reset();
    }

    internal static void ResetStalledPath(Character actor)
    {
        if (actor.AIController?.SteeringManager is not IndoorsSteeringManager steering) return;
        steering.Reset();
        steering.ResetPath();
        if (actor.IsClimbing && actor.AnimController.GetHeightFromFloor() < actor.AnimController.ImpactTolerance / 2f)
            actor.StopClimbing();
    }

    private void UpdateRegisteredCombat(AIObjectiveManager manager, GuardAction next)
    {
        bool activeCombat = next is GuardAction.Aim or GuardAction.Engage ||
            (next == GuardAction.Notice && HoldingInstantWeapon());
        if (Visible == null || !activeCombat || environmentalEmergency || fleeingGrenade)
        {
            ReleaseCombat();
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
    internal GuardCombatPolicy.AlertScope AlertScope { get; }
    internal bool PressureExempt => GuardCombatPolicy.IsPressureExempt(AlertScope);
    private float lastMotion, thermalRange, scannerRange;
    private bool scannedBleeding;
    private Item? surveyWeapon;

    internal GuardController(Character guard, HumanAIController ai, int tier, GuardRecording? recording)
    {
        this.guard = guard;
        this.ai = ai;
        Policy = new GuardPolicy(tier);
        AlertScope = GuardSystem.ResolveAlertScope(guard);
        // Station orders and G1 can query this guard before its first scheduled scan.
        if (tier >= 6) role = GuardCombatTactics.Role(guard);
        this.recording = recording;
        post = GuardPlace.At(guard.Submarine, guard.WorldPosition);
        clue = post;
    }

    internal void Hear(CueKind kind, GuardPlace place, bool confirmed = false)
    {
        if (Visible != null) { return; }
        if (kind == CueKind.Footstep && Station?.ConfirmFriendlyStep(place) == true) return;
        // A new faint step cannot erase a recent sighting or gunshot.
        if (now - clueTime < 0.85 && kind < Cue) { return; }
        if (kind != Cue || now - clueTime > 0.85) { clueSince = now; }
        Cue = kind;
        visualReport = confirmed;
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
                GuardSystem.Counters(guard).OrdReports++;
                reportAt = now + 1.25;
            }
        }
    }

    internal void Fired()
    {
        loadedGun = null;
        Breach?.Fired();
        if (SpecialUse == null) Released(combat?.Weapon);
        if (SpecialUse != null && throwingAt == null) GuardSystem.Counters(guard).SuppressShots++;
        else if (SpecialUse != null && throwingAt != null)
        {
            GuardSystem.GrenadeThrown(guard,throwingAt);
            GuardSystem.Counters(guard).FlashBreaches++;
            GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.FlashBreach);
            holdUntil = now + 1;
            entryRetry = now + 6;
            entryGrenade = null;
        }
        else if (GuardCombatTactics.IsLethalGrenade(combat?.Weapon) && Visible?.CurrentHull is { } target)
            GuardSystem.GrenadeThrown(guard,target);
        projectiles++;
        if (projectiles == 1 || now - lastLoggedShot > 1) { Record(now, "shot"); lastLoggedShot = now; }
    }
    private double lastLoggedShot = double.NegativeInfinity;

    private void RememberCombatAim(Character target)
    {
        var aim = guard.CursorWorldPosition - guard.WorldPosition;
        var delta = target.WorldPosition - guard.WorldPosition;
        if (!GuardCombatPolicy.TrackingAim(guard.IsKeyDown(InputType.Aim), aim.X, aim.Y, delta.X, delta.Y)) return;
        aimedAt = target;
        aimCursor = guard.CursorPosition;
    }

    internal bool Tick(AIObjectiveManager manager, float deltaTime)
    {
        now += deltaTime;
        loadedGun = blockedGun = null;
        CombatSteering = null;
        PatrolEntry = null;
        hit = guard.Vitality < lastVitality;
        if (hit)
        {
            waitingAt = null;
            entryGrenade = null;
            holdUntil = 0;
            entryRetry = now + .5;
        }
        // HumanAIController clears last frame's inputs before this decision. Only the same
        // held, powered scope may contribute the observation from our previous survey input.
        var previousAim = surveyWeapon ?? Breach?.AimedWeapon;
        surveyWeapon = null;
        if (Visible == null && Cue != CueKind.None && now - clueTime >= 15.0) Cue = CueKind.None;
        if (Duty == null && Station?.Busy != true && Cue == CueKind.None && Visible == null) { post = GuardPlace.At(guard.Submarine, guard.WorldPosition); }
        // Check the tracked contact every tick, including ticks between wider scans.
        // Consume exactly one frame of actual combat input. Survey and search cannot acquire a contact this way.
        bool trackingAim = aimedAt != null && aimedAt == Visible && guard.CursorPosition == aimCursor;
        aimedAt = null;
        if (Visible != null && (!GuardSystem.IsHostile(guard, Visible) || ai.IsFriendly(Visible) ||
            !GuardSenses.CanSee(guard, Visible, aiming: trackingAim)))
        {
            sameDoorway = hasLoss && Vector2.DistanceSquared(lastLoss.World, clue.World) < 220 * 220;
            hasLoss = true;
            lastLoss = clue;
            lastDirectFireSlot = double.NegativeInfinity;
            lostAt = Action == GuardAction.Engage && !Visible.Removed && !Visible.IsIncapacitated && GuardSystem.IsHostile(guard, Visible) && !ai.IsFriendly(Visible)
                ? now : double.NegativeInfinity;
            burstAt = double.PositiveInfinity;
            Cue = CueKind.LastSeen;
            clueSince = clueTime = now;
            Visible = null;
            evaluatedTarget = null;
            CancelMovement(false);
            neuralCombatAction = GuardCombatAction.None;
            ReleaseCombat();
            guard.ClearInput(InputType.Shoot);
            Record(now, "lost");
        }
        if (guard.CurrentHull is { } curHull)
        {
            if (previousHull != null && curHull != previousHull && (now <= coverActiveUntil || fleeingGrenade) &&
                (fleeingGrenade || (Duty?.Route?.Brain?.ShouldCloseDoor(0.4, 0.8, false, 0.0) ?? true)) &&
                GuardCombatTactics.TryCloseDoorBehind(guard, previousHull, curHull, emergencyGrenade: fleeingGrenade))
            {
                GuardSystem.Counters(guard).DoorCloses++;
                if (!fleeingGrenade) coverActiveUntil = double.NegativeInfinity;
                Record(now, fleeingGrenade ? "closedoor_nade" : "closedoor");
            }
            previousHull = curHull;
        }
        // Keep the short under-fire veto independent of the longer sweep.
        if (!float.IsNaN(lastVitality) && guard.Vitality < lastVitality - 0.5f) lastDamagedAt = now;
        if (!float.IsNaN(lastVitality) && guard.Vitality < lastVitality - 3.5f)
            lastCombatAt = now;
        if (!float.IsNaN(lastVitality) && guard.Vitality < lastVitality - 2f && Visible == null && now >= lastHitTurnAt + 0.6 &&
            guard.LastAttacker is { Removed: false } attacker && attacker != guard && GuardSystem.IsHostile(guard, attacker) && !ai.IsFriendly(attacker))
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
                    GuardSystem.Counters(guard).OrdReports++;
                }
                reportAt = now + 1.25;
            }
            GuardSystem.Counters(guard).HitTurns++;
            Record(now, $"hitturn dir={dir}");
        }
        lastVitality = guard.Vitality;
        if (now >= scanAt)
        {
            if (Policy.Tier >= 6) role = GuardCombatTactics.Role(guard);
            scanAt = now + 0.12 + guard.ID % 7 * 0.009;
            anotherResponding = false;
            Breach?.Heat.Prune(now);
            float best = float.MaxValue;
            Character? pendingContact = null;
            var scope = GuardOptics.HeldScope(guard, powered: true, previousAim);
            Hull? clueHullFocus = Cue != CueKind.None && now - clueTime < 5.5 && clue.Sub == guard.Submarine
                ? Hull.FindHull(clue.World, guard.CurrentHull) : null;
            float helmetRange = GuardSenses.PrepareOptics(guard, Cue != CueKind.None && now - clueTime < 5.5, clueHullFocus);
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
                    bool sameSquadDown = GuardSystem.IsManagedTeam(c) && GuardSystem.SameSquad(guard, c);
                    if ((Breach != null || sameSquadDown) && GuardSenses.CanSee(guard, c, includeIncapacitated: true))
                    {
                        var downPlace = GuardPlace.At(c.Submarine, c.WorldPosition);
                        Breach?.Heat.Protect(c.ID, downPlace, now);
                        if (sameSquadDown && GuardSystem.WithinAlertZone(guard, this, c.WorldPosition, c.CurrentHull) &&
                            GuardSystem.TryMarkDownReported(c.ID))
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
                                GuardSystem.Counters(guard).OrdReports++;
                            }
                            GuardSystem.Counters(guard).BuddyDownAlerts++;
                            GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.BuddyDown);
                            Record(now, $"buddydown {c.ID}");
                        }
                    }
                    else if (!c.IsDead && GuardSystem.IsHostile(guard, c) && !ai.IsFriendly(c) &&
                             GuardSenses.CanSee(guard, c, includeIncapacitated: true))
                    {
                        GuardSystem.MarkBloodRush(guard, GuardPlace.At(c.Submarine, c.WorldPosition));
                    }
                    continue;
                }
                float distance = Vector2.DistanceSquared(guard.WorldPosition, c.WorldPosition);
                if (!GuardSenses.CanSee(guard, c))
                {
                    if (distance < nearestHeat && c.Enabled && !c.Params.HideInThermalGoggles &&
                        GuardSystem.IsHostile(guard, c) && !ai.IsFriendly(c) &&
                        GuardSystem.WithinAlertZone(guard, this, c.WorldPosition, c.CurrentHull) &&
                        (distance < helmetRange * helmetRange || scope.Covers(guard,c.WorldPosition - guard.WorldPosition)))
                    {
                        heat = c;
                        nearestHeat = distance;
                    }
                    continue;
                }
                if (Breach != null && (ai.IsFriendly(c) || !GuardSystem.IsHostile(guard, c)))
                    Breach.Heat.Protect(c.ID,GuardPlace.At(c.Submarine,c.WorldPosition),now);
                if (GuardSystem.IsHostile(guard, c) && Visible == null)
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
            lastCombatAt = now;
            lostAt = double.NegativeInfinity;
            loot = null;
            waitingAt = null;
            entryGrenade = null;
            holdUntil = 0;
            perch = null;
            clue = GuardPlace.At(Visible.Submarine, Visible.WorldPosition);
            Cue = CueKind.LastSeen;
            Breach?.Heat.SeeHostile(clue,now);
            GuardSystem.MarkCombatHeat(Visible.CurrentHull, GameMain.GameSession.RoundDuration);
            float rushHp = GuardSystem.Tactics(guard).BloodRushHpRatio;
            if (!GuardSystem.SparringMode && !PressureExempt)
            {
                LocalPlayers = GuardSystem.CountLocalPlayers(Visible.Submarine, Visible.WorldPosition, Visible);
                rushHp = GuardCombatPolicy.EffectiveBloodRushHpRatio(false, LocalPlayers, rushHp);
            }
            if (GuardCombatPolicy.ShouldBloodRush(Visible.IsIncapacitated,
                Visible.Vitality / MathF.Max(1f, Visible.MaxVitality), Visible.Bleeding, scannedBleeding, rushHp))
                GuardSystem.MarkBloodRush(guard, clue);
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
        bool SafetySelected() => manager.CurrentObjective is AIObjectiveFindSafety safety &&
            safety.Priority >= AIObjectiveManager.EmergencyObjectivePriority;
        environmentalEmergency = SafetySelected() || Visible != null && NeedsSafety();
        bool preUrgent = Trial == null && Duty != null && environmentalEmergency;
        bool peacefulIdle = Trial == null && !IsAlert;
        if (!peacefulIdle)
        {
            yieldedToIdle = false;
            idleStalledSince = -1;
        }
        if (Trial != null)
        {
            next = Trial.Decide(observation, next, Policy.RecentLosses, Vector2.Distance(guard.WorldPosition, clue.World),
                Vector2.Distance(guard.WorldPosition, post.World), Vector2.Distance(clue.World, post.World), lastMotion);
        }
        else if (peacefulIdle)
        {
            // Pure peaceful outpost state: yield to vanilla non-combat AI so NPCs heal/walk/idle naturally;
            // any hostile sight, sound, thermal, radio report, hit or commander order wakes neural AI on frame 0.
            Breach?.Cancel();
            perch = null;
            ai.AutoFaceMovement = true;
            guard.ClearInput(InputType.Aim);
            guard.ClearInput(InputType.Shoot);
            next = GuardAction.Guard;
        }
        else if (Duty != null)
        {
            double time = GameMain.GameSession.RoundDuration;
            Duty.Route?.Observe(guard.CurrentHull, time, Station);
            if (preUrgent)
            {
                if (Duty.Route?.Brain != null) GuardSystem.Counters(guard).SafetySkips++;
            }
            else if (!(Station is { Role: StationRole.Ordinary, Busy: true }))
                next = Duty.Decide(observation, next, clue, Policy.RecentLosses, Station,
                    expandedSearch: PostCombatSweep && Cue == CueKind.None);
        }
        bool registerCombat = GuardSystem.RegisterCombat(this);
        if (registerCombat) UpdateRegisteredCombat(manager,next);
        // Releasing a registered objective may select FindSafety. Private combat yields too.
        environmentalEmergency |= SafetySelected();
        bool urgent = environmentalEmergency;
        if (movement.Active && (urgent || Visible == null && NeedsSafety()))
            CancelMovement(true);
        if (urgent && Trial == null && Duty?.Route?.Brain is { Started: true })
            GuardSystem.Counters(guard).SameFrameSafetyYield++;
        bool neuralSector = Duty?.Route?.Brain is { IsSector: true };
        if (Trial == null && !peacefulIdle && Station?.Step(observation,next,clue,urgent,neuralSector,
            neuralSector ? Duty!.Route!.Directive : -1, neuralSector ? Duty!.Route!.CurrentGoalHull : null) is { } order) next = order;
        if (Trial == null)
            Duty?.Route?.Broadcast(!urgent && next == GuardAction.Patrol && Duty.Relay?.Inspecting != true &&
                Station?.Busy != true && Station?.Destination == null, GameMain.GameSession.RoundDuration);
        if (next != GuardAction.Engage || urgent) ResetStaggeredBurst();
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
                GuardSystem.Counters(guard).OrdReports++;
            }
            reportAt = now + 1.25;
        }
        GuardSystem.QuerySquadTempo(guard, out int aliveSquad, out int peakSquad, out var nearestBuddy,
            out bool rushOn, out var rushTarget);
        float selfHpRatio = guard.Vitality / MathF.Max(1f, guard.MaxVitality);
        bloodRushActive = rushOn && GuardCombatPolicy.CanParticipateBloodRush(IsSniper, selfHpRatio,
            (float)GuardCombatTactics.AmmoRatio(guard), fleeingGrenade, IsTakingCover, GuardSystem.Tactics(guard));
        if (bloodRushActive && Visible == null && Cue == CueKind.None && rushTarget.Sub == guard.Submarine)
            Hear(CueKind.Report, rushTarget);

        if (Trial == null && !GuardSystem.SparringMode && (urgent || Action == GuardAction.Guard))
            DismissIntruders(manager, peacefulIdle);
        if (!urgent && TryFleeGrenade())
        {
            CancelMovement(true);
            FinishWeapon(false);
            evadingSensory = false;
            doubleStackCrouching = false;
            return false;
        }
        bool onStairs = guard.AnimController.Stairs != null;
        if (urgent || moveReason == MoveReason.Grenade ||
            moveReason == MoveReason.Cover && !IsTakingCover ||
            moveReason == MoveReason.Landing && (AtMoveGoal || !onStairs && !guard.IsClimbing && moveNode == null || Action == GuardAction.Guard) ||
            Visible != null && moveReason is MoveReason.Flash or MoveReason.Smoke)
            EndManeuver();
        if (urgent)
        {
            fleeingGrenade = false;
            evadingSensory = false;
            Breach?.Cancel();
            ReleaseCombat();
            return true;
        }
        if (TryEvadeSensory())
        {
            Breach?.Cancel();
            CancelMovement(true);
            FinishWeapon(false);
            doubleStackCrouching = false;
            return false;
        }
        if (moveReason is MoveReason.Flash or MoveReason.Smoke) EndManeuver();
        bool obstacles = Breach != null && Trial == null && !onStairs && (Visible != null || !NeedsSafety());
        if (obstacles)
        {
            Hull? focus = Cue != CueKind.None && now - clueTime < 5.5 && clue.Sub == guard.Submarine
                ? Hull.FindHull(clue.World, guard.CurrentHull) : null;
            Breach!.HelmetRange = GuardSenses.PrepareOptics(guard, Cue != CueKind.None && now - clueTime < 5.5, focus);
            Breach.Scope = GuardOptics.HeldScope(guard,powered:true,previousAim);
        }
        if (!obstacles || (Visible != null ? Action is not (GuardAction.Aim or GuardAction.Engage) :
            Duty == null || Action is not (GuardAction.Investigate or GuardAction.Patrol)))
            Breach?.Cancel();
        if (peacefulIdle) ResumePeace(manager);
        if (Visible == null && !peacefulIdle && (Action is GuardAction.Hold or GuardAction.Search || now < holdUntil) &&
            TryLeaveStairs()) return false;
        if (Visible == null && !guard.LockHands && !guard.BothHandsDisabled && guard.CurrentHull is { } here)
        {
            if (now >= nextHazardSealAt)
            {
                nextHazardSealAt = now + 1.2;
                if ((Duty?.Route?.Brain?.ShouldCloseDoor(0.3, 1.0, false, 0.0) ?? true) &&
                    GuardCombatTactics.TrySealHazardDoor(guard, here))
                {
                    GuardSystem.Counters(guard).HazardSeals++;
                    GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.HazardSeal);
                }
            }
            if (!peacefulIdle && now < holdUntil) { ai.SteeringManager.Reset(); return false; }
            if (!peacefulIdle && !onStairs && TrySuppress(here,deltaTime)) return false;
            if (!peacefulIdle && obstacles)
            {
                EvaluateCombatHead(allowThermal: thermalRange > 0f && Cue != CueKind.None && now - clueTime < 4.0);
                if (Breach!.TryHeat(now,deltaTime,neuralCombatAction)) return false;
            }
            if (GuardCombatPolicy.ShouldHeal(Policy.Tier,now,nextTreatment,false,
                guard.Vitality / Math.Max(guard.MaxVitality,1),guard.Bleeding, GuardSystem.Tactics(guard)))
            {
                nextTreatment = now + 6;
                if (GuardCombatTactics.Heal(guard)) GuardSystem.Counters(guard).SelfHeals++;
            }
            if ((!peacefulIdle || manager.CurrentObjective is AIObjectiveIdle) && TryScavenge(here)) return false;
            if (Action == GuardAction.Hold && Station?.Overwatch is { } watch)
            {
                HoldSight(watch.WorldPosition);
                return false;
            }
            if (Action == GuardAction.Investigate && IsSniper && clue.Sub == here.Submarine &&
                Hull.FindHull(clue.World,here) is { } target)
            {
                var room = HunterPatrol.Overwatch(guard,target);
                if (room != target && (room == here || Station?.IsRoomBlocked(room) != true))
                {
                    if (perch != room)
                    {
                        GuardSystem.Counters(guard).SniperOverwatch++;
                        GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.SniperOverwatch);
                    }
                    perch = room;
                    if (room == here) { HoldSight(clue.World); return false; }
                    Seek(room.WorldPosition);
                    return false;
                }
            }
            else if (now - clueTime >= 5.5) perch = null;
            if (Trial == null && Cue == CueKind.None && Action == GuardAction.Patrol &&
                GuardCombatPolicy.IsLastStand(aliveSquad, peakSquad, selfHpRatio))
            {
                if (now - lastStandAlertAt >= 20.0)
                {
                    lastStandAlertAt = now;
                    GuardSystem.Counters(guard).LastStands++;
                    GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.LastStand);
                }
                if (aliveSquad == 2 && nearestBuddy?.CurrentHull is { } buddyHull && buddyHull != here &&
                    GuardSystem.WithinAlertZone(guard, this, nearestBuddy.WorldPosition, buddyHull) &&
                    WithinPost(nearestBuddy.WorldPosition, buddyHull) &&
                    Station?.IsRoomBlocked(buddyHull) != true)
                {
                    Seek(GuardSystem.SparringMode ? buddyHull.WorldPosition : nearestBuddy.WorldPosition);
                    return false;
                }
            }
        }
        if (Action == GuardAction.Guard)
        {
            Cue = CueKind.None;
            doubleStackCrouching = false;
            // Retain all native non-combat behavior (idle, heal, rescue, safety), never native combat targeting.
            return manager.CurrentObjective is not AIObjectiveCombat;
        }
        if (Visible != null && (Action is GuardAction.Aim or GuardAction.Engage ||
            (Action == GuardAction.Notice && HoldingInstantWeapon())))
        {
            if (!registerCombat)
                combat ??= new AIObjectiveCombat(guard, Visible, AIObjectiveCombat.CombatMode.Offensive, manager);
            if (combat == null || combat.Abandon || combat.IsCompleted) { ReleaseCombat(); return false; }
            UpdateCombatTactics();
            approachDoor = false;
            var motion = guard.AnimController.TargetMovement;
            if (obstacles && (Action is GuardAction.Aim or GuardAction.Engage) && !IsTakingCover &&
                moveReason != MoveReason.Landing && !guard.InWater && !fireLane.Repositioning(now) &&
                GuardCombatPolicy.CanAimAtWindow(guard.IsClimbing, motion.X, motion.Y,
                    combat.Mode == AIObjectiveCombat.CombatMode.Retreat) &&
                pending != GuardCombatAction.Melee && ApproachingWithBlade() == null &&
                combat.seekWeaponObjective == null && combat.seekAmmunitionObjective == null &&
                Breach!.Window(Visible, now, deltaTime, Duty?.Route?.Brain, out approachDoor))
            {
                combat.isMoving = SteerCombat(combat, deltaTime, firingAtBarrier: true);
                RememberCombatAim(Visible);
                return false;
            }
            Breach?.Cancel();
            if (!registerCombat) combat.Update(deltaTime);
            combat.TryComplete(deltaTime);
            firstCombatAct = false;
            if (combat.Enemy == Visible && combat.seekWeaponObjective == null && combat.seekAmmunitionObjective == null)
                RememberCombatAim(Visible);
            // Act omits Move while the weapon/ammunition objective owns navigation.
            if (moveReason != MoveReason.Collect &&
                (combat.seekWeaponObjective != null || combat.seekAmmunitionObjective != null))
            {
                BeginCombatMove(MoveReason.Collect);
                StandUp();
            }
            return false;
        }
        cover.Clear();
        if (moveReason == MoveReason.Cover) EndManeuver();
        doubleStackCrouching = false;
        if (Action == GuardAction.Notice) { ai.SteeringManager.Reset(); return false; }
        Vector2 destination = Action switch
        {
            GuardAction.Return => Duty?.Post.World ?? post.World,
            GuardAction.Patrol => Station?.WaypointPosition ?? Duty!.Destination,
            _ => clue.World
        };
        if (Action == GuardAction.Investigate && clue.Sub == guard.Submarine &&
            Hull.FindHull(clue.World, guard.CurrentHull) is { } invRoom &&
            (GuardSystem.IsHotspotSaturated(guard, invRoom) ||
             invRoom != guard.CurrentHull && Station?.IsRoomBlocked(invRoom) == true))
        {
            Breach?.Cancel();
            HoldSight(clue.World);
            return false;
        }
        if (Action is GuardAction.Return or GuardAction.Investigate or GuardAction.Patrol)
        {
            if (moveReason == MoveReason.Landing) EndManeuver();
            if (!onStairs && Policy.Tier >= 8 && Action != GuardAction.Return && TryEntry(destination,deltaTime)) return false;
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
                indoors.SteeringSeek(sim, 1f, startNodeFilter: startNodeFilter ??= indoors.IsStartNodeOnCharactersSide,
                    checkVisiblity: false);
                bool newPath = !ReferenceEquals(previousPath, indoors.CurrentPath);
                if (obstacles && Duty != null && targetSub == guard.Submarine &&
                    Action is GuardAction.Patrol or GuardAction.Investigate &&
                    Breach!.Route(destination,indoors,newPath,now,deltaTime,
                        (Cue == CueKind.LastSeen && now - lostAt < 4.0) || bloodRushActive,Duty.Route?.Brain)) return false;
                if (Action == GuardAction.Patrol && Trial == null)
                    Duty?.Route?.Brain?.AfterSeek(indoors, newPath, Station);
            }
            else { ai.SteeringManager.SteeringSeek(sim); }
            Breach?.Cancel();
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
    private bool WithinPost(Vector2 target, Hull? room)
    {
        var home = Duty?.Post ?? Station?.Post ?? post;
        return GuardSystem.WithinPostAlertZone(guard, Duty?.Home ?? Station?.Home, home.World, target, room);
    }

    private void Seek(Vector2 point)
    {
        StandUp();
        ai.AutoFaceMovement = true;
        Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(point,guard.Submarine,guard.Submarine);
        if (ai.SteeringManager is IndoorsSteeringManager indoors)
            indoors.SteeringSeek(sim,1f,startNodeFilter: startNodeFilter ??= indoors.IsStartNodeOnCharactersSide,
                nodeFilter: moveReason == MoveReason.Landing && guard.IsClimbing ? landingFilter ??= SafeLadderNode : null,
                checkVisiblity:false);
        else ai.SteeringManager.SteeringSeek(sim);
    }

    private void HoldSight(Vector2 point)
    {
        if (Visible == null && TryLeaveStairs()) return;
        ai.SteeringManager.Reset();
        ai.AutoFaceMovement = false;
        guard.AnimController.TargetDir = point.X >= guard.WorldPosition.X ? Direction.Right : Direction.Left;
        guard.CursorPosition = point - (guard.Submarine?.Position ?? Vector2.Zero);
        guard.SetInput(InputType.Aim,false,true);
    }

    private MeleeWeapon? ApproachingWithBlade() =>
        combat?.WeaponComponent is MeleeWeapon knife && Visible != null &&
        guard.CurrentHull != null && guard.CurrentHull == Visible.CurrentHull &&
        Math.Abs(Visible.WorldPosition.Y - guard.WorldPosition.Y) <= knife.Range ? knife : null;

    internal bool SteerCombat(AIObjectiveCombat objective, float dt, bool firingAtBarrier = false)
    {
        // P0 has already driven this tick. Never let a second objective overwrite it.
        if (environmentalEmergency || fleeingGrenade || evadingSensory) return true;
        if (Visible is not { } target)
        {
            BeginCombatMove(MoveReason.Hold);
            StandUp();
            return false;
        }
        bool retreating = objective.Mode == AIObjectiveCombat.CombatMode.Retreat;
        if (guard.IsClimbing && retreating) return SeekLadderLanding(dt);
        if (IsTakingCover)
        {
            PlanMove(MoveReason.Cover, target.WorldPosition, 140f);
            DriveManeuver();
            return !AtMoveGoal;
        }

        var here = guard.CurrentHull;
        var delta = target.WorldPosition - guard.WorldPosition;
        int dir = delta.X >= 0 ? 1 : -1;
        bool sameHull = here == target.CurrentHull;
        var cfg = GuardSystem.Tactics(guard);
        var blade = firingAtBarrier ? null : pending == GuardCombatAction.Melee ?
            requestedWeapon?.GetComponent<MeleeWeapon>() : objective.WeaponComponent as MeleeWeapon;
        var anim = guard.AnimController;
        bool local = sameHull && (anim.InWater || MathF.Abs(delta.Y) <= 80f);
        // Count only failed shot checks, never wind-up, reload, burst spacing or waiting for a firing slot.
        bool reposition = fireLane.Update(now, dt, moveReason == MoveReason.Hold && (guard.IsClimbing || !local) &&
            (firingAtBarrier ? Breach?.ShotBlocked == true :
                objective.Weapon is { } gun && !GuardCombatTactics.IsGrenadeWeapon(gun) &&
                (blockedGun == gun || objective.isAimBlocked && objective.WeaponComponent is RangedWeapon)));
        RangeMove move = RangeMove.Hold;
        if (blade != null && !guard.IsClimbing)
        {
            move = GuardCombatPolicy.CombatRangeMove(CombatWeapon.Melee, sameHull, delta.X, delta.Y,
                0f, cfg, blade.Range, anim.InWater);
            if (move != RangeMove.Seek && GuardBarrier.Trace(guard, target.WorldPosition, out _)) move = RangeMove.Seek;
            if (swinging || blade.Hitting || move == RangeMove.Hold)
            {
                lastApproachProgress = now;
                approachDistance = float.PositiveInfinity;
                BeginCombatMove(MoveReason.Hold);
                StandUp();
                HoldSight(target.WorldPosition);
                return false;
            }
        }
        // A locked landing can outlive the last frame of stair contact.
        if (!guard.IsClimbing && (anim.Stairs != null || !anim.InWater) && TryLeaveStairs()) return true;
        if (guard.IsClimbing)
        {
            var ladderWeapon = objective.Weapon;
            bool hold = firingAtBarrier && !reposition;
            if (!firingAtBarrier && !reposition && blade == null && !guard.LockHands && !guard.BothHandsDisabled &&
                GuardCombatPolicy.ShouldHoldLadder(IsSniper ? CombatWeapon.Sniper : CombatWeapon.Gun,
                    delta.X, delta.Y, !approachDoor, retreating) &&
                !GuardBarrier.Trace(guard, target.AnimController.MainLimb.WorldPosition, out _))
            {
                // TryArm precedes Move, but the previous isMoving can still have deferred Equip by one frame.
                hold = ladderWeapon != null
                    ? ladderWeapon == loadedGun || !GuardCombatTactics.IsGrenadeWeapon(ladderWeapon) &&
                      ladderWeapon.GetComponent<RangedWeapon>() != null && GuardCombatTactics.HasLoadedRound(ladderWeapon)
                    : GuardCombatPolicy.WaitingForFirstArm(firstCombatAct, objective.checkWeaponsTimer) &&
                      GuardCombatTactics.HasOtherLoadedFirearm(guard, null);
            }
            if (hold)
            {
                BeginCombatMove(MoveReason.Hold);
                StandUp();
                ai.AutoFaceMovement = false;
                guard.AnimController.TargetDir = dir >= 0 ? Direction.Right : Direction.Left;
                return false;
            }
            if (!CanPursue(target)) return SeekLadderLanding(dt);
            // Keep the indoor path's ladder nodes until the engine steps off the ladder.
            BeginCombatMove(MoveReason.Pursuit);
            Seek(target.WorldPosition);
            return true;
        }

        bool flat = here != null && anim.OnGround && !anim.InWater;
        if (blade != null)
        {
            if (!flat) move = RangeMove.Seek;
            if (pending == GuardCombatAction.Melee)
            {
                float distance = delta.Length();
                if (distance < approachDistance - 5)
                {
                    lastApproachProgress = now;
                    approachDistance = distance;
                }
                // Only abandon a blocked approach. A slow equip or swing has no resample deadline.
                if (now - lastApproachProgress > 1.25)
                {
                    RejectWeapon();
                    BeginCombatMove(MoveReason.Hold);
                    StandUp();
                    return false;
                }
            }
        }
        else if (flat && Policy.Tier >= 6 && anim is HumanoidAnimController human && TrySpace(here!, human, dir))
            move = RangeMove.BackStep;
        else if (firingAtBarrier)
            move = reposition && !local ? RangeMove.Seek : RangeMove.Hold;
        else
        {
            var weapon = objective.Weapon;
            bool grenade = GuardCombatTactics.IsGrenadeWeapon(weapon);
            bool loaded = !grenade && weapon != null && GuardCombatTactics.InHand(guard, weapon) &&
                (weapon == loadedGun || weapon.GetComponent<RangedWeapon>() != null && GuardCombatTactics.HasLoadedRound(weapon));
            var kind = grenade ? CombatWeapon.Grenade : !loaded ? CombatWeapon.Empty :
                IsSniper ? CombatWeapon.Sniper : CombatWeapon.Gun;
            if (loaded && (approachDoor || reposition && !local))
                move = RangeMove.Seek;
            else if (flat && Policy.Tier >= 6 && loaded && TryShootingMove(here!, sameHull, delta, dir, out var shot))
                move = shot;
            else
            {
                float behind = here == null ? float.PositiveInfinity :
                    dir > 0 ? guard.WorldPosition.X - here.WorldRect.X : here.WorldRect.Right - guard.WorldPosition.X;
                bool clearShot = !local && !approachDoor && kind is CombatWeapon.Gun or CombatWeapon.Sniper &&
                    !GuardBarrier.Trace(guard, target.AnimController.MainLimb.WorldPosition, out _);
                move = GuardCombatPolicy.CombatRangeMove(kind, sameHull, delta.X, delta.Y, behind, cfg,
                    swimming: anim.InWater, clearShot: clearShot);
            }
        }

        if (move == RangeMove.Seek && !CanPursue(target))
            move = reposition && flat && blade == null ? RangeMove.BackStep : RangeMove.Hold;
        if (move == RangeMove.BackStep && !anim.InWater && (!flat || !GuardBarrier.CanStepBack(guard, dir)))
            move = RangeMove.Hold;
        bool moving = true;
        switch (move)
        {
            case RangeMove.Seek:
                BeginCombatMove(MoveReason.Pursuit);
                Seek(target.WorldPosition);
                break;
            case RangeMove.BackStep when anim.InWater:
                BeginCombatMove(MoveReason.SwimAway);
                Seek(guard.WorldPosition - (delta.LengthSquared() > 1f ? Vector2.Normalize(delta) : Vector2.UnitX) * 120f);
                break;
            case RangeMove.BackStep:
            case RangeMove.Advance:
                BeginCombatMove(MoveReason.Step);
                ai.AutoFaceMovement = false;
                ai.SteeringManager.SteeringManual(dt, new Vector2(move == RangeMove.Advance ? dir : -dir, 0));
                break;
            default:
                BeginCombatMove(MoveReason.Hold);
                ai.AutoFaceMovement = false;
                moving = false;
                break;
        }
        if (blade == null && move != RangeMove.Seek) ApplyDoubleStackCrouch();
        else if (doubleStackCrouching) StandUp();
        return moving;
    }

    private bool CanPursue(Character target) => CanPursue(target.WorldPosition, target.CurrentHull);

    // Landing goals are revalidated each tick and are always in this room or a connected neighbor.
    private bool SafeLadderNode(PathNode node) => node.Waypoint.CurrentHull is { } room &&
        (room == guard.CurrentHull || room == moveHull);

    private bool SeekLadderLanding(float dt)
    {
        PlanMove(MoveReason.Landing, ReadOnlySpan<(float, float)>.Empty, 0f);
        var anim = guard.AnimController;
        if (moveNode == null || moveHull == guard.CurrentHull &&
            Vector2.DistanceSquared(guard.WorldPosition, moveGoal.World) <= 64f * 64f)
        {
            // A ladder-only shaft can lack a walkable waypoint. Check the hull below before descending.
            float height = anim.GetHeightFromFloor();
            var floor = guard.WorldPosition - Vector2.UnitY * ConvertUnits.ToDisplayUnits(MathF.Max(0, height));
            bool safeFloor = Hull.FindHull(floor, guard.CurrentHull) is { } room &&
                !IsAvoidHullHazardous(room) && CanPursue(floor, room);
            if (GuardCombatPolicy.CanLeaveLadder(safeFloor, anim.IsAboveFloor, height, anim.ImpactTolerance))
            {
                EndManeuver();
                guard.StopClimbing();
                return false;
            }
            if (moveNode == null)
            {
                ai.SteeringManager.Reset();
                if (safeFloor && height > 0) ai.SteeringManager.SteeringManual(dt, -Vector2.UnitY);
                else if (guard.SelectedSecondaryItem is { } ladder)
                {
                    var top = new Vector2(guard.WorldPosition.X, ladder.WorldRect.Y - 8f);
                    if (top.Y > guard.WorldPosition.Y && Hull.FindHull(top, guard.CurrentHull) is { } upper &&
                        !IsAvoidHullHazardous(upper) && CanPursue(top, upper))
                        ai.SteeringManager.SteeringManual(dt, Vector2.UnitY);
                }
                return true;
            }
        }
        DriveManeuver();
        return true;
    }

    private bool CanPursue(Vector2 point, Hull? room)
    {
        if (room != null && room != guard.CurrentHull && (room.FireCount > 0 ||
            room.LethalPressure > 0 && !guard.IsProtectedFromPressure || Station?.IsRoomBlocked(room) == true))
            return false;
        return GuardSystem.WithinAlertZone(guard, this, point, room) &&
            WithinPost(point, room) && !GuardSystem.IsHotspotSaturated(guard, room, pursuing: true);
    }

    private void BeginCombatMove(MoveReason reason)
    {
        if (moveReason != reason)
        {
            ResetManeuverPath();
            moveReason = reason;
            moveNode = null;
            moveHull = null;
        }
        else ai.SteeringManager.Reset();
    }

    private bool TrySpace(Hull here, HumanoidAnimController human, int dir)
    {
        float x = guard.WorldPosition.X, y = guard.WorldPosition.Y;
        if (now >= spacingRetry)
        {
            int crowd = 0;
            bool hasFront = false, stacked = false, later = false;
            float otherX = x;
            foreach (var ally in Character.CharacterList)
            {
                if (ally == guard || ally.Removed || ally.CurrentHull != here || ally.IsIncapacitated ||
                    !GuardSystem.SameSquad(guard,ally) || !GuardSystem.IsGuardEngaging(ally)) continue;
                float ax = ally.WorldPosition.X;
                if (Math.Abs(ally.WorldPosition.Y - y) >= 60 || Math.Abs(ax - x) >= 70) continue;
                crowd++;
                float behind = (ax - x) * dir;
                if (behind < 0 || behind == 0 && guard.ID <= ally.ID) continue;
                if (!hasFront || behind < (otherX - x) * dir)
                {
                    hasFront = true;
                    otherX = ax;
                    later = guard.ID > ally.ID;
                    stacked = !human.Crouching && (ally.IsKeyDown(InputType.Crouch) ||
                        ally.AnimController is HumanoidAnimController { Crouching: true });
                }
            }
            if (hasFront)
            {
                bool areaThreat = crowd == 1 && GuardCombatTactics.IsAreaThreat(Visible);
                float offset = GuardCombatPolicy.SpacingOffset(Policy.Tier,x,otherX,dir,later,stacked,
                    here.WorldRect.X + 45,here.WorldRect.Right - 45,crowd,areaThreat);
                if (offset != 0)
                {
                    spacingRoom = here;
                    spacingX = x + offset - here.WorldPosition.X;
                    spacingUntil = now + .85;
                    spacingRetry = now + 1.8;
                    GuardSystem.Counters(guard).AntiStacks++;
                }
            }
        }
        if (spacingRoom == here && now < spacingUntil)
        {
            float dx = here.WorldPosition.X + spacingX - x;
            if (Math.Abs(dx) > 18 && dx * dir < 0) return true;
            spacingRoom = null;
        }
        return false;
    }

    private bool TryShootingMove(Hull here, bool sameHull, Vector2 delta, int dir, out RangeMove move)
    {
        float x = guard.WorldPosition.X;
        var action = GuardCombatPolicy.ShootingMove(neuralCombatAction, sameHull, delta.X, delta.Y,
            dir > 0 ? here.WorldRect.Right - x : x - here.WorldRect.X);
        move = RangeMove.Hold;
        if (action == GuardCombatAction.None) return false;
        if (action == GuardCombatAction.ShootPush)
        {
            move = RangeMove.Advance;
            CombatSteering = dir;
            GuardSystem.Counters(guard).CombatPushFrames++;
        }
        else
        {
            CombatSteering = 0;
            if (neuralCombatAction == GuardCombatAction.ShootPush) GuardSystem.Counters(guard).CombatStopFrames++;
            else GuardSystem.Counters(guard).CombatHoldFrames++;
        }
        return true;
    }

    private void UseAt(Item item, Vector2 point, float dt, Hull? room = null)
    {
        ai.SteeringManager.Reset();
        ai.AutoFaceMovement = false;
        if (!GuardCombatTactics.Aligned(guard,item,point,dt) ||
            room == null && GuardBarrier.ShotLine(guard,item,point).Count != 0) return;
        SpecialUse = item;
        throwingAt = room;
        try { item.Use(dt,guard); }
        finally { SpecialUse = null; throwingAt = null; }
    }

    private bool TrySuppress(Hull here, float dt)
    {
        if (Policy.Tier < 6 || Cue != CueKind.LastSeen || guard.Submarine == null || lastLoss.Sub != guard.Submarine ||
            Hull.FindHull(lastLoss.World,here) is not { } room) return false;
        EvaluateCombatHead();
        if (neuralCombatAction != GuardCombatAction.None && neuralCombatAction != GuardCombatAction.Suppress) return false;
        bool throughSmoke = GuardSenses.LineInSmoke(guard.WorldPosition, lastLoss.World) ||
            guard.CharacterHealth.GetAfflictionStrengthByIdentifier("m18_smoke".ToIdentifier()) > 0.05f;
        var cfg = GuardSystem.Tactics(guard);
        double maxLoss = throughSmoke ? Math.Max(cfg.SuppressWindow, 2.5) : cfg.SuppressWindow;
        double maxBurst = throughSmoke ? 1.8 : 0.6;
        if (now - lostAt >= maxLoss || now - burstAt >= maxBurst) return false;
        for (int i = 0; i < 2; i++)
        {
            if (GuardCombatTactics.Hand(guard,i) is not { } gun) continue;
            int rounds = GuardCombatTactics.Ammunition(gun,out int capacity);
            if (!GuardCombatPolicy.Suppress(Policy.Tier,Visible != null,Cue,now-lostAt,now-burstAt,rounds,capacity,
                rounds > 0 && GuardCombatTactics.ClearLine(guard,lastLoss.World,room,false), cfg, throughSmoke)) continue;
            burstAt = Math.Min(burstAt,now);
            Breach?.Cancel();
            Vector2 aimPoint = lastLoss.World;
            if (throughSmoke)
            {
                // Coarse blind-fire bursts toward the last seen point through smoke; never tracks subsequent movement.
                int pulse = (int)((now - burstAt) / 0.32);
                if (pulse % 2 != 0) { HoldSight(aimPoint); return true; }
                float jitter = ((guard.ID * 31 + pulse * 17) % 7 - 3) * 12f;
                aimPoint += new Vector2(jitter, jitter * 0.5f);
                if (jitter != 0 && (Hull.FindHull(aimPoint,room) != room ||
                    !GuardCombatTactics.ClearLine(guard,aimPoint,room,false))) return false;
            }
            UseAt(gun,aimPoint,dt);
            return true;
        }
        return false;
    }

    internal void Stagger()
    {
        if (now >= nextStagger)
        {
            GuardSystem.Counters(guard).GrenadeStaggers++;
            nextStagger = now + 1;
        }
    }

    internal void BeginThrow(Item item, Hull room)
    {
        pendingThrow = item;
        pendingRoom = room;
        GuardSystem.GrenadeThrown(guard,room,pending:true);
    }

    internal void Thrown(Item item)
    {
        Released(item);
        if (item != pendingThrow || pendingRoom == null) return;
        GuardSystem.GrenadeThrown(guard,pendingRoom);
        pendingThrow = null;
        pendingRoom = null;
    }

    private bool TryEntry(Vector2 destination, float dt)
    {
        if (IsSniper || now - lastDamagedAt < 2.5 || now < entryRetry || guard.LockHands || guard.BothHandsDisabled || guard.CurrentHull is not { } here ||
            guard.Submarine == null || clue.Sub != guard.Submarine || !GuardCombatPolicy.Confirmed(Cue,now-clueTime,visualReport) ||
            Hull.FindHull(destination,here) is not { } target || target == here || Hull.FindHull(clue.World,here) != target ||
            GuardCombatTactics.Entry(here,target) is not { } door) return false;
        float distance = Vector2.Distance(guard.WorldPosition,door.Item.WorldPosition);
        if (Action == GuardAction.Patrol && now >= syncRetry)
        {
            PatrolEntry = target;
            bool partner = GuardSystem.EntryPartner(guard,target,out bool ready);
            if (waitingAt != target) entrySince = now;
            if (GuardCombatPolicy.WaitForEntry(Policy.Tier,distance,partner,ready,now-entrySince,hit))
            {
                if (waitingAt != target) GuardSystem.Counters(guard).SyncBreaches++;
                waitingAt = target;
                Breach?.Cancel();
                ai.SteeringManager.Reset();
                return true;
            }
            if (waitingAt != null || ready && distance < 180)
            {
                waitingAt = null;
                syncRetry = now + 2;
            }
        }
        var point = target.WorldPosition;
        float range = Vector2.Distance(guard.WorldPosition,point);
        if (distance >= 220 || range is < GuardCombatPolicy.GrenadeMinSafeDist or > GuardCombatPolicy.GrenadeMaxThrowDist ||
            !GuardCombatPolicy.ClearRoom(Policy.Tier,distance,door.IsOpen || door.IsBroken,
                GuardCombatPolicy.Confirmed(Cue,now-clueTime,visualReport),GuardCombatTactics.ClearLine(guard,point,target,true),
                GuardSystem.GrenadeReady(guard,target)))
            return false;
        // A v2 guard only commits a throw on a visible, safety-checked target.
        if (WeaponHead is { Weapons: true, Fallback: false }) return false;
        if (entryGrenade == null)
        {
            entryGrenade = GuardCombatTactics.EquipGrenade(guard);
            if (entryGrenade == null) { entryRetry = now + 2; return false; }
            chargeUntil = now + 1.25;
        }
        if (now >= chargeUntil || entryGrenade.Removed ||
            GuardCombatTactics.Hand(guard,0) != entryGrenade && GuardCombatTactics.Hand(guard,1) != entryGrenade)
        {
            entryGrenade = null;
            entryRetry = now + 3;
            return false;
        }
        Breach?.Cancel();
        UseAt(entryGrenade,point,dt,target);
        return true;
    }

    private bool TryScavenge(Hull here)
    {
        if (loot == null && now < nextLoot) return false;
        Hull? danger = GuardCombatPolicy.Confirmed(Cue,now-clueTime) && clue.Sub == guard.Submarine
            ? Hull.FindHull(clue.World,here) : null;
        Item? primary = null;
        bool armed = GuardCombatTactics.Armed(guard,guard.Inventory,ref primary);
        if (!GuardCombatPolicy.CanScavenge(Visible != null,armed,here.FireCount == 0 && here.LethalPressure <= 0,
            now,loot == null ? nextLoot : 0))
        {
            loot = null;
            nextLoot = now + 4;
            return false;
        }
        if (loot == null)
        {
            nextLoot = now + 4;
            loot = GuardCombatTactics.FindLoot(guard,here,primary,danger);
            if (loot == null) return false;
            lootSince = now;
        }
        if (GuardCombatPolicy.LootExpired(now,lootSince) ||
            !GuardCombatTactics.LootPosition(guard,here,loot,danger,out var pos))
        {
            loot = null;
            nextLoot = now + 4;
            return false;
        }
        if (Vector2.DistanceSquared(guard.WorldPosition,pos) < 130*130 &&
            (loot.ParentInventory?.Owner is Character body ? guard.CanInteractWith(body) : guard.CanInteractWith(loot)))
        {
            if (GuardCombatTactics.UsefulLoot(loot,primary) && guard.Inventory.TryPutItem(loot,guard,CharacterInventory.AnySlot))
                GuardSystem.Counters(guard).Scavenges++;
            loot = null;
            nextLoot = now + 4;
            return false;
        }
        Seek(pos);
        return true;
    }

    private bool HeadingToClue(Character ally)
    {
        Vector2 direction = clue.World - ally.WorldPosition;
        return Vector2.DistanceSquared(clue.World, guard.WorldPosition) > direction.LengthSquared() &&
            Vector2.Dot(ally.AnimController.Collider.LinearVelocity, direction) > 20;
    }
    private void CancelMovement(bool danger)
    {
        if (!movement.Active) return;
        movement.Cancel(danger, ref GuardSystem.Counters(guard).Intent);
        neuralCombatAction = GuardCombatAction.None;
        nextCombatEval = now;
    }

    private void EvaluateCombatHead(bool allowThermal = false)
    {
        if (ContinueWeapon()) return;
        if (!GuardSystem.NeuralEnabledFor(guard) || Policy.Tier < 6 ||
            GuardSystem.GetCombatModel(guard) is not { } combatModel)
        {
            CancelMovement(false);
            neuralCombatAction = GuardCombatAction.None;
            return;
        }
        bool vis = Visible != null;
        if (movement.Active && (!vis || evaluatedTarget != Visible || combatModel.Movement == null || Policy.Tier != 7))
            CancelMovement(false);
        bool freshLoss = !vis && ((Cue == CueKind.LastSeen && now - lostAt < 3.0) || allowThermal);
        if (!vis && !freshLoss)
        {
            neuralCombatAction = GuardCombatAction.None;
            return;
        }
        if (now < nextCombatEval && neuralCombatAction != GuardCombatAction.None &&
            evaluatedTarget == Visible && evaluatedThermal == allowThermal) return;
        evaluatedTarget = Visible;
        evaluatedThermal = allowThermal;
        nextCombatEval = now + 0.25;

        var cfg = GuardSystem.Tactics(guard);
        float hpRatio = guard.Vitality / MathF.Max(1f, guard.MaxVitality);
        double ammoRatio = GuardCombatTactics.AmmoRatio(guard);
        var weapons = combatModel.Weapons ? GuardCombatTactics.InspectWeapons(guard, chosenGun) : default;
        bool exclusive = combatModel.Weapons && !combatModel.Fallback;
        bool hasGun = exclusive ? weapons.Load > 0 || weapons.OtherLoad > 0 :
            GuardCombatTactics.HasOtherLoadedFirearm(guard, null);
        bool hasFrag = exclusive ? weapons.Frag != null : GuardCombatTactics.HasFragGrenade(guard);
        bool hasSmoke = exclusive ? weapons.Smoke != null : GuardCombatTactics.HasSmokeGrenade(guard);
        bool underFire = GuardCombatTactics.IsUnderDirectFire(guard, Visible, now, lastDamagedAt);
        Vector2 targetPos = vis ? Visible!.WorldPosition : (allowThermal ? clue.World : lastLoss.World);
        float dist = Vector2.Distance(guard.WorldPosition, targetPos);
        Hull? targetHull = vis ? Visible!.CurrentHull : (guard.Submarine == (allowThermal ? clue.Sub : lastLoss.Sub) ? Hull.FindHull(targetPos, guard.CurrentHull) : null);
        bool diffRoom = guard.CurrentHull != null && targetHull != null && guard.CurrentHull != targetHull;
        bool clustered = vis && GuardCombatTactics.IsEnemyClustered(Visible!);
        float enemyHp = vis ? Visible!.Vitality / MathF.Max(1f, Visible!.MaxVitality) : 0.5f;
        bool inSmoke = GuardSenses.LineInSmoke(guard.WorldPosition, targetPos) ||
            guard.CharacterHealth.GetAfflictionStrengthByIdentifier(SmokeId) > 0.05f;
        int nearbyAllies = GuardCombatTactics.CountNearbyAllies(guard);

        bool allyNear = vis && GuardCombatTactics.HasAllyNearTarget(guard, Visible!);
        bool closeObs = vis && GuardCombatTactics.HasCloseObstacle(guard, Visible!);
        bool fragReady = targetHull == null || GuardSystem.GrenadeReady(guard, targetHull);
        bool smokeReady = targetHull == null || GuardSystem.SmokeReady(guard, targetHull);

        Span<double> feats = stackalloc double[24];
        feats[0] = Math.Clamp(hpRatio, 0, 1);
        feats[1] = Math.Clamp(ammoRatio, 0, 1);
        feats[2] = hasGun ? 1 : 0;
        feats[3] = hasFrag ? 1 : 0;
        feats[4] = hasSmoke ? 1 : 0;
        feats[5] = thermalRange > 0f ? 1 : 0;
        feats[6] = role == GuardTacticalRole.Assault ? 1 : 0;
        feats[7] = role == GuardTacticalRole.Sniper ? 1 : 0;
        feats[8] = role == GuardTacticalRole.Heavy ? 1 : 0;
        feats[9] = role == GuardTacticalRole.Grenadier ? 1 : 0;
        feats[10] = underFire ? 1 : 0;
        feats[11] = Math.Clamp(dist / 1000.0, 0, 1);
        feats[12] = diffRoom ? 1 : 0;
        feats[13] = clustered ? 1 : 0;
        feats[14] = Math.Clamp(enemyHp, 0, 1);
        feats[15] = inSmoke ? 1 : 0;
        feats[16] = Math.Min(1.0, nearbyAllies / 4.0);
        feats[17] = vis ? 1 : 0;

        Span<bool> legal = stackalloc bool[9];
        legal.Clear();
        legal[0] = vis;
        legal[1] = vis && hasGun;
        legal[2] = guard.CurrentHull != null;
        legal[3] = vis && GuardCombatPolicy.IsFragSafe(dist, hasFrag, allyNear, closeObs, fragReady, cfg);
        legal[4] = vis && GuardCombatPolicy.IsSmokeSafe(dist, hasSmoke, closeObs, smokeReady, cfg);
        legal[5] = !vis && hasGun && ammoRatio > 0.25 && (allowThermal || (targetHull != null &&
            GuardCombatTactics.ClearLine(guard, lastLoss.World, targetHull, false)));
        if (combatModel.Weapons)
        {
            feats[18] = weapons.Load;
            feats[19] = weapons.OtherLoad;
            feats[20] = weapons.Reserve ? 1 : 0;
            feats[21] = weapons.OtherReserve ? 1 : 0;
            feats[22] = weapons.Secondary ? 1 : 0;
            feats[23] = weapons.Melee != null ? 1 : 0;
            GuardCombatPolicy.WeaponMask(legal, vis, now >= switchReady, weapons.Load > 0,
                weapons.OtherLoad > 0, weapons.Reserve, weapons.OtherReserve,
                weapons.OtherLoad > 0 && CanCommit(weapons.Other, false), CanCommit(weapons.Melee, true),
                combatModel.Fallback);
        }
        if (!legal.Contains(true))
        {
            CancelMovement(false);
            neuralCombatAction = GuardCombatAction.None;
            return;
        }

        var brain = Duty?.Route?.Brain;
        ReadOnlySpan<double> hidden = brain != null ? brain.HiddenState : ReadOnlySpan<double>.Empty;
        uint seed = unchecked((uint)(guard.ID * 397 + (int)(now * 4)));
        int picked = combatModel.Choose(hidden, feats, legal, GuardCombatPolicy.DecisionTemperature(Policy.Tier), seed);
        if (Policy.Tier == 7 && combatModel.Movement is { } intent)
        {
            bool safe = !environmentalEmergency && !fleeingGrenade && !evadingSensory && (vis || !NeedsSafety());
            ref var stats = ref GuardSystem.Counters(guard).Intent;
            int proposal = picked;
            picked = movement.Decide(intent, proposal, vis ? Visible!.ID : -1, now, safe, feats, legal, seed, ref stats);
            if (picked != proposal && (!safe || !vis || picked is < 0 or > 2 || !legal[picked] ||
                proposal is < 0 or > 2 || !legal[proposal] || picked != (int)neuralCombatAction))
            {
                stats.Illegal++;
                CancelMovement(!safe);
                picked = proposal;
            }
        }
        var prev = neuralCombatAction;
        neuralCombatAction = picked >= 0 ? (GuardCombatAction)picked : GuardCombatAction.None;
        if (combatModel.Fallback && !combatModel.OwnsWeapon(neuralCombatAction)) requestedWeapon = null;
        if (neuralCombatAction != GuardCombatAction.None)
        {
            ref var c = ref GuardSystem.Counters(guard);
            c.CombatDecisions++;
            if (neuralCombatAction == GuardCombatAction.ThrowFrag) c.CombatFrags++;
            else if (neuralCombatAction == GuardCombatAction.ThrowSmoke) c.CombatSmokes++;
            else if (neuralCombatAction == GuardCombatAction.ShootRetreatCover) c.CombatCovers++;
            if (combatModel.OwnsWeapon(neuralCombatAction) && vis)
            {
                var previous = requestedWeapon;
                chosenGun = weapons.Gun;
                requestedWeapon = neuralCombatAction switch
                {
                    GuardCombatAction.SwitchWeapon => weapons.Other,
                    GuardCombatAction.Reload => weapons.Reserve ? weapons.Gun : weapons.Other,
                    GuardCombatAction.Melee => weapons.Melee,
                    GuardCombatAction.ThrowFrag => weapons.Frag,
                    GuardCombatAction.ThrowSmoke => weapons.Smoke,
                    _ => weapons.Gun,
                };
                if (neuralCombatAction is GuardCombatAction.SwitchWeapon or GuardCombatAction.Melee)
                {
                    pending = neuralCombatAction;
                    if (pending == GuardCombatAction.SwitchWeapon) c.SwitchDec++;
                    else
                    {
                        c.MeleeDec++;
                        approachDistance = float.PositiveInfinity;
                        lastApproachProgress = now;
                    }
                }
                if (neuralCombatAction == GuardCombatAction.Reload) c.ReloadDec++;
                if (neuralCombatAction is GuardCombatAction.ThrowFrag or GuardCombatAction.ThrowSmoke)
                    nextCombatEval = now + 1.25;
                if (combat != null && (previous != requestedWeapon || combat.Weapon != requestedWeapon ||
                    neuralCombatAction == GuardCombatAction.Reload))
                    GuardCombatTactics.TriggerWeaponReeval(combat, immediate: pending != GuardCombatAction.None);
            }
            else if (combat != null && prev != neuralCombatAction &&
                (prev is GuardCombatAction.ThrowFrag or GuardCombatAction.ThrowSmoke ||
                 neuralCombatAction is GuardCombatAction.ThrowFrag or GuardCombatAction.ThrowSmoke))
                GuardCombatTactics.TriggerWeaponReeval(combat);
        }
    }

    private void UpdateCombatTactics()
    {
        if (Visible == null) { CancelMovement(false); FinishWeapon(false); cover.Clear(); neuralCombatAction = GuardCombatAction.None; return; }
        EvaluateCombatHead();
        if (pending != GuardCombatAction.None) { cover.Clear(); return; }
        if (!ControlsWeapon && combat != null && now >= nextWeaponCheck)
        {
            nextWeaponCheck = now + 0.20;
            if (combat.Weapon is { } active)
            {
                if (GuardCombatTactics.ShouldReevaluateWeapon(guard, active, Visible, this))
                {
                    if (!GuardCombatTactics.IsGrenadeWeapon(active)) GuardSystem.Counters(guard).SidearmSwaps++;
                    GuardCombatTactics.TriggerWeaponReeval(combat, immediate: active.GetComponent<MeleeWeapon>() != null ||
                        (active.GetComponent<RangedWeapon>() != null && !GuardCombatTactics.HasLoadedRound(active)));
                }
            }
            else if (GuardCombatTactics.HasAllowedMelee(guard, Visible, neuralCombatAction))
            {
                GuardCombatTactics.TriggerWeaponReeval(combat, immediate: true);
            }
        }
        if (ApproachingWithBlade() != null)
        {
            cover.Clear();
            return;
        }
        var cfg = GuardSystem.Tactics(guard);
        bool dry = GuardCombatTactics.IsReloadingDry(guard, combat?.Weapon, out loadedGun);
        float hpRatio = guard.Vitality / MathF.Max(1f, guard.MaxVitality);
        bool wasCover = cover.Active;
        if (cover.Advance(now, dry, hpRatio, guard.Bleeding >= cfg.HeavyBleedThreshold, guard.CurrentHull != null,
            neuralCombatAction == GuardCombatAction.ShootRetreatCover, cfg))
        {
            if (!wasCover)
            {
                GuardSystem.Counters(guard).CoverDucks++;
                if (dry) GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.CoverReload);
            }
            coverActiveUntil = now + 0.8;
        }
    }

    internal void StandUp()
    {
        doubleStackCrouching = false;
        guard.ClearInput(InputType.Crouch);
        if (guard.AnimController is HumanoidAnimController h && h.Crouching) h.Crouching = false;
    }

    private void ApplyDoubleStackCrouch()
    {
        if (Visible == null || WantsSprint ||
            !GuardCombatTactics.ShouldCrouchDoubleStack(guard, Visible, GuardSystem.IsGuardEngaging))
        {
            StandUp();
            return;
        }
        if (!doubleStackCrouching)
        {
            doubleStackCrouching = true;
            GuardSystem.Counters(guard).DoubleStackCrouches++;
        }
        guard.ClearInput(InputType.Run);
        if (guard.AnimController is HumanoidAnimController human) human.Crouch();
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
            GuardSystem.Counters(guard).SensoryEvades++;
        }
        float safeDistance = 140f;
        Vector2 threat;
        if (!blinded && GuardSenses.TryGetNearestSmoke(guard, out var smokePos, out float radius, forEscape: true))
        {
            threat = smokePos;
            safeDistance = radius + 64f;
        }
        else threat = Cue != CueKind.None ? clue.World : guard.WorldPosition + new Vector2(guard.AnimController.Dir * 240f, 0f);
        PlanMove(blinded ? MoveReason.Flash : MoveReason.Smoke, threat, safeDistance);
        DriveManeuver();
        if (crouchFallback && AtMoveGoal && guard.AnimController is HumanoidAnimController
            { OnGround: true, InWater: false, IsClimbing: false, Stairs: null } human)
        {
            guard.ClearInput(InputType.Run);
            human.Crouch();
        }
        return true;
    }

    private bool TryFleeGrenade()
    {
        var threats = GuardSystem.FindGrenadeThreats(guard, fleeThreat, out var grenade);
        if (grenade != null)
        {
            if (!fleeingGrenade)
            {
                GuardSystem.Counters(guard).GrenadeFlees++;
                GuardSystem.TryCallout(guard, GuardCombatTactics.CalloutKind.GrenadeFlee);
                Record(now, $"flee {grenade.Prefab.Identifier}");
            }
            PlanMove(MoveReason.Grenade, threats, 220f, force: fleeThreat != grenade);
            fleeThreat = grenade;
            fleeingGrenade = true;
            fleeUntil = now + 0.6;
        }
        else if (!fleeingGrenade || now >= fleeUntil || moveGoal.Sub != guard.Submarine ||
            AtMoveGoal || !ValidMoveGoal())
        {
            fleeingGrenade = false;
            fleeThreat = null;
            return false;
        }

        ReleaseCombat();
        Breach?.Cancel();
        guard.ClearInput(InputType.Shoot);
        guard.ClearInput(InputType.Aim);
        // The arrival tolerance can straddle the safe boundary while the grenade rolls.
        DriveManeuver(GuardCombatPolicy.NearestThreatSq(guard.WorldPosition.X, guard.WorldPosition.Y, threats) < 220f * 220f);
        return true;
    }

    private bool AtMoveGoal => guard.AnimController.Stairs == null && !(moveReason == MoveReason.Landing && guard.IsClimbing) &&
        guard.CurrentHull == moveHull &&
        Vector2.DistanceSquared(guard.WorldPosition, moveGoal.World) <= 64f * 64f;

    private bool TryLeaveStairs()
    {
        if (guard.AnimController.Stairs == null && moveReason != MoveReason.Landing) return false;
        PlanMove(MoveReason.Landing, ReadOnlySpan<(float, float)>.Empty, 0f);
        DriveManeuver();
        return true;
    }

    private void ResetManeuverPath()
    {
        ai.SteeringManager.Reset();
        if (ai.SteeringManager is not IndoorsSteeringManager indoors) return;
        indoors.ResetPath();
        // ResetPath marks the route dirty but leaves the previous objective's replan delay intact.
        indoors.findPathTimer = -1f;
    }

    private void EndManeuver()
    {
        if (moveReason == MoveReason.None) return;
        moveReason = MoveReason.None;
        moveHull = null;
        moveNode = null;
        ResetManeuverPath();
    }

    private void DriveManeuver(bool stillInDanger = false)
    {
        ai.SteeringManager.Reset();
        if (AtMoveGoal && !stillInDanger) StandUp();
        else Seek(moveGoal.World);
    }

    private bool IsAvoidHullHazardous(Hull room) =>
        room.Removed || room.Submarine != guard.Submarine || room.FireCount > 0 ||
        room.LethalPressure > 0 && !guard.IsProtectedFromPressure;

    private static bool LiveFloor(WayPoint node, Hull room)
    {
        if (node.CurrentHull != room || node.IsDisabled || node.Removed || node.SpawnType != SpawnType.Path ||
            node.Ladders != null || node.Stairs != null || node.ConnectedGap != null) return false;
        for (int i = 0; i < node.linkedTo.Count; i++)
            if (node.linkedTo[i] is WayPoint { Removed: false, IsDisabled: false, SpawnType: SpawnType.Path } link &&
                link != node) return true;
        return false;
    }

    private bool ValidMoveGoal() => moveGoal.Sub == guard.Submarine &&
        (moveReason != MoveReason.Landing || !guard.IsClimbing || CanPursue(moveGoal.World, moveHull)) &&
        (moveHull == null ? guard.CurrentHull == null :
            !IsAvoidHullHazardous(moveHull) && (moveNode == null || LiveFloor(moveNode, moveHull)));

    private void PlanMove(MoveReason reason, Vector2 threat, float safeDistance, bool force = false) =>
        PlanMove(reason, [(threat.X, threat.Y)], safeDistance, force);

    private void PlanMove(MoveReason reason, ReadOnlySpan<(float X, float Y)> threats, float safeDistance, bool force = false)
    {
        Vector2 here = guard.WorldPosition;
        float atFeet = GuardCombatPolicy.NearestThreatSq(here.X, here.Y, threats);
        bool changed = reason != moveReason || moveGoal.Sub != guard.Submarine;
        bool stalled = false;
        if (!changed && !force && ValidMoveGoal())
        {
            if (Vector2.DistanceSquared(guard.Position, progressAnchor) >= 24f * 24f)
            {
                progressAt = now;
                progressAnchor = guard.Position;
            }
            // A failed path stays current while the engine waits to retry it, even when IsPathDirty is true.
            bool unreachable = ai.SteeringManager is IndoorsSteeringManager { CurrentPath.Unreachable: true };
            stalled = GuardCombatPolicy.RouteStalled(AtMoveGoal, unreachable, now - progressAt);
            Vector2 goal = moveGoal.World;
            if (!stalled && !GuardCombatPolicy.ShouldRepickAvoidTarget(true, false,
                guard.AnimController.Stairs != null, now, pickedAt, Vector2.DistanceSquared(here, goal),
                GuardCombatPolicy.NearestThreatSq(goal.X, goal.Y, threats), safeDistance,
                reason == MoveReason.Grenade ? atFeet : 0f)) return;
            if (stalled)
            {
                failedNode = moveNode;
                failedUntil = now + 2.5;
            }
        }
        var next = ChooseAwayPoint(threats, safeDistance, atFeet);
        var target = GuardPlace.At(guard.Submarine, next?.WorldPosition ?? FallbackGoal(threats, stalled));
        if (changed || stalled || next != moveNode || target != moveGoal)
        {
            ResetManeuverPath();
            progressAt = now;
            progressAnchor = guard.Position;
        }
        moveReason = reason;
        moveNode = next;
        moveHull = next?.CurrentHull ?? guard.CurrentHull;
        moveGoal = target;
        pickedAt = now;
    }

    private Vector2 FallbackGoal(ReadOnlySpan<(float X, float Y)> threats, bool stalled)
    {
        Vector2 here = guard.WorldPosition;
        if (guard.AnimController.Stairs is { } stairs)
        {
            // Some stairwells have only stair nodes. Seek past an end, using the native stair-node heights.
            var rect = stairs.WorldRect;
            bool risesRight = stairs.StairDirection == Direction.Right;
            Vector2 top = new(risesRight ? rect.Right + 32 : rect.X - 32, rect.Y + 32);
            Vector2 bottom = new(risesRight ? rect.X - 32 : rect.Right + 32, rect.Y - rect.Height + 100);
            if (stalled) return Vector2.DistanceSquared(moveGoal.World, top) < 1f ? bottom : top;
            bool goUp = threats.IsEmpty
                ? Vector2.DistanceSquared(here, top) < Vector2.DistanceSquared(here, bottom)
                : GuardCombatPolicy.NearestThreatSq(top.X, top.Y, threats) >
                  GuardCombatPolicy.NearestThreatSq(bottom.X, bottom.Y, threats);
            return goUp ? top : bottom;
        }
        if (threats.IsEmpty) return here;
        if (guard.CurrentHull is { } room)
        {
            var rect = room.WorldRect;
            float margin = Math.Min(48f, rect.Width * 0.25f);
            float left = rect.X + margin, right = rect.Right - margin;
            float a = GuardCombatPolicy.NearestThreatSq(left, here.Y, threats);
            float b = GuardCombatPolicy.NearestThreatSq(right, here.Y, threats);
            return Math.Max(a, b) > GuardCombatPolicy.NearestThreatSq(here.X, here.Y, threats)
                ? new Vector2(a > b ? left : right, here.Y) : here;
        }
        Vector2 away = Vector2.Zero;
        float nearest = float.MaxValue;
        foreach (var threat in threats)
        {
            Vector2 delta = here - new Vector2(threat.X, threat.Y);
            if (delta.LengthSquared() >= nearest) continue;
            nearest = delta.LengthSquared();
            away = delta;
        }
        return here + (nearest < 1f ? Vector2.UnitX * guard.AnimController.Dir : Vector2.Normalize(away)) * 500f;
    }

    private WayPoint? ChooseAwayPoint(ReadOnlySpan<(float X, float Y)> threats, float safeDistance, float atFeet)
    {
        if (guard.CurrentHull is not { } here) return null;
        WayPoint? best = null;
        int rank = -1;
        float score = float.NegativeInfinity;
        ConsiderFloor(here, true, threats, safeDistance, atFeet, ref best, ref rank, ref score);
        if (threats.IsEmpty && best != null) return best;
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
                if (linked[j] is not Hull next || next == here || next.Submarine != here.Submarine) continue;
                ConsiderFloor(next, false, threats, safeDistance, atFeet, ref best, ref rank, ref score);
            }
        }
        return best;
    }

    private void ConsiderFloor(Hull room, bool local, ReadOnlySpan<(float X, float Y)> threats, float safeDistance,
        float atFeet, ref WayPoint? best, ref int bestRank, ref float bestScore)
    {
        if (IsAvoidHullHazardous(room)) return;
        Vector2 here = guard.WorldPosition;
        foreach (var node in HunterPatrol.FloorCandidates(room))
        {
            if (node == failedNode && now < failedUntil || !LiveFloor(node, room)) continue;
            Vector2 point = node.WorldPosition;
            if (threats.IsEmpty && guard.IsClimbing && !CanPursue(point, room)) continue;
            float distance = Vector2.DistanceSquared(point, here);
            if (guard.AnimController.Stairs != null && distance < 32f * 32f) continue;
            int rank = 0;
            float score = -distance;
            if (!threats.IsEmpty)
            {
                score = GuardCombatPolicy.NearestThreatSq(point.X, point.Y, threats);
                if (score <= atFeet && guard.AnimController.Stairs == null) continue;
                rank = score < atFeet ? -1 :
                    GuardCombatPolicy.AvoidRank(score, safeDistance, local, MathF.Abs(point.Y - here.Y) <= 100f);
            }
            if (rank < bestRank || rank == bestRank && score <= bestScore) continue;
            bestRank = rank;
            bestScore = score;
            best = node;
        }
    }

    private bool AllowedGrenade(Hull? target)
    {
        if (target == null || GuardSystem.GrenadeReady(guard,target)) return true;
        Stagger();
        return false;
    }
    private bool HoldingInstantWeapon() =>
        GuardSystem.IsInstantWeapon(GuardCombatTactics.Hand(guard, 0)) ||
        GuardSystem.IsInstantWeapon(GuardCombatTactics.Hand(guard, 1));
    internal bool CanFire => CanFireWeapon(null);
    internal bool CanFireWeapon(Item? weapon)
    {
        if (environmentalEmergency || fleeingGrenade) return false;
        if (guard.IsClimbing && weapon?.GetComponent<MeleeWeapon>() != null) return false;
        if (Action != GuardAction.Engage &&
            !(Action is GuardAction.Notice or GuardAction.Aim && GuardSystem.IsInstantWeapon(weapon)))
            return false;
        if (Visible == null || !GuardSystem.IsHostile(guard, Visible) || ai.IsFriendly(Visible) || !GuardSenses.CanSee(guard, Visible))
            return false;
        if (ControlsWeapon && (!Wants(weapon) || neuralCombatAction is GuardCombatAction.Reload or GuardCombatAction.SwitchWeapon))
            return false;
        if (GuardCombatTactics.IsGrenadeWeapon(weapon))
        {
            bool hasGun = GuardCombatTactics.HasOtherLoadedFirearm(guard, weapon);
            if (neuralCombatAction != GuardCombatAction.None)
            {
                // An ally or obstacle may have entered the throw path since the cached decision.
                bool smoke = GuardCombatTactics.IsSmokeGrenade(weapon);
                float dist = Vector2.Distance(guard.WorldPosition, Visible.WorldPosition);
                bool blocked = GuardCombatTactics.HasCloseObstacle(guard, Visible);
                var cfg = GuardSystem.Tactics(guard);
                bool allowed = smoke
                    ? neuralCombatAction == GuardCombatAction.ThrowSmoke &&
                      GuardCombatPolicy.IsSmokeSafe(dist, true, blocked, true, cfg)
                    : (neuralCombatAction == GuardCombatAction.ThrowFrag || (!ControlsWeapon && !hasGun)) &&
                      GuardCombatPolicy.IsFragSafe(dist, true, GuardCombatTactics.HasAllyNearTarget(guard, Visible), blocked, true, cfg);
                if (!allowed)
                {
                    if (combat != null) GuardCombatTactics.TriggerWeaponReeval(combat);
                    return false;
                }
            }
            else if (hasGun && (IsSniper || GuardCombatTactics.IsUnderDirectFire(guard, Visible, now, lastDamagedAt)))
            {
                if (combat != null) GuardCombatTactics.TriggerWeaponReeval(combat);
                return false;
            }
            if (GuardCombatTactics.IsSmokeGrenade(weapon))
            {
                if (Visible.CurrentHull is { } smokeRoom && !GuardSystem.SmokeReady(guard, smokeRoom))
                {
                    if (combat != null) GuardCombatTactics.TriggerWeaponReeval(combat);
                    return false;
                }
            }
            else if (!GuardCombatPolicy.AllowLethalGrenadeFire(Vector2.Distance(guard.WorldPosition, Visible.WorldPosition)) ||
                     !AllowedGrenade(Visible.CurrentHull))
            {
                return false;
            }
        }
        else if (weapon?.GetComponent<RangedWeapon>() != null &&
                 GuardCombatTactics.HasBlockingAllyInLineOfFire(guard, Visible))
        {
            blockedGun = weapon;
            return false;
        }
        bool ranged = weapon?.GetComponent<RangedWeapon>() != null;
        if (ranged || Breach != null && Visible.Submarine == guard.Submarine)
        {
            var point = Visible.AnimController.MainLimb.WorldPosition;
            if (GuardBarrier.Trace(guard,point,out _) ||
                ranged && weapon?.body != null && GuardBarrier.ShotLine(guard,weapon,point).Count != 0)
            {
                if (ranged) blockedGun = weapon;
                return false;
            }
        }
        return GuardSystem.HasDirectFireSlot(guard, Visible, weapon);
    }
    private void Record(double now, string message)
    {
        if (history.Count == 20) { history.Dequeue(); }
        history.Enqueue($"{now:F2} {message}");
    }
    internal string Describe() =>
        $"id={guard.ID} N{Policy.Tier} {Action} visible={Visible?.ID ?? 0} cue={Cue} role={role} " +
        $"estimateLocal=({clue.Local.X:F0},{clue.Local.Y:F0}) projectiles={projectiles} " +
        $"radio={GuardSystem.Radio(guard)?.Channel.ToString() ?? "off"} thermalRange={thermalRange:F0} scannerRange={scannerRange:F0} scanBleeding={scannedBleeding} executor={(GuardSystem.RegisterCombat(this) ? "registered" : "private")} registered={registered} hazard={environmentalEmergency} {Breach?.Describe()}| {string.Join(" | ", history)}";
}
