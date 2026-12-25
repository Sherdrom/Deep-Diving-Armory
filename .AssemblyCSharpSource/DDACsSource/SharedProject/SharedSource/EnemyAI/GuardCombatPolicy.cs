using System.Text.Json;

namespace DDA.EnemyAI;

internal enum GuardTacticalRole { Assault, Sniper, Heavy, Grenadier, Medic }

internal enum GuardCombatAction { None = -1, ShootHold = 0, ShootPush = 1, ShootRetreatCover = 2, ThrowFrag = 3, ThrowSmoke = 4, Suppress = 5,
    SwitchWeapon = 6, Reload = 7, Melee = 8 }

// Fairness-clamped, evolvable CQB combat micro-tactics parameters (never bypasses sensory/reaction rules).
internal sealed class GuardTacticsConfig
{
    private static readonly Lazy<GuardTacticsConfig> embedded = new(LoadEmbedded);
    internal static GuardTacticsConfig Default => embedded.Value;

    internal float GrenadeMinSafeDist { get; init; } = 260f;
    internal float GrenadeMaxThrowDist { get; init; } = 950f;
    internal float LowHealthRatio { get; init; } = 0.45f;
    internal float HeavyBleedThreshold { get; init; } = 25f;
    internal double ReloadCoverDuration { get; init; } = 3.0;
    internal float DoubleStackMaxDist { get; init; } = 240f;
    internal double SuppressWindow { get; init; } = 1.2;
    internal float BloodRushHpRatio { get; init; } = 0.45f;
    internal float BloodRushSelfMinHp { get; init; } = 0.55f;
    internal float HealHpThreshold { get; init; } = 0.65f;

    internal static GuardTacticsConfig LoadFromFile(string path)
    {
        try
        {
            using var s = System.IO.File.OpenRead(path);
            return LoadFromStream(s) ?? Default;
        }
        catch (Exception) { return Default; }
    }

    private static GuardTacticsConfig LoadEmbedded()
    {
        try
        {
            using var s = typeof(GuardTacticsConfig).Assembly.GetManifestResourceStream("DDA.GuardTacticsConfig");
            return s != null ? (LoadFromStream(s) ?? new GuardTacticsConfig()) : new GuardTacticsConfig();
        }
        catch (Exception) { return new GuardTacticsConfig(); }
    }

    internal static GuardTacticsConfig? LoadFromStream(System.IO.Stream stream)
    {
        try
        {
            using var doc = JsonDocument.Parse(stream);
            var r = doc.RootElement;
            if (r.TryGetProperty("schema", out var sc) && sc.GetString() != "guard-tactics/1") return null;
            static float ReadF(JsonElement root, string key, float def, float min, float max) =>
                root.TryGetProperty(key, out var p) && p.TryGetSingle(out float v) && float.IsFinite(v)
                    ? Math.Clamp(v, min, max) : def;
            static double ReadD(JsonElement root, string key, double def, double min, double max) =>
                root.TryGetProperty(key, out var p) && p.TryGetDouble(out double v) && double.IsFinite(v)
                    ? Math.Clamp(v, min, max) : def;
            return new GuardTacticsConfig
            {
                GrenadeMinSafeDist = ReadF(r, "grenadeMinSafeDist", 260f, 220f, 320f),
                GrenadeMaxThrowDist = ReadF(r, "grenadeMaxThrowDist", 950f, 750f, 1100f),
                LowHealthRatio = ReadF(r, "lowHealthRatio", 0.45f, 0.30f, 0.55f),
                HeavyBleedThreshold = ReadF(r, "heavyBleedThreshold", 25f, 15f, 35f),
                ReloadCoverDuration = ReadD(r, "reloadCoverDuration", 3.0, 1.8, 4.0),
                DoubleStackMaxDist = ReadF(r, "doubleStackMaxDist", 240f, 180f, 300f),
                SuppressWindow = ReadD(r, "suppressWindow", 1.2, 0.8, 1.8),
                BloodRushHpRatio = ReadF(r, "bloodRushHpRatio", 0.45f, 0.35f, 0.55f),
                BloodRushSelfMinHp = ReadF(r, "bloodRushSelfMinHp", 0.55f, 0.45f, 0.70f),
                HealHpThreshold = ReadF(r, "healHpThreshold", 0.65f, 0.55f, 0.75f),
            };
        }
        catch (Exception) { return null; }
    }
}

