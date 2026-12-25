using Barotrauma.Items.Components;
using VCE_SRW;
using VCE_VirtualizedMagazine;

namespace DDA.EnemyAI;

internal sealed class GuardObstacleFire(Character actor, HumanAIController ai, int tier)
{
    private static readonly Identifier HighPenTag = "deep_high_penetration".ToIdentifier();
    private static readonly AccessTools.FieldRef<SwitchableRangedWeapon,List<FireMode>>? fireModes =
        AccessTools.Field(typeof(SwitchableRangedWeapon),"switchableFiremodes")?.FieldType == typeof(List<FireMode>)
            ? AccessTools.FieldRefAccess<SwitchableRangedWeapon,List<FireMode>>("switchableFiremodes") : null;
    private enum AimKind { None, Route, Window, Heat }
    private AimKind kind;
    private GuardBarrier surface;
    private ushort visualContact;
    private double since, retryAfter;
    private SteeringPath? blockedPath;
    private Hull? blockedFrom, blockedGoal;
    private Vector2 blockedDestination;
    private readonly List<InvSlotType> equipSlots = new(3);
    private int doorShots, wallShots, heatShots;
    internal GuardHeatContacts Heat { get; } = new();
    internal float HelmetRange { private get; set; }
    internal GuardOptics.Scope Scope { private get; set; }
    internal Item? FiringWeapon { get; private set; }
    internal Item? AimedWeapon { get; private set; }
    internal bool ShotBlocked { get; private set; }
    internal bool BreachingTo(Hull goal, double now) =>
        blockedGoal == goal && blockedFrom == actor.CurrentHull && now - since <= GuardCombatPolicy.BreachTimeout;
    internal void Fired()
    {
        if (FiringWeapon == null) return;
        if (kind == AimKind.Heat) heatShots++;
        else if (surface.Entity is Structure) wallShots++;
        else doorShots++;
    }
    internal string Describe() => $"barrier={kind} surface={surface.Entity?.ID ?? 0} section={surface.Section} doorShots={doorShots} wallShots={wallShots} heatShots={heatShots}";

    internal void Cancel()
    {
        if (kind == AimKind.None) return;
        kind = AimKind.None;
        blockedPath = null;
        blockedFrom = blockedGoal = null;
        surface = default;
        AimedWeapon = null;
        actor.ClearInput(InputType.Shoot);
        actor.ClearInput(InputType.Aim);
        ai.AutoFaceMovement = true;
    }

    internal bool Window(Character enemy, double now, float dt, GuardNeuralBrain? brain, out bool approachDoor)
    {
        ShotBlocked = false;
        approachDoor = false;
        if (enemy.Submarine != actor.Submarine || ai.SteeringManager is not IndoorsSteeringManager steering) return false;
        Vector2 point = enemy.AnimController.MainLimb.WorldPosition;
        var line = GuardBarrier.TraceLayers(actor,point);
        var hit = line.First;
        if (hit.Entity is Item item && item.GetComponent<Door>() is { IsOpen: false, IsBroken: false } door &&
            steering.CanAccessDoor(door))
        {
            // A transparent door can keep the native combat objective holding its aim indefinitely.
            approachDoor = actor.CurrentHull is { } here && enemy.CurrentHull is { } target && here != target &&
                door.LinkedGap is { IsRoomToRoom: true } gap && gap.linkedTo.Contains(here) && gap.linkedTo.Contains(target) &&
                !Hazard(target);
            return false;
        }
        if (!line.CanBreach(steering,out bool needsDoorDamage)) return false;
        bool fragileWall = hit.Entity is Structure w && w.MaxHealth <= 150f;
        if (!Continuing(hit,AimKind.Window,enemy) && brain != null &&
            !brain.ShouldBreachDoor(GuardCombatTactics.AmmoRatio(actor), fragileWall ? 1.0 : 0.65, aggressivePursuit:true)) return false;
        return Aim(line,needsDoorDamage,AimKind.Window,point,enemy,now,dt,brain);
    }

