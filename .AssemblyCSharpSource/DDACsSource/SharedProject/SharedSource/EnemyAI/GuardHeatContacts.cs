namespace DDA.EnemyAI;

// The firing decision receives anonymous thermal cells. Only visible contacts and verified radio
// messages enter the identification memory. All locations remain relative to the observer's boat.
internal sealed class GuardHeatContacts
{
    private readonly Dictionary<ushort,(GuardPlace Place,double Time)> bystanders = new();
    private GuardPlace seen, reported;
    private double seenAt = double.NegativeInfinity, reportedAt = double.NegativeInfinity;
    private readonly List<Vector2> readings = new();

    internal void SeeHostile(GuardPlace place, double now) { seen = place; seenAt = now; }
    internal void Report(GuardPlace place, double now) { reported = place; reportedAt = now; }
    internal void Protect(ushort visualId, GuardPlace place, double now) => bystanders[visualId] = (place,now);
    internal void Prune(double now)
    {
        if (bystanders.Count == 0) return;
        // Dictionary.Remove preserves active enumerators on this runtime.
        foreach (var pair in bystanders)
            if (now - pair.Value.Time > 3) bystanders.Remove(pair.Key);
    }

    internal static bool NearLine(Vector2 point, Vector2 start, Vector2 end, float radius)
    {
        var line = end - start;
        float length = line.LengthSquared();
        if (length < 1) return false;
        float along = Vector2.Dot(point - start,line) / length;
        return along > 0 && along <= 1 + radius / MathF.Sqrt(length) &&
            (point - start - Math.Min(along,1) * line).LengthSquared() <= radius * radius;
    }

    internal bool TryLocate(Character observer, double now, float helmet, GuardOptics.Scope scope, out Vector2 aim)
    {
        aim = default;
        if (helmet <= 0 && scope.Range <= 0 || observer.Submarine is not { } sub) return false;
        bool personal = GuardCombatPolicy.FreshHeatAnchor(seen.Sub == sub,now - seenAt);
        if (!personal && !GuardCombatPolicy.FreshHeatAnchor(reported.Sub == sub,now - reportedAt)) return false;
        var anchor = personal ? seen : reported;
        float radius = personal ? 96 : 150;
        Read(observer,helmet,scope);
        int matches = 0, match = -1;
        for (int i = 0; i < readings.Count; i++)
        {
            if ((readings[i] - anchor.World).LengthSquared() > radius * radius) continue;
            aim = readings[i];
            match = i;
            matches++;
        }
        if (matches != 1)
        {
            // A later silhouette in this cell cannot inherit the identity of the lost contact.
            seenAt = reportedAt = double.NegativeInfinity;
            return false;
        }
        var delta = aim - observer.WorldPosition;
        if (delta.LengthSquared() < 1) return false;
        var end = observer.WorldPosition + Vector2.Normalize(delta) * Math.Max(helmet,scope.Range);
        for (int i = 0; i < readings.Count; i++)
            if (i != match && NearLine(readings[i],observer.WorldPosition,end,96)) return false;
        foreach (var contact in bystanders.Values)
            if (now - contact.Time <= 3 && NearLine(contact.Place.World,observer.WorldPosition,end,110)) return false;
        return true;
    }

    private void Read(Character observer, float helmet, GuardOptics.Scope scope)
    {
        readings.Clear();
        var origin = observer.Submarine?.WorldPosition ?? Vector2.Zero;
        foreach (var body in Character.CharacterList)
        {
            if (body == observer || body.Removed || !body.Enabled || body.IsDead || body.Params.HideInThermalGoggles) continue;
            var delta = body.WorldPosition - observer.WorldPosition;
            if (delta.LengthSquared() >= helmet * helmet && !scope.Covers(observer,delta)) continue;
            var local = body.WorldPosition - origin;
            readings.Add(new Vector2(MathF.Round(local.X / 48),MathF.Round(local.Y / 48)) * 48 + origin);
        }
    }

    internal bool SurfaceOccupied(Character observer, Vector2 from, Vector2 to, Character? visible, float helmet, GuardOptics.Scope scope)
    {
        if (helmet <= 0 && scope.Range <= 0) return false;
        Read(observer,helmet,scope);
        bool matched = false;
        foreach (var cell in readings)
        {
            if (!NearLine(cell,from,to,96)) continue;
            if (visible == null || visible.Params.HideInThermalGoggles || matched || (cell - visible.WorldPosition).LengthSquared() > 40 * 40) return true;
            matched = true;
        }
        return false;
    }
}