// Pure CQB combat micro-tactics rules shared between the game runtime and unit tests.
internal static class GuardCombatPolicy
{
    internal static bool CanUseMelee(bool sameRoom, float dy, float reach, bool primaryLoaded,
        GuardCombatAction action, bool exhausted = false) =>
        reach > 0 && (exhausted || (sameRoom && Math.Abs(dy) <= reach &&
            (!primaryLoaded || action == GuardCombatAction.Melee)));

    internal static bool InMeleeReach(float dx, float dy, float reach) =>
        reach > 0 && dx * dx + dy * dy <= reach * reach;

    internal static bool CanCloseForMelee(float dx, float dy, float reach, bool canWalk) =>
        canWalk && reach > 0 && Math.Abs(dy) <= reach && dx * dx + dy * dy <= 160 * 160;

    internal static void WeaponMask(Span<bool> legal, bool visible, bool cooldownReady,
        bool loaded, bool otherLoaded, bool reserve, bool otherReserve, bool canEquipOther, bool canStrike,
        bool fallback = false)
    {
        legal[6] = visible && canEquipOther && otherLoaded && (!loaded || cooldownReady);
        legal[7] = visible && !loaded && (reserve || (!otherLoaded && otherReserve));
        legal[8] = visible && canStrike;
        if (!loaded && !fallback)
        {
            legal[0] = legal[1] = legal[5] = false;
            legal[2] = legal[2] && !(legal[6] || legal[7] || legal[8]);
        }
    }

    internal const float GrenadeMinSafeDist = 260f;
    internal const float GrenadeAbortFireDist = 200f;
    internal const float GrenadeMaxThrowDist = 950f;
    internal const float GrenadeAllyClearDist = 240f;
    internal const float GrenadeObstacleClearDist = 220f;
    internal const float LowHealthRatio = 0.45f;
    internal const float HeavyBleedThreshold = 25f;

    // Full physics has an animation cycle. Simple physics needs a whole stride of travel.
    internal static bool Footstep(ref float travel, float dx, bool walking, bool simple, bool phaseChanged)
    {
        travel = walking && dx < 45f ? travel + dx : 0f;
        return simple ? travel >= 65f : phaseChanged && travel >= 8f;
    }

    internal static bool IsSquadLeader(string id) =>
        id.EndsWith("_leader", StringComparison.Ordinal) || id.Contains("_leader_", StringComparison.Ordinal);

    internal static bool OrdinaryGarrison(string id) => !id.EndsWith("_elite", StringComparison.Ordinal) &&
        !IsSquadLeader(id);

    internal static bool NeuralCombatMission(string? id) => id != null &&
        (id.StartsWith("deep_destory_", StringComparison.Ordinal) ||
         id.StartsWith("deep_meet_on_the_battleground", StringComparison.Ordinal));

    internal static GuardTacticalRole Role(string id, bool scopedRifle)
    {
        if (id.Contains("sniper", StringComparison.Ordinal) || scopedRifle) return GuardTacticalRole.Sniper;
        if (id.Contains("grenadier", StringComparison.Ordinal) || id.Contains("blaster", StringComparison.Ordinal) ||
            id.Contains("_gl_", StringComparison.Ordinal) || id.EndsWith("_gl", StringComparison.Ordinal))
            return GuardTacticalRole.Grenadier;
        if (id.Contains("juggernaut", StringComparison.Ordinal) || id.Contains("machinegun", StringComparison.Ordinal) ||
            id.Contains("heavy", StringComparison.Ordinal) || id.Contains("dreadnaught", StringComparison.Ordinal))
            return GuardTacticalRole.Heavy;
        if (id.Contains("commissar", StringComparison.Ordinal) || id == "deep_medicaldoctor_enemy")
            return GuardTacticalRole.Medic;
        return GuardTacticalRole.Assault;
    }

    internal static bool Overwatch(int hops, int width) => hops is 1 or 2 && width >= 550;