    internal bool TryHeat(double now, float dt, GuardCombatAction neuralAction = GuardCombatAction.None)
    {
        if (!GuardCombatPolicy.ShouldNeuralWallbang(neuralAction) ||
            ai.SteeringManager is not IndoorsSteeringManager steering ||
            !Heat.TryLocate(actor,now,HelmetRange,Scope,out var cell)) return false;
        var line = GuardBarrier.TraceLayers(actor,cell);
        return line.CanBreach(steering,out bool needsDoorDamage) &&
            Aim(line,needsDoorDamage,AimKind.Heat,cell,null,now,dt,null);
    }

    private static bool Hazard(Hull other) =>
        other.WaterPercentage >= 35f || other.FireCount > 0 || other.LethalPressure > 0f;

    internal bool Route(Vector2 destination, IndoorsSteeringManager steering, bool newPath, double now, float dt,
        bool aggressivePursuit, GuardNeuralBrain? brain)
    {
        if (now < retryAfter || actor.LockHands || actor.BothHandsDisabled ||
            actor.CurrentHull is not { Submarine: not null } room || Hull.FindHull(destination,room) is not { } goal ||
            room == goal || goal.Submarine != room.Submarine || steering.CurrentPath is not { Unreachable: true } path)
            return false;
        // SteeringSeek can leave the previous destination's failed search in place for several seconds.
        var local = destination - room.Submarine.Position;
        bool failedHere = newPath || path == blockedPath && room == blockedFrom && goal == blockedGoal &&
            Vector2.DistanceSquared(local,blockedDestination) < 1;
        if (!failedHere) return false;

        Door? blocked = null;
        bool hasPassage = false;
        foreach (var gap in room.ConnectedGaps)
        {
            if (gap.Removed || !gap.IsRoomToRoom) continue;
            // A leaking section gets a gap long before a character can cross it.
            if (gap.ConnectedWall is { } wall && !wall.SectionBodyDisabled(wall.FindSectionIndex(gap.Position))) continue;
            foreach (var link in gap.linkedTo)
            {
                if (link is not Hull other || other == room ||
                    other != goal && !HunterPatrol.LeadsTo(room,other,goal)) continue;
                hasPassage = true;
                if (gap.ConnectedDoor is not { } door || door.Item.Removed || !door.IsFullyClosed ||
                    door.IsBroken || steering.CanAccessDoor(door)) return false;
                if (blocked == null && !Hazard(other) && GuardSenses.CanInspect(actor,door.Item.WorldPosition))
                    blocked = door;
            }
        }

        var line = GuardBarrier.TraceLayers(actor,blocked?.Item.WorldPosition ?? destination);
        var hit = line.First;
        if (line.Count != 1 || !line.CanBreach(steering,out bool needsDoorDamage)) return false;
        if (blocked != null)
        {
            if (hit.Entity != blocked.Item) return false;
        }
        else if (!GuardCombatPolicy.CanBreachRouteWall(failedHere,HunterPatrol.Hops(room,goal),hasPassage,
                     hit.Separates(room,goal)) || Hazard(goal) || !GuardSenses.CanInspect(actor,hit.Point)) return false;

        if (!Continuing(hit,AimKind.Route,null) && brain != null)
        {
            double ammo = GuardCombatTactics.AmmoRatio(actor);
            double obstacle = blocked != null ? Math.Min(1.0,blocked.Stuck / 50.0 + (aggressivePursuit ? 0.5 : 0)) :
                hit.Entity is Structure { MaxHealth: <= 150f } ? 0.95 : 0.55;
            if (ammo <= 0.25 || !brain.ShouldBreachDoor(ammo,obstacle,aggressivePursuit || blocked != null)) return false;
        }
        if (!Aim(line,needsDoorDamage,AimKind.Route,hit.Point,null,now,dt,brain)) return false;
        blockedPath = path;
        blockedFrom = room;
        blockedGoal = goal;
        blockedDestination = local;
        return true;
    }

    private bool Continuing(GuardBarrier hit, AimKind next, Character? seen) =>
        kind == next && hit.SameSection(surface) && visualContact == (seen?.ID ?? 0);

