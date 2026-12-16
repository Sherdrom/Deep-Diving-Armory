using Barotrauma.Items.Components;
using VCE_SRW;
using VCE_VirtualizedMagazine;

namespace DDA.EnemyAI;

internal static class GuardCombatTactics
{
    private static readonly Identifier HandGrenadeTag = "handgrenade".ToIdentifier();
    private static readonly Identifier GrenadeTag = "grenade".ToIdentifier();
    private static readonly Identifier SmokeId = "deep_m18".ToIdentifier();
    private static readonly Identifier SmokeWeaponId = "deep_m18_weapon".ToIdentifier();

    private static readonly AccessTools.FieldRef<AIObjectiveCombat, float>? checkWeaponsTimerRef =
        AccessTools.Field(typeof(AIObjectiveCombat), "checkWeaponsTimer") != null
            ? AccessTools.FieldRefAccess<AIObjectiveCombat, float>("checkWeaponsTimer")
            : null;

    internal static void TriggerWeaponReeval(AIObjectiveCombat combat)
    {
        if (checkWeaponsTimerRef != null) checkWeaponsTimerRef(combat) = 0f;
    }

    internal static bool IsSmokeGrenade(Item? item) =>
        item != null && (item.Prefab.Identifier == SmokeId || item.Prefab.Identifier == SmokeWeaponId);

    internal static bool IsGrenadeWeapon(Item? item) => item != null &&
        (item.GetComponent<Throwable>() != null ||
         item.HasTag(HandGrenadeTag) ||
         item.HasTag(GrenadeTag) ||
         item.Prefab.Subcategory == "deep_grenade");

    internal static bool IsLethalGrenade(Item? item) => IsGrenadeWeapon(item) && !IsSmokeGrenade(item);

    internal static bool HasLoadedRound(Item gun)
    {
        if (gun.Removed || gun.Condition <= 0) return false;
        var weapon = gun.GetComponent<RangedWeapon>();
        if (weapon == null) return false;
        Projectile? round;
        if (weapon is BackpackFedWeapon pack)
        {
            Item? container = null;
            round = pack.FindProjectile(ref container);
        }
        else round = weapon is SwitchableRangedWeapon switchable ? switchable.FindProjectile() : weapon.FindProjectile();
        if (round == null || round.Item.Condition <= 0) return false;
        if (round.Item.ParentInventory is ItemInventory { Container: VirtualizedMagazine mag })
            return mag.LoadedCount > 0;
        return true;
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

    internal static bool IsReloadingDry(Character guard, Item? activeWeapon) =>
        activeWeapon != null && !IsGrenadeWeapon(activeWeapon) &&
        activeWeapon.GetComponent<RangedWeapon>() != null &&
        !HasLoadedRound(activeWeapon) && !HasOtherLoadedFirearm(guard, activeWeapon);

    internal static bool ShouldReevaluateWeapon(Character guard, Item? activeWeapon, Character? enemy)
    {
        if (activeWeapon == null || activeWeapon.Removed || enemy == null || enemy.Removed) return false;
        if (IsLethalGrenade(activeWeapon))
        {
            float d2 = Vector2.DistanceSquared(guard.WorldPosition, enemy.WorldPosition);
            if (d2 < GuardCombatPolicy.GrenadeMinSafeDist * GuardCombatPolicy.GrenadeMinSafeDist) return true;
            if (HasAllyNearTarget(guard, enemy)) return true;
            return HasCloseObstacle(guard, enemy);
        }
        if (activeWeapon.GetComponent<RangedWeapon>() != null &&
            !HasLoadedRound(activeWeapon) && HasOtherLoadedFirearm(guard, activeWeapon))
            return true;
        return false;
    }

    internal static float AdjustWeaponPriority(Character guard, Character? enemy, ItemComponent weapon, float basePriority)
    {
        if (basePriority <= 0f || weapon?.Item is not { } item || enemy == null || enemy.Removed) return basePriority;
        if (IsGrenadeWeapon(item))
        {
            float dist = Vector2.Distance(guard.WorldPosition, enemy.WorldPosition);
            bool smoke = IsSmokeGrenade(item);
            bool allyNear = !smoke && HasAllyNearTarget(guard, enemy);
            bool blocked = HasCloseObstacle(guard, enemy);
            bool diffRoom = guard.CurrentHull != null && enemy.CurrentHull != null && guard.CurrentHull != enemy.CurrentHull;
            bool clustered = !smoke && IsEnemyClustered(enemy);
            return GuardCombatPolicy.AdjustGrenadePriority(basePriority, dist, smoke, allyNear, blocked, diffRoom, clustered);
        }
        if (weapon is RangedWeapon)
        {
            bool loaded = HasLoadedRound(item);
            if (loaded) return basePriority;
            return GuardCombatPolicy.AdjustFirearmPriority(basePriority, false, HasOtherLoadedFirearm(guard, item));
        }
        return basePriority;
    }

    private static bool HasAllyNearTarget(Character guard, Character enemy)
    {
        const float r2 = GuardCombatPolicy.GrenadeAllyClearDist * GuardCombatPolicy.GrenadeAllyClearDist;
        Vector2 targetPos = enemy.WorldPosition;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var c = list[i];
            if (c == guard || c == enemy || c.Removed || c.IsDead || c.IsIncapacitated || !c.IsHuman) continue;
            if (c.IsOnPlayerTeam && !GuardSystem.SameSquad(guard, c)) continue;
            if (Vector2.DistanceSquared(c.WorldPosition, targetPos) < r2) return true;
        }
        return false;
    }