    internal static double DecisionTemperature(int tier) => tier >= 8 ? 0.0 : tier >= 6 ? 0.35 : 0.90;
    internal static double DecisionCadence(int tier) => tier >= 8 ? 0.20 : tier >= 6 ? 0.55 : 1.20;
    internal enum AlertScope { Garrison, Reinforcement, FullMap }

    internal const int OutpostAlertMaxHops = 3;
    internal const float OutpostAlertMaxRange = 1800f;
    internal const int ReinforceAlertMaxHops = 5;
    internal const float ReinforceAlertMaxRange = 3000f;

    internal static bool WithinAlertZone(bool sparring, AlertScope scope, int hops, float distanceSq)
    {
        if (sparring || scope == AlertScope.FullMap) return true;
        int maxHops = scope == AlertScope.Reinforcement ? ReinforceAlertMaxHops : OutpostAlertMaxHops;
        float maxRange = scope == AlertScope.Reinforcement ? ReinforceAlertMaxRange : OutpostAlertMaxRange;
        if (distanceSq > maxRange * maxRange) return false;
        return hops < 0 || hops <= maxHops;
    }

    internal static int AdaptiveSectorRadius(int roomCount, int baseRadius = 3) =>
        roomCount > 0 && roomCount < 14 ? Math.Min(baseRadius, 2) : baseRadius;

    internal static bool WithinPatrolSector(bool sparring, AlertScope scope, int radius, int hops,
        float distanceSq, bool expanded, bool confirmedTarget)
    {
        if (sparring) return hops <= radius + (expanded ? 2 : 0) + (confirmedTarget ? 1 : 0);
        return scope == AlertScope.FullMap || hops <= radius && WithinAlertZone(false, scope, hops, distanceSq);
    }

    internal static bool UseSectorMask(bool sparring, bool anySectorLegal) => !sparring || anySectorLegal;

    internal static bool IsPressureExempt(AlertScope scope) => scope == AlertScope.FullMap;

    internal static int EffectiveLocalPlayers(int localCount, bool isServer, int aliveHumans) =>
        Math.Max(localCount, isServer && aliveHumans >= 2 ? 2 : 1);

    internal static bool IsLongRangeSniperAmbush(bool isSniper, bool sameHull, float distSq) =>
        isSniper && (distSq >= 550f * 550f || !sameHull && distSq >= 360f * 360f);

    internal static int DirectFireCap(bool sparring, int localPlayers) =>
        sparring ? int.MaxValue : 2 * Math.Max(1, localPlayers);

    internal static float FireSlotPriorityDist(float dist, bool heldRecently) =>
        heldRecently ? MathF.Max(0f, dist - 120f) : dist;

    internal static bool AllowStaggeredBurst(double now, ref double burstUntil, ref double cooldownUntil, int actorId)
    {
        if (now < burstUntil) return true;
        if (now < cooldownUntil) return false;
        // A fresh overflow shooter waits even if both fire hooks run in the same frame.
        if (cooldownUntil <= 0)
        {
            cooldownUntil = now + (0.35 + (actorId & 3) * 0.10);
            return false;
        }
        burstUntil = now + 0.20;
        cooldownUntil = burstUntil + (0.65 + actorId % 5 * 0.08);
        return true;
    }

    internal static int HotspotCap(int localPlayers) => Math.Clamp(Math.Max(1, localPlayers) + 2, 3, 5);
    internal static int BloodRushCap(int localPlayers) => Math.Clamp(Math.Max(1, localPlayers) + 1, 2, 3);
    internal static float EffectiveBloodRushHpRatio(bool sparring, int localPlayers, float baseRatio) =>
        !sparring && localPlayers <= 1 ? MathF.Min(baseRatio, 0.45f) : baseRatio;

    internal static int DirectiveDispatchLimit(int directive, int localPlayers = 1) => directive >= 2 ? 2 : 1;

    internal static bool HotspotCapped(int closerOrEngaging, int squadAlive, int cap = 5) =>
        squadAlive > cap && closerOrEngaging >= cap;
    // CanAccessDoor already accounts for the door's latched IsStuck/IsJammed state.
    // Partial welding alone doesn't prevent the native controller from opening it.
    internal static bool AggressiveDoorBreach(bool fullyClosed, bool broken, bool canAccess) =>
        fullyClosed && !broken && !canAccess;