    private bool CanUse(Item? gun, in GuardBarrier.Line line, bool needsDoorDamage, AimKind next, Vector2 point, double elapsed)
    {
        if (gun?.OwnInventory == null || GuardCombatTactics.IsGrenadeWeapon(gun) ||
            GuardCombatTactics.LoadedRound(gun) is not { Attack: { } attack } round ||
            needsDoorDamage && !round.DamageDoors ||
            round.Hitscan && round is not VirtualizedProjectile &&
            Vector2.DistanceSquared(gun.WorldPosition,point) > round.HitScanMaxRange * round.HitScanMaxRange) return false;
        var weapon = gun.GetComponent<RangedWeapon>();
        float reload = weapon.Reload, trigger = 0, triggerLeft = 0;
        if (weapon is SwitchableRangedWeapon sw && fireModes != null && fireModes(sw) is { } modes &&
            (uint)sw.currentFireModeSelected < modes.Count)
        {
            var mode = modes[sw.currentFireModeSelected];
            if (mode == FireMode.Safe) return false;
            if (mode == FireMode.Burst) reload = sw.burstReload;
            if (mode is FireMode.Semi or FireMode.Burst)
            {
                trigger = sw.BotReload;
                triggerLeft = sw.BotReloadTimer;
            }
        }
        if (next != AimKind.Route && GuardCombatPolicy.CanWallPierce(round.Hitscan,round.Item.HasTag(HighPenTag),
                round.MaxTargetsToHit,round.MaxStructuresToHit,line.Count)) return true;
        if (next == AimKind.Heat) return false;

        var hit = line.First;
        float remaining, damage;
        if (hit.Entity is Structure wall)
        {
            remaining = wall.MaxHealth - wall.SectionDamage(hit.Section);
            damage = attack.StructureDamage;
        }
        else
        {
            var door = (Item)hit.Entity;
            remaining = door.Condition;
            damage = attack.GetItemDamage(1f,door.Prefab.ItemDamageMultiplier);
        }
        if (damage <= 0 || attack.DamageMultiplier <= 0) return false;
        // Shoot overwrites the previous round's attack multiplier with this launcher's value.
        damage = damage / attack.DamageMultiplier * weapon.WeaponDamageModifier *
            (1f + gun.GetQualityModifier(Quality.StatType.FirepowerMultiplier) + actor.GetStatValue(StatTypes.RangedAttackMultiplier));
        float speed = 1f + actor.GetStatValue(StatTypes.RangedAttackSpeed);
        reload /= 1f + gun.GetQualityModifier(Quality.StatType.FiringRateMultiplier);
        float interval = Math.Max(reload,trigger) / speed + weapon.MaxChargeTime;
        double seconds = GuardCombatPolicy.BreachSeconds(tier,elapsed,weapon.ReloadTimer,triggerLeft,
            weapon.MaxChargeTime - weapon.CurrentChargeTime);
        int rounds = GuardCombatTactics.Ammunition(gun,out int capacity);
        if (!GuardCombatPolicy.CanBreakSurface(remaining,damage,rounds,capacity,hit.Entity is Structure,interval,seconds))
            return false;
        // A mixed magazine cannot promise the top round's damage for its entire contents.
        if (round.Item.ParentInventory is ItemInventory { Container: VirtualizedMagazine mag })
        {
            var top = mag.TopIdentifier;
            int count = 0;
            foreach (var id in mag.LoadedAmmoIdentifiers)
            {
                if (id != top) return false;
                if (++count * damage >= remaining) return true;
            }
            return false;
        }
        return true;
    }

