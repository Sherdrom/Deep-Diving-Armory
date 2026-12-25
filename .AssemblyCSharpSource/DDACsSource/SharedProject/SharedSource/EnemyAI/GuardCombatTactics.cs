using Barotrauma.Items.Components;
using VCE_SRW;
using VCE_VirtualizedMagazine;

namespace DDA.EnemyAI;

internal static class GuardCombatTactics
{
    private static readonly Identifier HandGrenadeTag = "handgrenade".ToIdentifier();
    private static readonly Identifier GrenadeTag = "grenade".ToIdentifier();
    private static readonly Identifier ShotgunTag = "deep_shotgun".ToIdentifier();
    private static readonly Identifier DivingTag = "diving".ToIdentifier(), DeepDivingTag = "deepdiving".ToIdentifier();
    private static readonly Identifier Zoom6 = "zoom6x".ToIdentifier(), Zoom8 = "zoom8x".ToIdentifier();
    private static readonly Identifier SmokeId = "deep_m18".ToIdentifier();
    private static readonly Identifier SmokeWeaponId = "deep_m18_weapon".ToIdentifier();

    private static readonly AccessTools.FieldRef<AIObjectiveCombat, float>? checkWeaponsTimerRef =
        AccessTools.Field(typeof(AIObjectiveCombat), "checkWeaponsTimer") != null
            ? AccessTools.FieldRefAccess<AIObjectiveCombat, float>("checkWeaponsTimer")
            : null;

    internal static void TriggerWeaponReeval(AIObjectiveCombat combat, bool immediate = false)
    {
        // Registered objectives may already have run Update. TryArm checks strictly below zero.
        if (checkWeaponsTimerRef != null) checkWeaponsTimerRef(combat) = immediate ? -1f : 0f;
    }

    internal static bool IsSmokeGrenade(Item? item) =>
        item != null && (item.Prefab.Identifier == SmokeId || item.Prefab.Identifier == SmokeWeaponId);

    internal static bool IsGrenadeWeapon(Item? item) => item != null &&
        (item.GetComponent<Throwable>() != null ||
         item.HasTag(HandGrenadeTag) ||
         item.HasTag(GrenadeTag) ||
         item.Prefab.Subcategory == "deep_grenade");

    internal static bool IsLethalGrenade(Item? item) => IsGrenadeWeapon(item) && !IsSmokeGrenade(item);

    internal static bool IsAreaThreat(Character? enemy)
    {
        if (enemy?.Inventory is not { } inv) return false;
        return IsAreaWeapon(inv.GetItemInLimbSlot(InvSlotType.RightHand)) ||
               IsAreaWeapon(inv.GetItemInLimbSlot(InvSlotType.LeftHand));
    }

    private static bool IsAreaWeapon(Item? item)
    {
        if (item == null || item.Removed) return false;
        if (IsLethalGrenade(item) || item.HasTag(ShotgunTag) || item.Prefab.Subcategory == "shotgun") return true;
        string id = item.Prefab.Identifier.Value;
        return id.Contains("shotgun", StringComparison.OrdinalIgnoreCase) ||
               id.Contains("m79", StringComparison.OrdinalIgnoreCase) ||
               id.Contains("launcher", StringComparison.OrdinalIgnoreCase) ||
               id.Contains("flamer", StringComparison.OrdinalIgnoreCase) ||
               id.Contains("rpg", StringComparison.OrdinalIgnoreCase) ||
               id.Contains("m32", StringComparison.OrdinalIgnoreCase) && !id.Contains("headset", StringComparison.OrdinalIgnoreCase);
    }

    // VCE's ordinary magazine lookup uses an iterator. Read the active slot directly on the hot path.
    private static readonly AccessTools.FieldRef<SwitchableRangedWeapon,List<int>>? activeSlots =
        AccessTools.Field(typeof(SwitchableRangedWeapon),"switchableSlots")?.FieldType == typeof(List<int>)
            ? AccessTools.FieldRefAccess<SwitchableRangedWeapon,List<int>>("switchableSlots") : null;

    internal static bool HasLoadedRound(Item gun) => LoadedRound(gun) != null;

    internal static Projectile? LoadedRound(Item gun)
    {
        if (gun.Removed || gun.Condition <= 0) return null;
        var weapon = gun.GetComponent<RangedWeapon>();
        if (weapon == null) return null;
        Projectile? round;
        if (weapon is BackpackFedWeapon pack)
        {
            Item? container = null;
            round = pack.FindProjectile(ref container);
        }
        else if (weapon is SwitchableRangedWeapon sw && activeSlots != null && activeSlots(sw) is { Count: > 0 } slots)
        {
            int index = (uint)sw.CurrentSelected < slots.Count ? slots[sw.CurrentSelected] : 0;
            var chamber = gun.OwnInventory?.GetItemAt(index);
            if (chamber == null || sw.checkMagCondition && chamber.Condition <= 0) return null;
            round = chamber.GetComponent<Projectile>();
            if (round == null && chamber.OwnInventory is { } mag)
                for (int i = 0; i < mag.Capacity && round == null; i++)
                    round = mag.GetItemAt(i)?.GetComponent<Projectile>();
        }
        else round = weapon is SwitchableRangedWeapon switchable ? switchable.FindProjectile() : weapon.FindProjectile();
        if (round == null || round.Item.Condition <= 0) return null;
        return round.Item.ParentInventory is ItemInventory { Container: VirtualizedMagazine { LoadedCount: 0 } } ? null : round;
    }

    internal static bool HasOtherLoadedFirearm(Character guard, Item? exclude)
    {
        var inv = guard.Inventory;
        if (inv == null) return false;
        int cap = inv.Capacity;
        for (int i = 0; i < cap; i++)
        {
            var item = inv.GetItemAt(i);
            if (item == null || item == exclude || item.Removed || item.Condition <= 0) continue;
            if (IsGrenadeWeapon(item)) continue;
            if (HasLoadedRound(item)) return true;
        }
        return false;
    }