    // HunterPatrol.Hops returns 99 for disconnected rooms and -1 for missing map data.
    internal static bool CanBreachRouteWall(bool failedHere, int hops, bool hasPassage, bool separatesGoal) =>
        failedHere && hops == 99 && !hasPassage && separatesGoal;

    internal const double BreachTimeout = 5;

    // ReloadTimer runs during aim. VCE's bot trigger timer advances only on Use.
    internal static double BreachSeconds(int tier, double elapsed, float reloadLeft, float triggerLeft, float chargeLeft) =>
        BreachTimeout - Math.Max(elapsed + reloadLeft, Math.Max(GuardPolicy.FirstShotDelay(tier),elapsed) + triggerLeft) - chargeLeft;

    internal static bool CanBreakSurface(float remaining, float damage, int rounds, int capacity,
        bool wall, float reload, double seconds)
    {
        if (!(remaining > 0 && damage > 0 && seconds >= 0 && rounds > 0 && capacity > 0 && reload >= 0)) return false;
        int reserve = wall ? Math.Min(3, capacity / 4) : 0;
        float needed = MathF.Ceiling(remaining / damage);
        return needed <= rounds - reserve && (needed - 1) * reload <= seconds;
    }

    internal static bool Suppress(int tier, bool visible, CueKind cue, double lossAge, double burstAge,
        int rounds, int capacity, bool clear, GuardTacticsConfig? cfg = null, bool throughSmoke = false)
    {
        double baseWin = (cfg ?? GuardTacticsConfig.Default).SuppressWindow;
        double maxLoss = throughSmoke ? Math.Max(baseWin, 2.5) : baseWin;
        double maxBurst = throughSmoke ? 1.8 : 0.6;
        return tier >= 6 && !visible && cue == CueKind.LastSeen &&
            lossAge is >= 0 && lossAge < maxLoss &&
            burstAge < maxBurst && capacity > 0 && rounds > capacity * 0.3f && clear;
    }

    // Keep 2-man fire concentration against normal firearms; spread on 3+ clumping or 2+ facing shotgun/AoE threats.
    internal static float SpacingOffset(int tier, float x, float other, int dir, bool later, bool stacked,
        float left, float right, int crowd = 2, bool areaThreat = false)
    {
        if (crowd < 2 && !(crowd >= 1 && areaThreat)) return 0;
        float behind = (other - x) * dir;
        if (tier < 6 || stacked || behind < 0 || behind >= 70 || behind == 0 && !later) return 0;
        float room = dir > 0 ? x - left : right - x;
        return room >= 100 ? -dir * MathF.Min(room, 140) : 0;
    }

    internal static bool GrenadeReady(double now, double last) => now - last >= 4;
    internal static bool SmokeReady(double now, double last) => now - last >= 12;
    internal static bool Confirmed(CueKind cue, double age, bool visualReport = true) =>
        age < 4 && (cue is CueKind.LastSeen or CueKind.Gunshot || cue == CueKind.Report && visualReport);
    internal static bool ClearRoom(int tier, float doorDistance, bool open, bool confirmed, bool clear, bool ready) =>
        tier >= 8 && doorDistance < 220 && open && confirmed && clear && ready;
    internal static bool WaitForEntry(int tier, float doorDistance, bool partnerApproaching, bool partnerReady,
        double elapsed, bool interrupted) => tier >= 8 && doorDistance < 180 && partnerApproaching &&
        !partnerReady && elapsed < 1.5 && !interrupted;
    internal static bool ShouldHeal(int tier, double now, double next, bool visible, float health, float bleeding,
        GuardTacticsConfig? cfg = null) =>
        tier >= 6 && !visible && now >= next && (health < (cfg ?? GuardTacticsConfig.Default).HealHpThreshold || bleeding >= 15);
    internal static bool CanScavenge(bool visible, bool armed, bool safe, double now, double next) =>
        !visible && !armed && safe && now >= next;
    internal static bool LootExpired(double now, double since) => now - since >= 6;
    internal static bool CanTake(bool ground, bool deadOwner, bool loadedGun, bool matchingAmmo) =>
        (ground || deadOwner) && (loadedGun || matchingAmmo);