    private static bool IsEnemyClustered(Character enemy)
    {
        const float r2 = GuardCombatPolicy.GrenadeMinSafeDist * GuardCombatPolicy.GrenadeMinSafeDist;
        Vector2 targetPos = enemy.WorldPosition;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var c = list[i];
            if (c == enemy || c.Removed || c.IsDead || c.IsIncapacitated || !c.IsHuman || !c.IsOnPlayerTeam) continue;
            if (Vector2.DistanceSquared(c.WorldPosition, targetPos) < r2) return true;
        }
        return false;
    }

    private static bool HasCloseObstacle(Character guard, Character enemy)
    {
        if (guard.Submarine == null || guard.Submarine != enemy.Submarine) return false;
        if (!GuardBarrier.Trace(guard, enemy.AnimController.MainLimb.WorldPosition, out var hit)) return false;
        const float clear2 = GuardCombatPolicy.GrenadeObstacleClearDist * GuardCombatPolicy.GrenadeObstacleClearDist;
        return Vector2.DistanceSquared(guard.WorldPosition, hit.Point) < clear2;
    }

    internal static bool ShouldCrouchDoubleStack(Character guard, Character enemy)
    {
        if (guard.CurrentHull is not { } hull) return false;
        if (guard.AnimController is not HumanoidAnimController { OnGround: true, InWater: false, IsClimbing: false }) return false;
        Vector2 gPos = guard.WorldPosition;
        float enemyX = enemy.WorldPosition.X;
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var ally = list[i];
            if (ally == guard || ally == enemy || ally.Removed || ally.IsDead || ally.IsIncapacitated ||
                !ally.IsHuman || ally.CurrentHull != hull || !GuardSystem.SameSquad(guard, ally)) continue;
            if (!GuardSystem.IsGuardEngaging(ally)) continue;
            Vector2 aPos = ally.WorldPosition;
            if (GuardCombatPolicy.ShouldCrouchForDoubleStack(gPos.X, gPos.Y, enemyX, aPos.X, aPos.Y))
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

    internal static bool TryCloseDoorBehind(Character guard, Hull fromHull, Hull toHull)
    {
        var gaps = toHull.ConnectedGaps;
        for (int i = 0; i < gaps.Count; i++)
        {
            var gap = gaps[i];
            if (gap.Removed || !gap.IsRoomToRoom) continue;
            if (gap.ConnectedDoor is not { } door || door.Item.Removed || door.IsBroken || door.IsStuck ||
                door.IsJammed || door.BotsShouldKeepOpen || door.IsHorizontal || !door.IsOpen) continue;
            if (!(door.HasIntegratedButtons || door.ToggleWhenClicked) || !door.HasAccess(guard)) continue;
            bool linksFrom = false;
            var linked = gap.linkedTo;
            for (int j = 0; j < linked.Count; j++)
            {
                if (linked[j] == fromHull) { linksFrom = true; break; }
            }
            if (!linksFrom) continue;
            Vector2 doorPos = door.Item.WorldPosition;
            if (Vector2.DistanceSquared(guard.WorldPosition, doorPos) > 220f * 220f) continue;
            bool blockedByAlly = false;
            var list = Character.CharacterList;
            for (int k = 0; k < list.Count; k++)
            {
                var ally = list[k];
                if (ally == guard || ally.Removed || ally.IsDead || ally.IsIncapacitated ||
                    !ally.IsHuman || ally.Submarine != guard.Submarine || !GuardSystem.SameSquad(guard, ally)) continue;
                float d2 = Vector2.DistanceSquared(ally.WorldPosition, doorPos);
                if (d2 < 90f * 90f || (ally.CurrentHull == fromHull && d2 < 180f * 180f))
                {
                    blockedByAlly = true;
                    break;
                }
            }
            if (blockedByAlly) continue;
            door.TrySetState(open: false, isNetworkMessage: false, sendNetworkMessage: true);
            return true;
        }
        return false;
    }
}