    internal readonly record struct Loadout(Item? Gun, Item? Other, Item? Melee, Item? Frag, Item? Smoke,
        double Load, double OtherLoad, bool Reserve, bool OtherReserve, bool Secondary);

    // Rank before considering the held weapon or the native close-range bonus.
    // The melee check needs only the primary, not round counts or reserve scans.
    private static (Item? Primary, Item? Secondary, Item? Melee, Item? Frag, Item? Smoke)
        RankWeapons(Inventory inv, bool primaryOnly = false)
    {
        Item? first = null, second = null, melee = null, frag = null, smoke = null;
        float best = 0, next = 0, knife = 0;
        for (int i = 0; i < inv.Capacity; i++)
        {
            var item = inv.GetItemAt(i);
            if (item == null || item.Removed || item.Condition <= 0 || item.NonInteractable) continue;
            var gun = item.GetComponent<RangedWeapon>();
            if (IsGrenadeWeapon(item))
            {
                if (primaryOnly) continue;
                if (gun != null ? gun.CombatPriority <= 0 || !HasLoadedRound(item) :
                    item.GetComponent<Throwable>() is not { CombatPriority: > 0 }) continue;
                if (IsSmokeGrenade(item)) smoke ??= item;
                else frag ??= item;
            }
            else if (gun is { CombatPriority: > 0 } && item != first && item != second)
            {
                // Two-handed items can occupy two slots. Keep equal-priority pairs stable across equips.
                float priority = gun.CombatPriority;
                if (priority > best || (priority == best && item.ID < first!.ID))
                    (second, next, first, best) = (first, best, item, priority);
                else if (priority > next || (priority == next && item.ID < second!.ID))
                    (second, next) = (item, priority);
            }
            else if (!primaryOnly && item.GetComponent<MeleeWeapon>() is { } blade && blade.CombatPriority > knife)
                (melee, knife) = (item, blade.CombatPriority);
        }
        return (first, second, melee, frag, smoke);
    }

    internal static Loadout InspectWeapons(Character actor, Item? preferred)
    {
        if (actor.Inventory is not { } inv) return default;
        var (first, second, melee, frag, smoke) = RankWeapons(inv);
        bool heldFirst = first != null && (Hand(actor, 0) == first || Hand(actor, 1) == first);
        bool secondary = second != null && !heldFirst && (preferred == second ||
            Hand(actor, 0) == second || Hand(actor, 1) == second);
        if (secondary) (first, second) = (second, first);
        static double Load(Item? item)
        {
            if (item == null || !HasLoadedRound(item)) return 0;
            int rounds = Ammunition(item, out int capacity);
            return capacity > 0 && rounds > 0 ? Math.Min(1d, (double)rounds / capacity) : 1;
        }
        return new(first, second, melee, frag, smoke, Load(first), Load(second),
            first != null && HasSpare(inv, first, 0), second != null && HasSpare(inv, second, 0), secondary);
    }

    internal static bool InHand(Character actor, Item? item) => item != null && actor.Inventory != null &&
        (Hand(actor, 0) == item || Hand(actor, 1) == item);

    internal static bool CanEquip(Character actor, Item? item)
    {
        if (item == null || item.Removed || item.Condition <= 0 || actor.Inventory == null ||
            item.ParentInventory != actor.Inventory || !item.IsInteractable(actor) || !actor.CanInteract ||
            actor.IsKnockedDownOrRagdolled) return false;
        if (actor.IsClimbing)
        {
            var movement = actor.AnimController.TargetMovement;
            if (!GuardCombatPolicy.StationaryOnLadder(movement.X, movement.Y) ||
                item.GetComponent<RangedWeapon>() is not { CombatPriority: > 0 } ||
                item.GetComponent<MeleeWeapon>() != null || IsGrenadeWeapon(item)) return false;
        }
        if (InHand(actor, item)) return true;
        bool left = actor.AnimController.GetLimb(LimbType.LeftHand) != null &&
            Hand(actor, 1) is not { IsStuckInHandSlot: true };
        bool right = actor.AnimController.GetLimb(LimbType.RightHand) != null &&
            Hand(actor, 0) is not { IsStuckInHandSlot: true };
        foreach (var slot in item.AllowedSlots)
        {
            if (!CharacterInventory.IsHandSlotType(slot)) continue;
            if ((left || (slot & InvSlotType.LeftHand) == 0) &&
                (right || (slot & InvSlotType.RightHand) == 0)) return true;
        }
        return false;
    }

    internal static bool CanStrike(Character actor, Character target, Item? item)
    {
        if (item?.GetComponent<MeleeWeapon>() is not { CombatPriority: >= 1, Hitting: false } blade ||
            actor.CurrentHull == null || actor.CurrentHull != target.CurrentHull || actor.Submarine != target.Submarine ||
            !actor.CanAim || !CanEquip(actor, item) || (blade.IsEmpty(actor) && !blade.UsableWhenEmpty)) return false;
        var delta = actor.WorldPosition - target.WorldPosition;
        bool canWalk = actor.CanMove && !actor.InWater && actor.AnimController.OnGround &&
            actor.CurrentHull is { FireCount: 0, LethalPressure: <= 0 };
        return (GuardCombatPolicy.InMeleeReach(delta.X, delta.Y, blade.Range) ||
            GuardCombatPolicy.CanCloseForMelee(delta.X, delta.Y, blade.Range, canWalk)) &&
            !GuardBarrier.Trace(actor, target.WorldPosition, out _);
    }

    internal static bool IsReloadingDry(Character guard, Item? activeWeapon, out Item? loadedGun)
    {
        loadedGun = null;
        if (activeWeapon == null || IsGrenadeWeapon(activeWeapon) ||
            activeWeapon.GetComponent<RangedWeapon>() == null) return false;
        if (!HasLoadedRound(activeWeapon)) return !HasOtherLoadedFirearm(guard, activeWeapon);
        loadedGun = activeWeapon;
        return false;
    }