    internal static float AdjustGrenadePriority(float basePriority, float dist, bool isSmoke,
        bool allyNearTarget, bool closeObstacle, bool differentRoom, bool clustered, GuardTacticsConfig? cfg = null,
        bool hasLoadedFirearm = false, GuardTacticalRole role = GuardTacticalRole.Assault,
        bool underFire = false, bool takingCoverOrLowHp = false, bool hasThermal = false)
    {
        var c = cfg ?? GuardTacticsConfig.Default;
        if (basePriority <= 0f || closeObstacle) return 0f;
        if (isSmoke)
        {
            if (dist < 160f || dist > c.GrenadeMaxThrowDist) return 0f;
            if (hasLoadedFirearm)
            {
                if (role == GuardTacticalRole.Sniper || underFire) return 0f;
                bool smokeTactic = takingCoverOrLowHp || (differentRoom && hasThermal);
                if (!smokeTactic) return 0f;
            }
            return basePriority;
        }
        if (dist < c.GrenadeMinSafeDist || dist > c.GrenadeMaxThrowDist || allyNearTarget) return 0f;
        if (hasLoadedFirearm)
        {
            if (underFire || role == GuardTacticalRole.Sniper) return 0f;
            if (!differentRoom && !clustered && role != GuardTacticalRole.Grenadier) return 0f;
        }
        return differentRoom || clustered ? MathF.Max(basePriority, 950f) : basePriority;
    }

    // Hard safety mask for CombatHead: prevents physically impossible or self-destructive actions.
    internal static bool IsFragSafe(float dist, bool hasFrag, bool allyNearTarget, bool closeObstacle, bool grenadeReady,
        GuardTacticsConfig? cfg = null)
    {
        var c = cfg ?? GuardTacticsConfig.Default;
        return hasFrag && grenadeReady && !allyNearTarget && !closeObstacle &&
            dist >= c.GrenadeMinSafeDist && dist <= c.GrenadeMaxThrowDist;
    }

    internal static bool IsSmokeSafe(float dist, bool hasSmoke, bool closeObstacle, bool smokeReady,
        GuardTacticsConfig? cfg = null)
    {
        var c = cfg ?? GuardTacticsConfig.Default;
        return hasSmoke && smokeReady && !closeObstacle && dist >= 160f && dist <= c.GrenadeMaxThrowDist;
    }

    internal static float AdjustGrenadePriorityForNeural(GuardCombatAction action, float basePriority, bool isSmoke,
        bool hasLoadedFirearm)
    {
        if (basePriority <= 0f) return 0f;
        if (isSmoke) return action == GuardCombatAction.ThrowSmoke ? MathF.Max(basePriority, 2000f) : 0f;
        if (action == GuardCombatAction.ThrowFrag) return MathF.Max(basePriority, 950f);
        return hasLoadedFirearm ? 0f : basePriority;
    }

    // Players can crouch-walk (forward or backward), but cannot crouch-sprint.
    internal static bool ShouldStandUpFromCrouch(bool wantsSprint) => wantsSprint;

    // Exact DDA wall-piercing physics check: requires deep_high_penetration hitscan round and respects 1..3 layer cap.
    internal static bool CanWallPierce(bool hitscan, bool hasHighPenTag, int maxTargetsToHit, int maxStructuresToHit, int wallLayers)
    {
        // Reaching either positive cap stops the projectile on that hit, before the enemy.
        return hitscan && hasHighPenTag && wallLayers is >= 1 and <= 3 &&
            maxTargetsToHit > wallLayers && (maxStructuresToHit <= 0 || maxStructuresToHit > wallLayers);
    }

    internal static bool ShouldNeuralWallbang(GuardCombatAction action) =>
        action is GuardCombatAction.None or GuardCombatAction.Suppress;

    internal static bool FreshHeatAnchor(bool sameSub, double age) => sameSub && age is >= 0 and <= 1.8;

