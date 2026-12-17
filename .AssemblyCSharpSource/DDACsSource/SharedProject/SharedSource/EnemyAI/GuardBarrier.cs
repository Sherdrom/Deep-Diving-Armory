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
        var end = eye.SimPosition + ConvertUnits.ToSimUnits(point - eye.WorldPosition);
        var body = ignore == null ? Submarine.CheckVisibility(eye.SimPosition,end) : TraceIgnoring(eye.SimPosition,end,ignore);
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

    private static MapEntity? ignore0, ignore1, ignore2;
    private static readonly Predicate<FarseerPhysics.Dynamics.Fixture> ignorePredicate = static f =>
    {
        object? b = f.Body.UserData, u = f.UserData;
        return b != ignore0 && u != ignore0 && b != ignore1 && u != ignore1 && b != ignore2 && u != ignore2;
    };

    private static FarseerPhysics.Dynamics.Body? TraceIgnoring(Vector2 from, Vector2 to, MapEntity? a, MapEntity? b = null, MapEntity? c = null)
    {
        ignore0 = a; ignore1 = b; ignore2 = c;
        try { return Submarine.CheckVisibility(from, to, blocksVisibilityPredicate: ignorePredicate); }
        finally { ignore0 = ignore1 = ignore2 = null; }
    }

    // Zero-alloc sequential trace counting 1..maxLayers breakable barriers between eye and point.
    // Returns false if 0 barriers, any non-breakable barrier (e.g. outer hull), or > maxLayers barriers block the line.
    internal static bool TraceLayers(Character actor, Vector2 point, out GuardBarrier first, out int layers, int maxLayers = 3)
    {
        first = default;
        layers = 0;
        var eye = actor.AnimController.GetLimb(LimbType.Head) ?? actor.AnimController.MainLimb;
        var end = eye.SimPosition + ConvertUnits.ToSimUnits(point - eye.WorldPosition);
        MapEntity? ig0 = null, ig1 = null, ig2 = null;
        int cap = Math.Clamp(maxLayers, 1, 3);
        for (int step = 0; step <= cap; step++)
        {
            var body = step == 0 ? Submarine.CheckVisibility(eye.SimPosition, end) : TraceIgnoring(eye.SimPosition, end, ig0, ig1, ig2);
            if (body == null) return layers >= 1;
            if (step == cap) return false; // More than maxLayers barriers in the way.
            if (body.UserData is not MapEntity entity || entity.Submarine != actor.Submarine) return false;
            var local = ConvertUnits.ToDisplayUnits(Submarine.LastPickedPosition);
            var hit = new GuardBarrier(entity, entity is Structure wall ? wall.FindSectionIndex(local, clamp: true) : -1,
                local + (actor.Submarine?.Position ?? Vector2.Zero));
            if (!hit.Breakable) return false;
            if (layers == 0) { first = hit; ig0 = entity; }
            else if (layers == 1) ig1 = entity;
            else ig2 = entity;
            layers++;
        }
        return false;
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