    internal static bool HasFragGrenade(Character guard)
    {
        var inv = guard.Inventory;
        if (inv == null) return false;
        int cap = inv.Capacity;
        for (int i = 0; i < cap; i++)
        {
            var item = inv.GetItemAt(i);
            if (item != null && !item.Removed && item.Condition > 0 && IsLethalGrenade(item)) return true;
        }
        return false;
    }

    internal static bool HasSmokeGrenade(Character guard)
    {
        var inv = guard.Inventory;
        if (inv == null) return false;
        int cap = inv.Capacity;
        for (int i = 0; i < cap; i++)
        {
            var item = inv.GetItemAt(i);
            if (item != null && !item.Removed && item.Condition > 0 && IsSmokeGrenade(item)) return true;
        }
        return false;
    }

    internal static int CountNearbyAllies(Character guard)
    {
        int count = 0;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var c = list[i];
            if (c == guard || c.Removed || c.IsDead || c.IsIncapacitated || !c.IsHuman) continue;
            if (!GuardSystem.SameSquad(guard, c) || c.Submarine != guard.Submarine) continue;
            if (Vector2.DistanceSquared(c.WorldPosition, guard.WorldPosition) < 700f * 700f) count++;
        }
        return count;
    }

    internal static bool IsUnderDirectFire(Character guard, Character? enemy, double now, double lastDamagedAt)
    {
        if (now - lastDamagedAt < 2.5) return true;
        if (enemy == null || enemy.Removed || enemy.IsDead || enemy.IsIncapacitated) return false;
        if (enemy.IsKeyDown(InputType.Shoot)) return true;
        if (!enemy.IsKeyDown(InputType.Aim)) return false;
        float dx = guard.WorldPosition.X - enemy.WorldPosition.X;
        float d2 = Vector2.DistanceSquared(guard.WorldPosition, enemy.WorldPosition);
        return d2 < 750f * 750f && (MathF.Abs(dx) < 32f || MathF.Sign(dx) == MathF.Sign(enemy.AnimController.Dir));
    }

    private static bool AllowMelee(Character guard, Character enemy, MeleeWeapon blade, GuardCombatAction action)
    {
        bool sameRoom = guard.CurrentHull != null && guard.CurrentHull == enemy.CurrentHull &&
            guard.Submarine == enemy.Submarine;
        float dy = guard.WorldPosition.Y - enemy.WorldPosition.Y;
        var inv = guard.Inventory;
        bool loaded = sameRoom && action != GuardCombatAction.Melee && inv != null &&
            RankWeapons(inv, primaryOnly: true).Primary is { } primary && HasLoadedRound(primary);
        if (GuardCombatPolicy.CanUseMelee(sameRoom, dy, blade.Range, loaded, action)) return true;
        if (loaded || inv == null) return false;
        Item? dummy = null;
        return !Armed(guard, inv, ref dummy) &&
            GuardCombatPolicy.CanUseMelee(sameRoom, dy, blade.Range, false, action, exhausted: true);
    }

    internal static bool HasAllowedMelee(Character guard, Character enemy, GuardCombatAction action)
    {
        if (guard.Inventory is not { } inv) return false;
        var melee = RankWeapons(inv).Melee;
        return melee?.GetComponent<MeleeWeapon>() is { } blade && AllowMelee(guard, enemy, blade, action);
    }

    internal static bool ShouldReevaluateWeapon(Character guard, Item? activeWeapon, Character? enemy, GuardController? ctrl = null)
    {
        if (activeWeapon == null || activeWeapon.Removed || enemy == null || enemy.Removed) return false;
        var neuralAct = ctrl?.NeuralCombatAction ?? GuardCombatAction.None;
        if (IsGrenadeWeapon(activeWeapon))
        {
            float dist = Vector2.Distance(guard.WorldPosition, enemy.WorldPosition);
            bool smoke = IsSmokeGrenade(activeWeapon);
            bool allyNear = !smoke && HasAllyNearTarget(guard, enemy);
            bool blocked = HasCloseObstacle(guard, enemy);
            bool hasGun = HasOtherLoadedFirearm(guard, activeWeapon);
            if (neuralAct != GuardCombatAction.None)
            {
                bool safe = smoke
                    ? GuardCombatPolicy.IsSmokeSafe(dist, true, blocked, true, GuardSystem.Tactics(guard))
                    : GuardCombatPolicy.IsFragSafe(dist, true, allyNear, blocked, true, GuardSystem.Tactics(guard));
                if (!safe) return true;
                return GuardCombatPolicy.AdjustGrenadePriorityForNeural(neuralAct, 800f, smoke, hasGun) <= 0f;
            }
            bool diffRoom = guard.CurrentHull != null && enemy.CurrentHull != null && guard.CurrentHull != enemy.CurrentHull;
            bool clustered = !smoke && IsEnemyClustered(enemy);
            var role = ctrl?.TacticalRole ?? Role(guard);
            bool underFire = ctrl != null && IsUnderDirectFire(guard, enemy, ctrl.Clock, ctrl.LastDamagedAt);
            float hpRatio = guard.Vitality / MathF.Max(1f, guard.MaxVitality);
            bool coverOrLow = (ctrl?.IsTakingCover ?? false) || hpRatio < 0.55f;
            bool hasThermal = ctrl?.HasThermalOptics ?? false;
            return GuardCombatPolicy.AdjustGrenadePriority(800f, dist, smoke, allyNear, blocked, diffRoom, clustered,
                GuardSystem.Tactics(guard), hasGun, role, underFire, coverOrLow, hasThermal) <= 0f;
        }
        if (neuralAct is GuardCombatAction.ThrowFrag or GuardCombatAction.ThrowSmoke)
            return true;
        if (activeWeapon.GetComponent<MeleeWeapon>() is { } blade)
            return !AllowMelee(guard, enemy, blade, neuralAct);
        if (activeWeapon.GetComponent<RangedWeapon>() != null && !HasLoadedRound(activeWeapon))
        {
            if (HasOtherLoadedFirearm(guard, activeWeapon)) return true;
            if (guard.Inventory is { } inv && !HasSpare(inv, activeWeapon, 0) && HasAllowedMelee(guard, enemy, neuralAct))
                return true;
        }
        return false;
    }

    internal static float AdjustWeaponPriority(Character guard, Character? enemy, ItemComponent weapon, float basePriority,
        GuardController? ctrl = null)
    {
        if (basePriority <= 0f || weapon?.Item is not { } item || enemy == null || enemy.Removed) return basePriority;
        if (IsGrenadeWeapon(item))
        {
            float dist = Vector2.Distance(guard.WorldPosition, enemy.WorldPosition);
            bool smoke = IsSmokeGrenade(item);
            bool allyNear = !smoke && HasAllyNearTarget(guard, enemy);
            bool blocked = HasCloseObstacle(guard, enemy);
            bool hasGun = HasOtherLoadedFirearm(guard, item);
            var cfg = GuardSystem.Tactics(guard);
            var neuralAct = ctrl?.NeuralCombatAction ?? GuardCombatAction.None;
            if (neuralAct != GuardCombatAction.None)
            {
                bool safe = smoke
                    ? GuardCombatPolicy.IsSmokeSafe(dist, true, blocked, true, cfg)
                    : GuardCombatPolicy.IsFragSafe(dist, true, allyNear, blocked, true, cfg);
                if (!safe) return 0f;
                return GuardCombatPolicy.AdjustGrenadePriorityForNeural(neuralAct, basePriority, smoke, hasGun);
            }
            bool diffRoom = guard.CurrentHull != null && enemy.CurrentHull != null && guard.CurrentHull != enemy.CurrentHull;
            bool clustered = !smoke && IsEnemyClustered(enemy);
            var role = ctrl?.TacticalRole ?? Role(guard);
            bool underFire = ctrl != null && IsUnderDirectFire(guard, enemy, ctrl.Clock, ctrl.LastDamagedAt);
            float hpRatio = guard.Vitality / MathF.Max(1f, guard.MaxVitality);
            bool coverOrLow = (ctrl?.IsTakingCover ?? false) || hpRatio < 0.55f;
            bool hasThermal = ctrl?.HasThermalOptics ?? false;
            return GuardCombatPolicy.AdjustGrenadePriority(basePriority, dist, smoke, allyNear, blocked, diffRoom, clustered,
                cfg, hasGun, role, underFire, coverOrLow, hasThermal);
        }
        if (weapon is MeleeWeapon blade &&
            !AllowMelee(guard, enemy, blade, ctrl?.NeuralCombatAction ?? GuardCombatAction.None))
            return 0f;
        if (weapon is RangedWeapon)
        {
            bool loaded = HasLoadedRound(item);
            if (loaded) return basePriority;
            return GuardCombatPolicy.AdjustFirearmPriority(basePriority, false, HasOtherLoadedFirearm(guard, item));
        }
        return basePriority;
    }

    internal static bool HasAllyNearTarget(Character guard, Character enemy)
    {
        const float r2 = GuardCombatPolicy.GrenadeAllyClearDist * GuardCombatPolicy.GrenadeAllyClearDist;
        Vector2 targetPos = enemy.WorldPosition;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var c = list[i];
            if (c == guard || c == enemy || c.Removed || c.IsDead || c.IsIncapacitated || !c.IsHuman) continue;
            if (!GuardSystem.SameSquad(guard, c) && GuardSystem.IsHostile(guard, c)) continue;
            if (Vector2.DistanceSquared(c.WorldPosition, targetPos) < r2) return true;
        }
        return false;
    }

    internal static bool IsEnemyClustered(Character enemy)
    {
        const float r2 = GuardCombatPolicy.GrenadeMinSafeDist * GuardCombatPolicy.GrenadeMinSafeDist;
        Vector2 targetPos = enemy.WorldPosition;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var c = list[i];
            if (c == enemy || c.Removed || c.IsDead || c.IsIncapacitated || !c.IsHuman || c.TeamID != enemy.TeamID) continue;
            if (Vector2.DistanceSquared(c.WorldPosition, targetPos) < r2) return true;
        }
        return false;
    }

    internal static bool HasCloseObstacle(Character guard, Character enemy)
    {
        if (guard.Submarine == null || guard.Submarine != enemy.Submarine) return false;
        if (!GuardBarrier.Trace(guard, enemy.AnimController.MainLimb.WorldPosition, out var hit)) return false;
        const float clear2 = GuardCombatPolicy.GrenadeObstacleClearDist * GuardCombatPolicy.GrenadeObstacleClearDist;
        return Vector2.DistanceSquared(guard.WorldPosition, hit.Point) < clear2;
    }

    internal static bool ShouldCrouchDoubleStack(Character guard, Character enemy, Func<Character,bool> engaging)
    {
        if (guard.CurrentHull is not { } hull) return false;
        if (guard.AnimController is not HumanoidAnimController { OnGround: true, InWater: false, IsClimbing: false, Stairs: null }) return false;
        Vector2 gPos = guard.WorldPosition;
        float enemyX = enemy.WorldPosition.X;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var ally = list[i];
            if (ally == guard || ally == enemy || ally.Removed || ally.IsDead || ally.IsIncapacitated ||
                !ally.IsHuman || ally.CurrentHull != hull || !GuardSystem.SameSquad(guard, ally)) continue;
            if (!engaging(ally)) continue;
            Vector2 aPos = ally.WorldPosition;
            var cfg = GuardSystem.Tactics(guard);
            if (GuardCombatPolicy.ShouldCrouchForDoubleStack(gPos.X, gPos.Y, enemyX, aPos.X, aPos.Y, cfg))
                return true;
        }
        return false;
    }

    internal static bool HasBlockingAllyInLineOfFire(Character guard, Character enemy)
    {
        if (guard.Submarine != enemy.Submarine) return false;
        Vector2 gPos = guard.WorldPosition, ePos = enemy.WorldPosition;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var ally = list[i];
            if (ally == guard || ally == enemy || ally.Removed || ally.IsDead || ally.IsIncapacitated ||
                !ally.IsHuman || ally.Submarine != guard.Submarine || !GuardSystem.SameSquad(guard, ally)) continue;
            bool crouched = ally.AnimController is HumanoidAnimController { Crouching: true } ||
                ally.IsKeyDown(InputType.Crouch);
            Vector2 aPos = ally.WorldPosition;
            if (GuardCombatPolicy.IsAllyBlockingLineOfFire(gPos.X, gPos.Y, ePos.X, ePos.Y, aPos.X, aPos.Y, crouched))
                return true;
        }
        return false;
    }

    internal static bool HasSquadNearDoor(Character guard, Door door)
    {
        Vector2 doorPos = door.Item.WorldPosition;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var ally = list[i];
            if (ally == guard || ally.Removed || ally.IsDead || ally.IsIncapacitated ||
                !ally.IsHuman || ally.Submarine != guard.Submarine || !GuardSystem.SameSquad(guard, ally)) continue;
            if (Vector2.DistanceSquared(ally.WorldPosition, doorPos) < 140f * 140f) return true;
        }
        return false;
    }

    private static bool CanOperateDoor(Character guard, Door door)
    {
        if (!door.HasAccess(guard)) return false;
        Vector2 gPos = guard.WorldPosition;
        if ((door.HasIntegratedButtons || door.ToggleWhenClicked) &&
            Vector2.DistanceSquared(gPos, door.Item.WorldPosition) <= 220f * 220f)
            return true;
        // Single-hop external wall button/switch directly wired to toggle/set_state (skip complex multi-gate circuits).
        var conns = door.Item.Connections;
        if (conns == null) return false;
        for (int i = 0; i < conns.Count; i++)
        {
            var conn = conns[i];
            if (conn.IsOutput || (!conn.Name.Equals("toggle", StringComparison.OrdinalIgnoreCase) &&
                !conn.Name.Equals("set_state", StringComparison.OrdinalIgnoreCase))) continue;
            var recips = conn.Recipients;
            for (int j = 0; j < recips.Count; j++)
            {
                var srcItem = recips[j].Item;
                if (srcItem == null || srcItem.Removed || srcItem.Submarine != guard.Submarine || srcItem.Condition <= 0) continue;
                var ctrl = srcItem.GetComponent<Controller>();
                if (ctrl == null || !ctrl.HasRequiredItems(guard, addMessage: false)) continue;
                if (Vector2.DistanceSquared(gPos, srcItem.WorldPosition) <= 220f * 220f)
                    return true;
            }
        }
        return false;
    }

    private static bool DoorBlockedBySquad(Character guard, Door door, Hull closedSide)
    {
        Vector2 doorPos = door.Item.WorldPosition;
        var list = Character.CharacterList;
        for (int k = 0; k < list.Count; k++)
        {
            var ally = list[k];
            if (ally == guard || ally.Removed || ally.IsDead || ally.IsIncapacitated ||
                !ally.IsHuman || ally.Submarine != guard.Submarine || !GuardSystem.SameSquad(guard, ally)) continue;
            float d2 = Vector2.DistanceSquared(ally.WorldPosition, doorPos);
            if (d2 < 95f * 95f || (ally.CurrentHull == closedSide && d2 < 200f * 200f))
                return true;
        }
        return false;
    }

    internal static bool TryCloseDoorBehind(Character guard, Hull fromHull, Hull toHull, bool emergencyGrenade = false)
    {
        var gaps = toHull.ConnectedGaps;
        for (int i = 0; i < gaps.Count; i++)
        {
            var gap = gaps[i];
            if (gap.Removed || !gap.IsRoomToRoom) continue;
            if (gap.ConnectedDoor is not { } door || door.Item.Removed || door.IsBroken || door.IsStuck ||
                door.IsJammed || door.BotsShouldKeepOpen || door.IsHorizontal || !door.IsOpen) continue;
            bool linksFrom = false;
            var linked = gap.linkedTo;
            for (int j = 0; j < linked.Count; j++)
            {
                if (linked[j] == fromHull) { linksFrom = true; break; }
            }
            if (!linksFrom) continue;
            if (!emergencyGrenade && GuardSystem.IsSniperWatchingRoom(guard, fromHull)) continue;
            if (!CanOperateDoor(guard, door)) continue;
            if (DoorBlockedBySquad(guard, door, fromHull)) continue;
            door.TrySetState(open: false, isNetworkMessage: false, sendNetworkMessage: true);
            return true;
        }
        return false;
    }

    internal static bool TrySealHazardDoor(Character guard, Hull safeHull)
    {
        bool selfDry = safeHull.WaterPercentage < 20f && safeHull.FireCount == 0 && safeHull.LethalPressure <= 0f;
        if (!selfDry) return false;
        var gaps = safeHull.ConnectedGaps;
        for (int i = 0; i < gaps.Count; i++)
        {
            var gap = gaps[i];
            if (gap.Removed || !gap.IsRoomToRoom) continue;
            if (gap.ConnectedDoor is not { } door || door.Item.Removed || door.IsBroken || door.IsStuck ||
                door.IsJammed || door.BotsShouldKeepOpen || door.IsHorizontal || !door.IsOpen) continue;
            Hull? hazardHull = null;
            var linked = gap.linkedTo;
            for (int j = 0; j < linked.Count; j++)
            {
                if (linked[j] is Hull other && other != safeHull && !other.Removed && other.Submarine == safeHull.Submarine)
                {
                    if (GuardCombatPolicy.ShouldSealHazardDoor(true, other.WaterPercentage, other.FireCount, other.LethalPressure > 0f))
                    {
                        hazardHull = other;
                        break;
                    }
                }
            }
            if (hazardHull == null) continue;
            if (GuardSystem.IsSniperWatchingRoom(guard, hazardHull)) continue;
            if (!CanOperateDoor(guard, door)) continue;
            if (DoorBlockedBySquad(guard, door, hazardHull)) continue;
            door.TrySetState(open: false, isNetworkMessage: false, sendNetworkMessage: true);
            return true;
        }
        return false;
    }

    internal static bool TryOpenBlockingDoor(Character guard, Hull fromHull, Hull goalHull)
    {
        if (fromHull == goalHull || guard.BothHandsDisabled || guard.LockHands) return false;
        var gaps = fromHull.ConnectedGaps;
        for (int i = 0; i < gaps.Count; i++)
        {
            var gap = gaps[i];
            if (gap.Removed || !gap.IsRoomToRoom) continue;
            if (gap.ConnectedDoor is not { IsOpen: false, IsBroken: false } door || door.Item.Removed ||
                door.IsStuck || door.IsJammed) continue;
            Hull? other = null;
            var linked = gap.linkedTo;
            for (int j = 0; j < linked.Count; j++)
            {
                if (linked[j] is Hull h && h != fromHull && HunterPatrol.LeadsTo(fromHull, h, goalHull))
                {
                    other = h;
                    break;
                }
            }
            if (other == null) continue;
            if (other.WaterPercentage >= 35f || other.FireCount > 0 || other.LethalPressure > 0f) continue;
            if (!CanOperateDoor(guard, door)) continue;
            door.TrySetState(open: true, isNetworkMessage: false, sendNetworkMessage: true);
            return true;
        }
        return false;
    }

    internal enum CalloutKind { GrenadeFlee, CoverReload, SniperOverwatch, FlashBreach, BuddyDown, BloodRush, LastStand, HazardSeal }

    private static readonly string[] CalloutsZh =
    [
        "手雷！散开！",
        "换弹，掩护我！",
        "高点已架枪！",
        "闪光突入！",
        "队友倒了，小心！",
        "目标重伤，压上去！",
        "稳住，守住死角！",
        "隔壁危险，封门！"
    ];

    private static readonly string[] CalloutsEn =
    [
        "Grenade! Move!",
        "Reloading, cover me!",
        "Overwatch set!",
        "Flash out, breaching!",
        "Man down!",
        "Target's hurt, push!",
        "Hold the choke!",
        "Sealing breach!"
    ];

    internal static void SpeakCallout(Character guard, CalloutKind kind)
    {
        if (GuardSystem.SparringMode) return;
        if (guard.Removed || guard.IsDead || guard.IsIncapacitated || guard.LockHands) return;
        bool zh = GameSettings.CurrentConfig.Language.ToString().Contains("Chinese", StringComparison.OrdinalIgnoreCase);
        string line = (zh ? CalloutsZh : CalloutsEn)[(int)kind];
        guard.Speak(line, ChatMessageType.Default, delay: 0f);
    }
    internal static Item? Hand(Character actor, int hand) =>
        actor.Inventory.GetItemInLimbSlot(hand == 0 ? InvSlotType.RightHand : InvSlotType.LeftHand);

    internal static GuardTacticalRole Role(Character actor)
    {
        for (int h = 0; h < 2; h++)
        {
            if (Hand(actor,h) is not { Condition: > 0, OwnInventory: { } slots } gun ||
                gun.GetComponent<RangedWeapon>() == null) continue;
            for (int i = 0; i < slots.Capacity; i++)
                if (slots.GetItemAt(i) is { Condition: > 0 } sight &&
                    (sight.HasTag(Zoom6) || sight.HasTag(Zoom8))) return GuardTacticalRole.Sniper;
        }
        return GuardCombatPolicy.Role(actor.HumanPrefab.Identifier.Value, false);
    }

    private static int CountSpareAmmo(Inventory inv, int depth)
    {
        int spare = 0;
        for (int i = 0; i < inv.Capacity; i++)
        {
            if (inv.GetItemsAt(i) is not IReadOnlyList<Item> stack) continue;
            for (int j = 0; j < stack.Count; j++)
            {
                var item = stack[j];
                if (item.Removed || item.Condition <= 0 || item.GetComponent<RangedWeapon>() != null) continue;
                if (item.GetComponent<VirtualizedMagazine>() is { LoadedCount: > 0 } ||
                    item.GetComponent<Projectile>() != null)
                {
                    if (++spare >= 3) return 3;
                }
                else if (depth < 2 && item.OwnInventory is { } bag && bag.Container is not VirtualizedMagazine)
                {
                    spare += CountSpareAmmo(bag, depth + 1);
                    if (spare >= 3) return 3;
                }
            }
        }
        return spare;
    }

    internal static double AmmoRatio(Character actor)
    {
        var inv = actor.Inventory;
        if (inv == null) return 0;
        double best = 0;
        int cap = inv.Capacity;
        for (int i = 0; i < cap; i++)
        {
            var item = inv.GetItemAt(i);
            if (item == null || item.Removed || item.Condition <= 0) continue;
            if (!IsGrenadeWeapon(item) && item.GetComponent<RangedWeapon>() != null)
            {
                int rounds = Ammunition(item, out int max);
                if (max > 0) best = Math.Max(best, (double)rounds / max);
            }
        }
        int spare = CountSpareAmmo(inv, 0);
        return Math.Clamp(best * 0.65 + Math.Min(1, spare / 3d) * 0.35, 0, 1);
    }

    internal static bool IsWaterSafe(Character actor)
    {
        if (actor.PressureProtection >= 1000f) return true;
        var outer = actor.Inventory?.GetItemInLimbSlot(InvSlotType.OuterClothes);
        return outer is { Removed: false, Condition: > 0 } &&
            (outer.HasTag(DivingTag) || outer.HasTag(DeepDivingTag));
    }

    internal static void RoomHazard(Hull room, out double water, out double fire, out double breach)
    {
        if (room.Removed) { water = fire = breach = 0; return; }
        water = Math.Clamp(room.WaterPercentage / 100d, 0, 1);
        fire = room.FireCount > 0 ? Math.Clamp(0.45 + room.FireCount * 0.25, 0, 1) : 0;
        double b = room.LethalPressure > 0 ? 1 : 0;
        if (b < 1)
        {
            var gaps = room.ConnectedGaps;
            for (int i = 0; i < gaps.Count; i++)
            {
                var gap = gaps[i];
                if (gap.Removed) continue;
                if (!gap.IsRoomToRoom && gap.Open > 0.1f) { b = 1; break; }
                if (gap.ConnectedDoor is { Stuck: > 50f }) b = Math.Max(b, 0.55);
            }
        }
        breach = b;
    }

    internal static Door? Entry(Hull from, Hull target)
    {
        foreach (var gap in from.ConnectedGaps)
        {
            if (gap.Removed || !gap.IsRoomToRoom || gap.ConnectedDoor is not { IsHorizontal: false } door ||
                door.Item.Removed) continue;
            foreach (var link in gap.linkedTo)
                if (link == target) return door;
        }
        return null;
    }

    internal static bool ClearLine(Character actor, Vector2 point, Hull room, bool clearRoom)
    {
        if (actor.CurrentHull is not { } here || actor.Submarine != room.Submarine ||
            here != room && Entry(here,room) == null ||
            GuardBarrier.Trace(actor,point,out _)) return false;
        foreach (var other in Character.CharacterList)
        {
            if (other == actor || other.Removed || other.IsDead || other.TeamID != actor.TeamID) continue;
            if (clearRoom && (other.CurrentHull == room || Vector2.DistanceSquared(other.WorldPosition,point) <
                GuardCombatPolicy.GrenadeAllyClearDist * GuardCombatPolicy.GrenadeAllyClearDist)) return false;
            if (GuardHeatContacts.NearLine(other.WorldPosition,actor.WorldPosition,point,75)) return false;
        }
        return true;
    }

    internal static bool Aligned(Character actor, Item gun, Vector2 point, float dt)
    {
        actor.AnimController.TargetDir = point.X >= actor.WorldPosition.X ? Direction.Right : Direction.Left;
        actor.CursorPosition = point - actor.Submarine.Position;
        actor.SetInput(InputType.Aim,false,true);
        gun.SecondaryUse(dt,actor);
        var line = point - gun.WorldPosition;
        float tol = IsGrenadeWeapon(gun) ? .86f : .97f;
        return gun.body != null && line.LengthSquared() > 1 &&
            Vector2.Dot(VectorExtensions.Forward(gun.body.TransformedRotation),line) > tol * line.Length();
    }

    internal static int Ammunition(Item gun, out int capacity)
    {
        capacity = 0;
        if (IsGrenadeWeapon(gun) || LoadedRound(gun)?.Item.ParentInventory is not ItemInventory slot) return 0;
        if (slot.Container is VirtualizedMagazine mag)
        {
            capacity = mag.MaxSize;
            return mag.LoadedCount;
        }
        int count = 0;
        for (int i = 0; i < slot.Container.MainContainerCapacity; i++)
        {
            capacity += slot.Container.GetMaxStackSize(i);
            if (slot.GetItemsAt(i) is not IReadOnlyList<Item> stack) continue;
            for (int j = 0; j < stack.Count; j++)
                if (stack[j].Condition > 0 && stack[j].GetComponent<Projectile>() != null) count++;
        }
        return count;
    }

    private static readonly InvSlotType[] handSlots = [InvSlotType.RightHand, InvSlotType.LeftHand];
    internal static Item? EquipGrenade(Character actor)
    {
        var inv = actor.Inventory;
        Item? selected = null;
        for (int i = 0; i < inv.Capacity; i++)
        {
            var item = inv.GetItemAt(i);
            if (!IsLethalGrenade(item) || item == null || !HasLoadedRound(item)) continue;
            selected = item;
            if (item.Prefab.Identifier == "deep_stun_grenade_weapon") break;
        }
        if (selected == null || selected == Hand(actor,0) || selected == Hand(actor,1)) return selected;
        if (inv.TryPutItem(selected,actor,handSlots)) return selected;
        if (Hand(actor,0) is { } held && inv.TryPutItem(held,actor,CharacterInventory.AnySlot) &&
            inv.TryPutItem(selected,actor,handSlots)) return selected;
        return null;
    }

    private static readonly Identifier[] treatable = ["bleeding".ToIdentifier(), "deep_gunwound".ToIdentifier(),
        "damage".ToIdentifier(), "burn".ToIdentifier()];
    internal static bool Heal(Character actor)
    {
        Item? best = null;
        Limb? target = null;
        float score = 0;
        foreach (var type in treatable)
        {
            float strength = 0;
            Limb? worst = null;
            foreach (var limb in actor.AnimController.Limbs)
            {
                if (limb.IsSevered) continue;
                float value = actor.CharacterHealth.GetAfflictionStrength(type,limb,false);
                if (value <= strength) continue;
                strength = value;
                worst = limb;
            }
            if (worst == null) continue;
            FindTreatment(actor,actor.Inventory,type,strength,worst,0,ref best,ref target,ref score);
        }
        if (best == null || target == null) return false;
        best.ApplyTreatment(actor,actor,target);
        return true;
    }

    private static void FindTreatment(Character actor, Inventory inv, Identifier type, float strength, Limb limb,
        int depth, ref Item? best, ref Limb? target, ref float score)
    {
        for (int i = 0; i < inv.Capacity; i++)
        {
            if (inv.GetItemAt(i) is not { Removed: false, Condition: > 0, NonInteractable: false } item) continue;
            if (depth < 2 && item.OwnInventory is { } nested && item.GetComponent<RangedWeapon>() == null)
                FindTreatment(actor,nested,type,strength,limb,depth+1,ref best,ref target,ref score);
            if (!item.UseInHealthInterface || item.Prefab.RequireAmputableLimb ||
                actor.AnimController.FunctionalHandCount < item.Prefab.UseInHealthInterfaceMinHandsRequired) continue;
            float suitability = item.Prefab.GetTreatmentSuitability(type) * strength;
            if (suitability <= score) continue;
            best = item;
            target = limb;
            score = suitability;
        }
    }

    private static bool LiveAmmo(Item item)
    {
        if (item.Condition <= 0 || item.Removed) return false;
        if (item.GetComponent<Projectile>() != null) return true;
        if (item.OwnInventory is not { } inv || item.GetComponent<RangedWeapon>() != null) return false;
        if (inv.Container is VirtualizedMagazine mag) return mag.LoadedCount > 0;
        for (int i = 0; i < inv.Container.MainContainerCapacity; i++)
            if (inv.GetItemAt(i) is { Condition: > 0 } round && round.GetComponent<Projectile>() != null) return true;
        return false;
    }

    // A full magazine well still accepts a compatible spare after the empty magazine is ejected.
    private static bool Fits(Item gun, Item ammo)
    {
        var rules = gun.OwnInventory?.Container.ContainableItems;
        if (rules == null) return false;
        for (int i = 0; i < rules.Count; i++)
            if (rules[i].MatchesItem(ammo)) return true;
        return false;
    }

    private static bool HasSpare(Inventory inv, Item gun, int depth)
    {
        for (int i = 0; i < inv.Capacity; i++)
        {
            if (inv.GetItemsAt(i) is not IReadOnlyList<Item> stack) continue;
            for (int j = 0; j < stack.Count; j++)
            {
                Item item = stack[j];
                if (item == gun || item.Removed || item.GetComponent<RangedWeapon>() != null) continue;
                if (!item.NonInteractable && LiveAmmo(item) && Fits(gun,item)) return true;
                if (depth < 3 && item.OwnInventory is { } bag && bag.Container is not VirtualizedMagazine &&
                    HasSpare(bag,gun,depth+1)) return true;
            }
        }
        return false;
    }

    internal static bool Armed(Character actor, Inventory inv, ref Item? primary, int depth = 0)
    {
        for (int i = 0; i < inv.Capacity; i++)
        {
            if (inv.GetItemsAt(i) is not IReadOnlyList<Item> stack) continue;
            for (int j = 0; j < stack.Count; j++)
            {
                var item = stack[j];
                if (item.Removed || item.Condition <= 0 || IsGrenadeWeapon(item)) continue;
                if (item.GetComponent<RangedWeapon>() != null)
                {
                    if (HasLoadedRound(item) || HasSpare(actor.Inventory,item,0)) return true;
                    if (primary == null || Hand(actor,0) == item) primary = item;
                }
                else if (depth < 3 && item.OwnInventory is { } bag && bag.Container is not VirtualizedMagazine &&
                    Armed(actor,bag,ref primary,depth+1)) return true;
            }
        }
        return false;
    }

    private static bool SafeLootRoom(Character actor, Hull here, Hull room)
    {
        if (room.Removed || room.Submarine != here.Submarine || room.FireCount > 0 ||
            room.LethalPressure > 0 || room.WaterPercentage > 50) return false;
        if (room == here) return true;
        foreach (var gap in here.ConnectedGaps)
        {
            if (gap.Removed || !gap.IsRoomToRoom || gap.ConnectedDoor is { IsOpen: false, IsBroken: false } door &&
                actor.AIController.SteeringManager is IndoorsSteeringManager indoors && !indoors.CanAccessDoor(door)) continue;
            foreach (var link in gap.linkedTo)
                if (link == room) return true;
        }
        return false;
    }

    internal static bool LootPosition(Character actor, Hull here, Item item, Hull? danger, out Vector2 pos)
    {
        var owner = item.ParentInventory?.Owner as Character;
        pos = owner?.WorldPosition ?? item.WorldPosition;
        var room = owner?.CurrentHull ?? item.CurrentHull;
        return (item.ParentInventory == null || owner is { IsDead: true, Removed: false, Enabled: true }) &&
            !item.Removed && item.Condition > 0 && !item.NonInteractable && room != null && room != danger &&
            SafeLootRoom(actor,here,room);
    }

    internal static bool UsefulLoot(Item item, Item? primary)
    {
        bool gun = item.GetComponent<RangedWeapon>() != null;
        return GuardCombatPolicy.CanTake(item.ParentInventory == null,item.ParentInventory?.Owner is Character { IsDead: true },
            gun && HasLoadedRound(item),!gun && primary != null && LiveAmmo(item) && Fits(primary,item));
    }

    internal static Item? FindLoot(Character actor, Hull here, Item? primary, Hull? danger)
    {
        Item? best = null;
        float closest = float.MaxValue;
        foreach (var item in Item.ItemList)
        {
            if (item.ParentInventory != null && item.ParentInventory.Owner is not Character { IsDead: true }) continue;
            if (item.Removed || item.Condition <= 0 || IsGrenadeWeapon(item) ||
                !LootPosition(actor,here,item,danger,out var pos)) continue;
            float distance = Vector2.DistanceSquared(actor.WorldPosition,pos);
            if (distance >= closest || !UsefulLoot(item,primary)) continue;
            best = item;
            closest = distance;
        }
        return best;
    }
}