    // A push is local steering only. Other decks and rooms need pathfinding.
    internal static GuardCombatAction ShootingMove(GuardCombatAction action, bool sameHull,
        float dx, float dy, float spaceAhead)
    {
        if (action == GuardCombatAction.ShootHold) return action;
        if (action != GuardCombatAction.ShootPush || !sameHull || Math.Abs(dy) > 80)
            return GuardCombatAction.None;
        return Math.Abs(dx) > 140 && spaceAhead > 45 ? action : GuardCombatAction.ShootHold;
    }

    internal enum CombatWeapon { Empty, Gun, Sniper, Grenade, Melee }
    internal enum RangeMove { Hold, Seek, BackStep, Advance }

    internal static bool TrackingAim(bool held, float aimX, float aimY, float dx, float dy) =>
        held && aimX * aimX + aimY * aimY > 16f && float.IsFinite(aimX) && float.IsFinite(aimY) &&
        aimX * dx + aimY * dy > 0f;

    internal static bool StationaryOnLadder(float x, float y) => MathF.Abs(x) <= .01f && MathF.Abs(y) <= .01f;

    internal static bool CanLeaveLadder(bool safeFloor, bool aboveFloor, float height, float impactTolerance) =>
        safeFloor && aboveFloor && height < impactTolerance / 2f;

    internal static bool CanAimAtWindow(bool climbing, float x, float y, bool retreating) =>
        !climbing || !retreating && StationaryOnLadder(x, y);

    // A newly registered objective can run Act once before its first Update decrements the timer.
    internal static bool WaitingForFirstArm(bool firstAct, float checkTimer) => firstAct && checkTimer == 0f;

    internal static bool ShouldHoldLadder(CombatWeapon weapon, float dx, float dy, bool clearShot, bool retreating = false) =>
        !retreating && clearShot && weapon switch
        {
            CombatWeapon.Sniper => true,
            CombatWeapon.Gun => dx * dx + dy * dy <= 650f * 650f,
            _ => false
        };

    internal struct FireLane
    {
        private float blockedFor;
        private double seekUntil;

        internal readonly bool Repositioning(double now) => now < seekUntil;

        // Keep seeking long enough to leave the obstruction even after the first moving frame clears aim.
        internal bool Update(double now, float dt, bool blocked)
        {
            if (Repositioning(now)) return true;
            blockedFor = blocked ? blockedFor + dt : 0f;
            if (blockedFor < .6f) return false;
            blockedFor = 0;
            seekUntil = now + .8;
            return true;
        }
    }

    internal static RangeMove CombatRangeMove(CombatWeapon weapon, bool sameHull, float dx, float dy,
        float spaceBehind, GuardTacticsConfig cfg, float reach = 0f, bool swimming = false, bool clearShot = false)
    {
        bool local = sameHull && (swimming || MathF.Abs(dy) <= 80f);
        if (weapon == CombatWeapon.Melee)
        {
            if (InMeleeReach(dx, dy, reach)) return RangeMove.Hold;
            return !swimming && local && MathF.Abs(dy) <= reach ? RangeMove.Advance : RangeMove.Seek;
        }
        if (weapon == CombatWeapon.Gun && !local && !clearShot) return RangeMove.Seek;
        float d2 = dx * dx + dy * dy;
        float minimum = weapon switch
        {
            CombatWeapon.Grenade => cfg.GrenadeMinSafeDist,
            CombatWeapon.Sniper or CombatWeapon.Empty => 220f,
            _ => 150f
        };
        if (d2 < minimum * minimum)
            return (clearShot && weapon is (CombatWeapon.Gun or CombatWeapon.Sniper) &&
                    !swimming && MathF.Abs(dy) > 80f) || spaceBehind <= 45f
                ? RangeMove.Hold : RangeMove.BackStep;
        if (weapon == CombatWeapon.Empty || weapon == CombatWeapon.Sniper && (clearShot || d2 >= 360f * 360f))
            return RangeMove.Hold;
        if (weapon == CombatWeapon.Grenade)
            return d2 > cfg.GrenadeMaxThrowDist * cfg.GrenadeMaxThrowDist ? RangeMove.Seek : RangeMove.Hold;
        return (!local && !clearShot) || d2 > 650f * 650f ? RangeMove.Seek : RangeMove.Hold;
    }

