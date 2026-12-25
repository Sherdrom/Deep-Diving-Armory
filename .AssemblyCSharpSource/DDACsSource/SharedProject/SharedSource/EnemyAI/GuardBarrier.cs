using Barotrauma.Items.Components;
using FarseerPhysics;
using FarseerPhysics.Dynamics;

namespace DDA.EnemyAI;

// Trace the game's solid fixtures after the separate visual or thermal observation.
internal readonly record struct GuardBarrier(MapEntity Entity, int Section, Vector2 Point)
{
    internal bool SameSection(GuardBarrier other) => Entity == other.Entity && Section == other.Section;

    internal bool Separates(Hull room, Hull goal)
    {
        if (Entity is not Structure wall) return false;
        var axis = wall.IsHorizontal ? Vector2.UnitY : Vector2.UnitX;
        var center = wall.SectionPosition(Section,world:true);
        float reach = (wall.IsHorizontal ? wall.Rect.Height : wall.Rect.Width) / 2f + 24;
        var a = Hull.FindHull(center - reach * axis,room);
        var b = Hull.FindHull(center + reach * axis,room);
        return a == room && b == goal || b == room && a == goal;
    }

    internal struct Line
    {
        internal GuardBarrier First;
        internal int Count;
        private GuardBarrier second, third;
        private float nearest;

        internal void Add(GuardBarrier hit, float fraction)
        {
            if (Count == 0 || fraction < nearest)
            {
                (hit, First) = (First, hit);
                nearest = fraction;
            }
            if (Count == 1) second = hit;
            if (Count == 2) third = hit;
            Count++;
        }

        internal readonly bool CanBreach(IndoorsSteeringManager steering, out bool needsDoorDamage)
        {
            needsDoorDamage = false;
            if (Count is < 1 or > 3) return false;
            for (int i = 0; i < Count; i++)
            {
                var hit = i == 0 ? First : i == 1 ? second : third;
                if (hit.Entity is Structure wall)
                {
                    if (wall.Removed || !wall.HasBody || wall.Indestructible || wall.Submarine is { GodMode: true } ||
                        wall.MaxHealth <= 0 || wall.Prefab.MinHealth > 0 || hit.Section < 0 ||
                        wall.SectionBodyDisabled(hit.Section)) return false;
                    continue;
                }
                if (hit.Entity is not Item item || item.Removed || item.Condition <= 0 || item.Indestructible ||
                    item.InvulnerableToDamage || item.Prefab.ItemDamageMultiplier <= 0 ||
                    item.GetComponent<Door>() is not { Body.Enabled: true } door ||
                    !GuardCombatPolicy.AggressiveDoorBreach(door.IsFullyClosed,door.IsBroken,steering.CanAccessDoor(door)))
                    return false;
                needsDoorDamage |= !item.Prefab.DamagedByProjectiles;
            }
            return true;
        }
    }

    // Farseer's synchronous main-thread ray. Cache the delegate and collect every fixture
    // in one pass. Test door permissions only after the physics callback has returned.
    // Line embeds GuardBarrier. A static Line on GuardBarrier itself creates a
    // value-type load cycle on the game's .NET 8 runtime, even before the first cast.
    private static class RaycastState
    {
        internal static Line Pending;
        internal static Submarine? Boat;
    }

    private static readonly Func<Fixture,Vector2,Vector2,float,float> collect = static (fixture,point,_,fraction) =>
    {
        object data = fixture.Body.UserData;
        if (fixture.IsSensor || fixture.UserData is Hull || data is VineTile or "ruinroom") return -1;
        var local = ConvertUnits.ToDisplayUnits(point);
        int section = -1;
        if (data is Structure wall)
        {
            if (wall.IsPlatform || wall.StairDirection != Direction.None) return -1;
            section = wall.FindSectionIndex(local,clamp:true);
            if (section >= 0 && wall.SectionBodyDisabled(section)) return -1;
        }
        RaycastState.Pending.Add(data is MapEntity entity && entity.Submarine == RaycastState.Boat
            ? new GuardBarrier(entity,section,local + (RaycastState.Boat?.Position ?? Vector2.Zero)) : default, fraction);
        return 1f;
    };

    private static Line Cast(Character actor, Vector2 from, Vector2 end)
    {
        if (Vector2.DistanceSquared(from,end) < 0.000001f) return default;
        // A closing door's body can remain disabled until the animation finishes.
        if (actor.CurrentHull is { } room)
            foreach (var gap in room.ConnectedGaps)
                if (!gap.Removed && gap.ConnectedDoor is { IsOpen: false, IsBroken: false, Body.Enabled: false } door &&
                    MathUtils.GetLineWorldRectangleIntersection(ConvertUnits.ToDisplayUnits(from),
                        ConvertUnits.ToDisplayUnits(end),door.Item.Rect,out var intersection))
                    return new Line { Count = 1, First = new(door.Item,-1,intersection + (actor.Submarine?.Position ?? Vector2.Zero)) };
        RaycastState.Boat = actor.Submarine;
        try
        {
            GameMain.World.RayCast(collect,from,end,Physics.CollisionLevel | Physics.CollisionWall | Physics.CollisionRepairableWall);
            return RaycastState.Pending;
        }
        finally { RaycastState.Pending = default; RaycastState.Boat = null; }
    }

    internal static Line TraceLayers(Character actor, Vector2 point)
    {
        var eye = actor.AnimController.GetLimb(LimbType.Head) ?? actor.AnimController.MainLimb;
        return Cast(actor,eye.SimPosition,eye.SimPosition + ConvertUnits.ToSimUnits(point - eye.WorldPosition));
    }

    internal static bool Trace(Character actor, Vector2 point, out GuardBarrier barrier)
    {
        var line = TraceLayers(actor,point);
        barrier = line.First;
        return line.Count != 0;
    }

    // Confirm support at the next step, including platforms but never stair treads.
    // Like Cast, the synchronous physics callback must not capture a per-frame local.
    private static bool flatFloor;
    internal static bool CanStepBack(Character actor, int enemyDir)
    {
        var step = new Vector2(-enemyDir * 40f, 0);
        if (Trace(actor, actor.WorldPosition + step, out _)) return false;
        var foot = new Vector2(actor.SimPosition.X + ConvertUnits.ToSimUnits(step.X), actor.AnimController.FloorY);
        var margin = new Vector2(0, ConvertUnits.ToSimUnits(16f));
        flatFloor = false;
        GameMain.World.RayCast(static (fixture, _, normal, fraction) =>
        {
            if (fixture.IsSensor || fixture.Body.UserData is Submarine ||
                (fixture.CollidesWith & Physics.CollisionCharacter) == 0) return -1;
            flatFloor = fixture.CollisionCategories != Physics.CollisionStairs && normal.Y > .9f;
            return fraction;
        }, foot + margin, foot - margin, Physics.CollisionWall | Physics.CollisionPlatform | Physics.CollisionStairs);
        return flatFloor;
    }

    // The launcher falls back to the shoulder when the barrel extends through a wall.
    // Check the current bore direction, not just the cursor or the guard's sight line.
    internal static Line ShotLine(Character actor, Item gun, Vector2 point, float extraReach = 0)
    {
        var start = actor.AnimController.AimSourceSimPos;
        var muzzle = gun.body.SimPosition + gun.GetComponent<RangedWeapon>().TransformedBarrelPos;
        if (Cast(actor,start,muzzle).Count == 0) start = muzzle;
        var target = ConvertUnits.ToSimUnits(point - (actor.Submarine?.Position ?? Vector2.Zero));
        float distance = Vector2.Distance(start,target) + ConvertUnits.ToSimUnits(extraReach);
        return Cast(actor,start,start + VectorExtensions.Forward(gun.body.TransformedRotation) * distance);
    }
}