    private bool Aim(in GuardBarrier.Line sight, bool needsDoorDamage, AimKind next, Vector2 point, Character? seen,
        double now, float dt, GuardNeuralBrain? brain)
    {
        if (now < retryAfter || actor.LockHands || actor.BothHandsDisabled || actor.Submarine == null ||
            ai.SteeringManager is not IndoorsSteeringManager steering) return false;
        var hit = sight.First;
        bool continuing = Continuing(hit,next,seen);
        double elapsed = continuing ? now - since : 0;
        if (elapsed > GuardCombatPolicy.BreachTimeout)
        {
            retryAfter = now + 2;
            Cancel();
            return false;
        }

        Item? gun = null;
        var inventory = actor.Inventory;
        int slots = next == AimKind.Heat ? 2 : inventory.Capacity + 2;
        for (int i = 0; i < slots; i++)
        {
            var candidate = i < 2 ? GuardCombatTactics.Hand(actor,i) : inventory.GetItemAt(i - 2);
            if (!CanUse(candidate,sight,needsDoorDamage,next,point,elapsed)) continue;
            gun = candidate;
            break;
        }
        if (gun == null) return false;
        if (!GuardCombatTactics.InHand(actor,gun))
        {
            equipSlots.Clear();
            foreach (var slot in gun.AllowedSlots)
                if (CharacterInventory.IsHandSlotType(slot)) equipSlots.Add(slot);
            if (!inventory.TryPutItem(gun,actor,equipSlots)) return false;
        }
        if (!continuing)
        {
            Cancel();
            kind = next;
            visualContact = seen?.ID ?? 0;
            since = now;
            if (brain != null) GuardSystem.Counters(actor).NeuralBreaches++;
        }
        surface = hit;
        if (next != AimKind.Window) ai.SteeringManager.Reset();
        ai.AutoFaceMovement = false;
        actor.AnimController.TargetDir = point.X >= actor.WorldPosition.X ? Direction.Right : Direction.Left;
        var phase = GuardPolicy.InitialAim(tier,elapsed);
        if (phase == GuardAction.Notice)
        {
            if (next == AimKind.Heat && Scope.Weapon == gun)
            {
                AimedWeapon = gun;
                actor.SetInput(InputType.Aim,false,true);
            }
            return true;
        }
        AimedWeapon = gun;
        actor.CursorPosition = point - actor.Submarine.Position;
        actor.SetInput(InputType.Aim,false,true);
        gun.SecondaryUse(dt,actor);
        if (phase != GuardAction.Engage || gun.body == null) return true;
        var line = point - gun.WorldPosition;
        float length = line.Length();
        var forward = VectorExtensions.Forward(gun.body.TransformedRotation);
        if (length < 1 || Vector2.Dot(forward,line) < .95f * length ||
            next != AimKind.Route && MathF.Abs(line.X * forward.Y - line.Y * forward.X) > 48f) return true;
        var shot = GuardBarrier.ShotLine(actor,gun,point,next == AimKind.Route ? 30 : 0);
        if (!shot.First.SameSection(hit) || shot.Count != sight.Count ||
            !shot.CanBreach(steering,out bool requiresDoorDamage))
        {
            ShotBlocked = shot.Count != 0;
            return true;
        }
        if (!CanUse(gun,shot,requiresDoorDamage,next,point,elapsed)) return true;
        var far = seen?.WorldPosition ?? point;
        if (GuardCombatTactics.LoadedRound(gun) is { MaxTargetsToHit: > 1 } && Math.Max(HelmetRange,Scope.Range) > length)
            far = gun.WorldPosition + line / length * Math.Max(HelmetRange,Scope.Range);
        if (next != AimKind.Heat && Heat.SurfaceOccupied(actor,gun.WorldPosition,far,seen,HelmetRange,Scope))
        {
            ShotBlocked = true;
            return true;
        }
        foreach (var other in Character.CharacterList)
        {
            if (other == actor || other == seen || other.Removed || other.IsDead ||
                !GuardHeatContacts.NearLine(other.WorldPosition,gun.WorldPosition,far,80)) continue;
            if (GuardSenses.CanSee(actor,other,includeIncapacitated:true))
            {
                ShotBlocked = true;
                return true;
            }
        }
        if (seen != null && !GuardSystem.HasDirectFireSlot(actor, seen, gun)) return true;
        // This permit exists only while the native held item executes this shot.
        FiringWeapon = gun;
        try { gun.Use(dt,actor); }
        finally { FiringWeapon = null; }
        return true;
    }
}