    internal static bool AllowLethalGrenadeFire(float dist) => dist >= GrenadeAbortFireDist;

    internal static float AdjustFirearmPriority(float basePriority, bool hasLoadedRound, bool hasOtherLoadedFirearm) =>
        !hasLoadedRound && hasOtherLoadedFirearm ? basePriority * 0.15f : basePriority;

    internal static bool ShouldCrouchForDoubleStack(float guardX, float guardY, float enemyX, float allyX, float allyY,
        GuardTacticsConfig? cfg = null)
    {
        float engageDir = MathF.Sign(enemyX - guardX);
        if (engageDir == 0f || MathF.Abs(allyY - guardY) >= 60f) return false;
        float behind = (guardX - allyX) * engageDir;
        return behind >= 40f && behind <= (cfg ?? GuardTacticsConfig.Default).DoubleStackMaxDist;
    }

    internal static bool IsAllyBlockingLineOfFire(float guardX, float guardY, float enemyX, float enemyY,
        float allyX, float allyY, bool allyCrouched)
    {
        if (allyCrouched) return false;
        float dx = enemyX - guardX;
        float dist = MathF.Abs(dx);
        if (dist < 40f || MathF.Abs(enemyY - guardY) > 90f) return false;
        float along = (allyX - guardX) * MathF.Sign(dx);
        if (along <= 8f || along >= dist - 20f) return false;
        float lineY = guardY + (enemyY - guardY) * (along / dist);
        return MathF.Abs(allyY - lineY) < 38f;
    }

    internal static (bool Evade, bool CrouchFallback) ShouldEvadeSensoryHazard(bool blinded, bool inSmoke, float thermalRange)
    {
        if (blinded) return (true, true);
        if (inSmoke && thermalRange <= 0f) return (true, false);
        return (false, false);
    }

    // Hold a committed evade/cover waypoint instead of repicking every tick across stairwell hull boundaries.
    internal static bool ShouldRepickAvoidTarget(bool hasTarget, bool targetHazardous, bool onStairs,
        double now, double pickedAt, float distToTargetSq, float targetToThreatSq, float minSafeThreatDist = 140f,
        float actorToGrenadeSq = 0)
    {
        if (!hasTarget || targetHazardous) return true;
        if (actorToGrenadeSq > targetToThreatSq &&
            MathF.Sqrt(actorToGrenadeSq) > MathF.Sqrt(targetToThreatSq) + 40f) return true;
        double age = now - pickedAt;
        if (onStairs && age < 2.2) return false;
        if (distToTargetSq <= 64f * 64f) return age >= 0.6 && targetToThreatSq < minSafeThreatDist * minSafeThreatDist;
        return age >= 1.4 && targetToThreatSq < minSafeThreatDist * minSafeThreatDist;
    }

    internal static bool KeepGrenade(float previousSq, float nearestSq) =>
        MathF.Sqrt(previousSq) <= MathF.Sqrt(nearestSq) + 40f;

    internal static float NearestThreatSq(float x, float y, ReadOnlySpan<(float X, float Y)> threats)
    {
        float nearest = float.MaxValue;
        foreach (var threat in threats)
        {
            float dx = x - threat.X, dy = y - threat.Y;
            nearest = MathF.Min(nearest, dx * dx + dy * dy);
        }
        return nearest;
    }

    // Prefer a safe floor on this deck. If no exit is safe, maximize worst-case clearance.
    internal static int AvoidRank(float clearanceSq, float safeDistance, bool local, bool sameDeck)
    {
        if (clearanceSq < safeDistance * safeDistance) return 0;
        return sameDeck ? (local ? 3 : 2) : 1;
    }

    internal static bool RouteStalled(bool arrived, bool unreachable, double elapsed) =>
        !arrived && (unreachable && elapsed >= 0.25 || elapsed >= 1.4);

    internal static int ComputeHitTurnDir(float guardX, float attackerX, int currentFacing)
    {
        float dx = attackerX - guardX;
        if (MathF.Abs(dx) < 8f) return currentFacing >= 0 ? -1 : 1;
        return dx >= 0f ? 1 : -1;
    }

