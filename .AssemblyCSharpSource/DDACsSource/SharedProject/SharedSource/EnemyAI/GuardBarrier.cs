using Barotrauma.Items.Components;
using FarseerPhysics;

namespace DDA.EnemyAI;

// Trace the game's solid fixtures after the separate visual or thermal observation.
internal readonly record struct GuardBarrier(MapEntity Entity, int Section, Vector2 Point)
{
    internal bool Breakable => Entity switch
    {
        Item item => item.GetComponent<Door>() is { IsOpen: false, IsBroken: false } && !item.Indestructible &&
            !item.InvulnerableToDamage,
        Structure wall => wall.HasBody && !wall.IsPlatform && !wall.Indestructible && wall.MaxHealth > 0 &&
            wall.Prefab.MinHealth <= 0 && Section >= 0 && !wall.SectionBodyDisabled(Section),
        _ => false
    };

    internal static bool Trace(Character actor, Vector2 point, out GuardBarrier barrier, MapEntity? ignore = null)
    {
        var eye = actor.AnimController.GetLimb(LimbType.Head) ?? actor.AnimController.MainLimb;
        var body = Submarine.CheckVisibility(eye.SimPosition,eye.SimPosition + ConvertUnits.ToSimUnits(point - eye.WorldPosition),
            blocksVisibilityPredicate: ignore == null ? null : f => f.Body.UserData != ignore && f.UserData != ignore);
        barrier = default;
        if (body == null) return false;
        if (body.UserData is MapEntity entity && entity.Submarine == actor.Submarine)
        {
            var local = ConvertUnits.ToDisplayUnits(Submarine.LastPickedPosition);
            barrier = new(entity,entity is Structure wall ? wall.FindSectionIndex(local,clamp:true) : -1,
                local + (actor.Submarine?.Position ?? Vector2.Zero));
        }
        return true;
    }

    internal bool Interior(Character actor)
    {
        if (Entity is not Structure wall || actor.CurrentHull is not { } room) return false;
        var axis = wall.IsHorizontal ? Vector2.UnitY : Vector2.UnitX;
        var center = wall.SectionPosition(Section,world:true);
        float reach = (wall.IsHorizontal ? wall.Rect.Height : wall.Rect.Width) / 2f + 24;
        var a = Hull.FindHull(center - reach * axis,room);
        var b = Hull.FindHull(center + reach * axis,room);
        return a != null && b != null && a != b && a.Submarine == room.Submarine && b.Submarine == room.Submarine &&
            (a == room || b == room);
    }
}
