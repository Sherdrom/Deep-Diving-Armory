namespace DDA.EnemyAI;

// A per-seat, one-shot intervention. No episode, opposing actor or terminal information.
internal sealed class PatrolChoice(string arm)
{
    internal sealed record Neighbor(int Room, int X);
    internal sealed record Pick(int Actual, int? Left, int? Right, string Status);
    private bool consumed;

    internal Pick Select(int native, int[] legal, int x, Neighbor[] adjacent, bool eligible)
    {
        if (consumed) return new(native,null,null,"restored");
        consumed = true;
        if (!eligible) return new(native,null,null,"prefix");
        if (!legal.Contains(native) || legal.Distinct().Count()!=legal.Length ||
            adjacent.Length<2 || adjacent.Any(n=>!legal.Contains(n.Room)) ||
            adjacent.Select(n=>n.Room).Distinct().Count()!=adjacent.Length)
            return new(native,null,null,"missing");
        var sorted = adjacent.OrderBy(n=>n.X).ToArray();
        var left = sorted[0];
        var right = sorted[^1];
        if (left.X>=x || right.X<=x || sorted[1].X==left.X || sorted[^2].X==right.X)
            return new(native,null,null,"ambiguous");
        int target = arm switch { "A"=>left.Room, "B"=>right.Room, "N"=>native,
                                  _=>throw new ArgumentException(nameof(arm)) };
        return new(target,left.Room,right.Room,arm=="N" ? "sham" : "assigned");
    }
}