    internal static bool ShouldUseNightVision(bool darkHere, bool investigate, bool darkFocus, double now, double holdUntil) =>
        darkHere || (investigate && darkFocus) || now < holdUntil;

    internal static bool ShouldSealHazardDoor(bool selfDry, float neighborWaterPct, int neighborFireCount, bool neighborPressure) =>
        selfDry && (neighborWaterPct >= 45f || neighborFireCount > 0 || neighborPressure);

    internal static bool ShouldBloodRush(bool targetDown, float targetHpRatio, float targetBleeding, bool scannedBleeding,
        float? hpThreshold = null) =>
        targetDown || targetHpRatio < (hpThreshold ?? GuardTacticsConfig.Default.BloodRushHpRatio) ||
        targetBleeding >= 20f || scannedBleeding;

    internal static bool CanParticipateBloodRush(bool isSniper, float selfHpRatio, float ammoRatio, bool fleeing, bool takingCover,
        GuardTacticsConfig? cfg = null) =>
        !isSniper && !fleeing && !takingCover && selfHpRatio >= (cfg ?? GuardTacticsConfig.Default).BloodRushSelfMinHp && ammoRatio >= 0.25f;

    internal static bool IsLastStand(int aliveSquad, int peakSquad, float selfHpRatio) =>
        (peakSquad >= 3 && aliveSquad <= 2) || (aliveSquad <= 1 && selfHpRatio < 0.65f);

    internal static bool CalloutAllowed(double now, double squadLast, double selfLast, double kindLast) =>
        now - squadLast >= 4.5 && now - selfLast >= 8.0 && now - kindLast >= 6.0;
}

internal struct GuardCombatCover
{
    private double coverUntil;
    private double reloadCoverStart;
    private double nextReloadCoverAt;
    private double nextLowHpCoverAt;
    private bool inReloadCover;

    internal bool Active { get; private set; }

    internal void Clear()
    {
        Active = false;
        inReloadCover = false;
        coverUntil = double.NegativeInfinity;
    }

    internal bool TriggerNeural(double now, bool hasCoverRoute)
    {
        if (!hasCoverRoute || Active || now < nextLowHpCoverAt) return Active;
        Active = true;
        coverUntil = now + 1.8;
        nextLowHpCoverAt = now + 5.0;
        return true;
    }

    internal bool Advance(double now, bool reloadingDry, float healthRatio, bool heavyBleed, bool hasCoverRoute,
        bool neural, GuardTacticsConfig? cfg = null)
    {
        bool active = Update(now, reloadingDry, healthRatio, heavyBleed, hasCoverRoute, cfg);
        return active || neural && TriggerNeural(now, hasCoverRoute);
    }

    internal bool Update(double now, bool reloadingDry, float healthRatio, bool heavyBleed, bool hasCoverRoute,
        GuardTacticsConfig? cfg = null)
    {
        var c = cfg ?? GuardTacticsConfig.Default;
        if (!hasCoverRoute)
        {
            Clear();
            return false;
        }
        if (reloadingDry)
        {
            if (!inReloadCover && now >= nextReloadCoverAt)
            {
                inReloadCover = true;
                reloadCoverStart = now;
                Active = true;
                coverUntil = now + 0.5;
                return true;
            }
            if (inReloadCover)
            {
                if (now - reloadCoverStart < c.ReloadCoverDuration)
                {
                    Active = true;
                    coverUntil = Math.Max(coverUntil, now + 0.4);
                    return true;
                }
                inReloadCover = false;
                nextReloadCoverAt = now + 4.0;
                Active = false;
                return false;
            }
        }
        else if (inReloadCover)
        {
            inReloadCover = false;
            Active = false;
        }

        if (!Active && (healthRatio < c.LowHealthRatio || heavyBleed) && now >= nextLowHpCoverAt)
        {
            Active = true;
            coverUntil = now + 2.0;
            nextLowHpCoverAt = now + 9.0;
            return true;
        }

        if (Active && now >= coverUntil) Active = false;
        return Active;
    }
}
