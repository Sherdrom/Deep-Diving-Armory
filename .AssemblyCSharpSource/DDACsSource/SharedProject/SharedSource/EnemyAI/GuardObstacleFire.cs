using Barotrauma.Items.Components;
using VCE_SRW;
using VCE_VirtualizedMagazine;

namespace DDA.EnemyAI;

internal sealed class GuardObstacleFire(Character actor, HumanAIController ai, int tier)
{
    private static readonly Identifier HighPenTag = "deep_high_penetration".ToIdentifier();
    private enum AimKind { None, Route, Window, Heat }
    private AimKind kind;
    private GuardBarrier surface;
    private ushort visualContact;
    private double since, retryAfter;
    private GuardPolicy timing = new(tier);
    private int doorShots, wallShots, heatShots;
    internal GuardHeatContacts Heat { get; } = new();
    internal float HelmetRange { private get; set; }
    internal GuardOptics.Scope Scope { private get; set; }
    internal Item? FiringWeapon { get; private set; }
    internal Item? AimedWeapon { get; private set; }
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
        surface = default;
        AimedWeapon = null;
        actor.ClearInput(InputType.Shoot);
        actor.ClearInput(InputType.Aim);
        ai.AutoFaceMovement = true;
    }

    internal bool Window(Character enemy, double now, float dt, GuardNeuralBrain? brain = null)
    {
        Vector2 point = enemy.AnimController.MainLimb.WorldPosition;
        if (enemy.Submarine != actor.Submarine || !GuardBarrier.Trace(actor,point,out var hit) || !hit.Breakable) return false;
        bool fragileWall = hit.Entity is Structure w && w.MaxHealth <= 150f;
        if (brain != null)
        {
            double ammo = GuardCombatTactics.AmmoRatio(actor);
            if (!brain.ShouldBreachDoor(ammo, fragileWall ? 1.0 : 0.65, aggressivePursuit: true)) return false;
            GuardSystem.Counters(actor).NeuralBreaches++;
        }
        return Aim(hit,AimKind.Window,hit.Point,enemy,now,dt);
    }

    internal bool TryHeat(double now, float dt, GuardCombatAction neuralAction = GuardCombatAction.None)
    {
        if (!GuardCombatPolicy.ShouldNeuralWallbang(neuralAction)) return false;
        if (!Heat.TryLocate(actor,now,HelmetRange,Scope,out var cell)) return false;
        if (!GuardBarrier.TraceLayers(actor,cell,out var hit,out int layers,maxLayers:3)) return false;
        return Aim(hit,AimKind.Heat,cell,null,now,dt,layers);
    }

    internal bool Route(Vector2 destination, double now, float dt, bool aggressivePursuit = false,
        GuardTacticalRole role = GuardTacticalRole.Assault, GuardNeuralBrain? brain = null)
    {
        if (actor.CurrentHull is not { } room || Hull.FindHull(destination,room) is not { } goal || goal == room ||
            ai.SteeringManager is not IndoorsSteeringManager steering || now < retryAfter) return false;
        if (GuardBarrier.Trace(actor,destination,out var wall) && wall.Breakable && wall.Interior(actor) &&
            GuardSenses.CanInspect(actor,wall.Point))
        {
            bool fragileWall = wall.Entity is Structure sw && sw.MaxHealth <= 150f;
            float ammo = (float)GuardCombatTactics.AmmoRatio(actor);
            if (brain == null || (ammo > 0.25f && brain.ShouldBreachDoor(ammo, fragileWall ? 0.95 : 0.55, aggressivePursuit)))
            {
                if (brain != null) GuardSystem.Counters(actor).NeuralBreaches++;
                return Aim(wall,AimKind.Route,wall.Point,null,now,dt);
            }
        }
        foreach (var gap in room.ConnectedGaps)
        {
            if (gap.ConnectedDoor is not { IsOpen: false, IsBroken: false } door || door.Item.Removed) continue;
            Hull? other = null;
            for (int j = 0; j < gap.linkedTo.Count; j++)
            {
                if (gap.linkedTo[j] is Hull h && h != room && HunterPatrol.LeadsTo(room, h, goal))
                {
                    other = h;
                    break;
                }
            }
            if (other == null) continue;
            bool hazardBeyond = other.WaterPercentage >= 35f || other.FireCount > 0 || other.LethalPressure > 0f;
            float ammoRatio = (float)GuardCombatTactics.AmmoRatio(actor);
            bool forceBreach = brain != null && !hazardBeyond && ammoRatio > 0.25f && (door.Stuck > 1f || (aggressivePursuit && other == goal))
                ? brain.ShouldBreachDoor(ammoRatio, Math.Min(1.0, door.Stuck / 50.0 + (aggressivePursuit ? 0.5 : 0.0)), aggressivePursuit || door.Stuck > 1f)
                : GuardCombatPolicy.AggressiveDoorBreach(tier, role, aggressivePursuit, other == goal,
                    hazardBeyond, ammoRatio, door.Stuck);
            if (forceBreach && brain != null && steering.CanAccessDoor(door)) GuardSystem.Counters(actor).NeuralBreaches++;
            if ((steering.CanAccessDoor(door) && !forceBreach) ||
                !GuardSenses.CanInspect(actor, door.Item.WorldPosition)) continue;
            var hit = new GuardBarrier(door.Item,-1,door.Item.WorldPosition);
            if (!hit.Breakable || !ISpatialEntity.CheckVisibility(door.Item,actor.AnimController.GetLimb(LimbType.Head) ??
                actor.AnimController.MainLimb,seeThroughWindows:false)) continue;
            return Aim(hit,AimKind.Route,hit.Point,null,now,dt);
        }
        return false;
    }

    private static Projectile? Round(Item gun)
    {
        var weapon = gun.GetComponent<RangedWeapon>();
        if (weapon is BackpackFedWeapon pack)
        {
            Item? container = null;
            return pack.FindProjectile(ref container);
        }
        return weapon is SwitchableRangedWeapon switchable ? switchable.FindProjectile() : weapon?.FindProjectile();
    }

    private static bool CanUse(Projectile? round, GuardBarrier hit, bool thermal, int wallLayers = 1)
    {
        if (round?.Attack == null || round.Item.Condition <= 0) return false;
        if (round.Item.ParentInventory is ItemInventory { Container: VirtualizedMagazine mag })
        {
            if (mag.LoadedCount == 0) return false;
            // Keep a short follow-up available after opening a panel.
            if (!thermal && hit.Entity is Structure && mag.LoadedCount <= Math.Min(3,mag.MaxSize / 4)) return false;
        }
        bool canHitSurface = hit.Entity is Structure || hit.Entity is Item door && (door.Prefab.DamagedByProjectiles || round.DamageDoors);
        if (!thermal) return canHitSurface && (hit.Entity is Structure ? round.Attack.StructureDamage : round.Attack.ItemDamage) > 0;
        return canHitSurface && GuardCombatPolicy.CanWallPierce(round.Hitscan, round.Item.HasTag(HighPenTag),
            round.MaxTargetsToHit, round.MaxStructuresToHit, wallLayers);
    }

    private bool Aim(GuardBarrier hit, AimKind next, Vector2 point, Character? seen, double now, float dt, int wallLayers = 1)
    {
        if (now < retryAfter || actor.BothHandsDisabled || actor.Submarine == null) return false;
        bool Suitable(Item item) => item.Condition > 0 && item.OwnInventory != null && CanUse(Round(item),hit,next == AimKind.Heat,wallLayers);
        var gun = actor.HeldItems.FirstOrDefault(Suitable) ??
            (next == AimKind.Heat ? null : actor.Inventory.AllItems.FirstOrDefault(Suitable));
        if (gun == null) return false;
        if (kind != next || hit.Entity != surface.Entity || hit.Section != surface.Section || visualContact != (seen?.ID ?? 0))
        {
            Cancel();
            kind = next;
            visualContact = seen?.ID ?? 0;
            since = now;
            timing = new(tier);
        }
        surface = hit;
        if (now - since > 5)
        {
            retryAfter = now + 2;
            Cancel();
            return false;
        }
        if (!actor.HeldItems.Contains(gun) &&
            !actor.Inventory.TryPutItem(gun,actor,gun.AllowedSlots.Where(s => (s & CharacterInventory.HandSlots) != 0))) return false;
        ai.SteeringManager.Reset();
        ai.AutoFaceMovement = false;
        actor.AnimController.TargetDir = point.X >= actor.WorldPosition.X ? Direction.Right : Direction.Left;
        var phase = timing.Decide(new GuardObservation(now,1,CueKind.None,0,false,false,false,false,0));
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
        if (length < 1 || Vector2.Dot(VectorExtensions.Forward(gun.body.TransformedRotation),line) < .95f * length) return true;
        var far = seen?.WorldPosition ?? point;
        if (Round(gun) is { MaxTargetsToHit: > 1 } && Math.Max(HelmetRange,Scope.Range) > length)
            far = gun.WorldPosition + line / length * Math.Max(HelmetRange,Scope.Range);
        if (next != AimKind.Heat && Heat.SurfaceOccupied(actor,gun.WorldPosition,far,seen,HelmetRange,Scope)) return true;
        foreach (var other in Character.CharacterList)
        {
            if (other == actor || other == seen || other.Removed || other.IsDead ||
                !GuardHeatContacts.NearLine(other.WorldPosition,gun.WorldPosition,far,80)) continue;
            if (GuardSenses.CanSee(actor,other,includeIncapacitated:true)) return true;
        }
        if (seen != null && !GuardSystem.HasDirectFireSlot(actor, seen, gun)) return true;
        // This permit exists only while the native held item executes this shot.
        FiringWeapon = gun;
        try { gun.Use(dt,actor); }
        finally { FiringWeapon = null; }
        return true;
    }
}
