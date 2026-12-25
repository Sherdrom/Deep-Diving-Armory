namespace DDA.EnemyAI;

// One private buffer per invocation. No policy callback, no references back to route memory.
internal sealed class RouteCapture
{
    private readonly List<int> order = new();
    private readonly List<double[]> rows = new();
    internal readonly List<double> Scores = new(); // audit only

    internal void Add(int index, double[] values, double score)
    {
        order.Add(index);
        rows.Add(values);
        Scores.Add(score);
    }

    internal static object Seal(object context, object? packet)
    {
        string wire=System.Text.Json.JsonSerializer.Serialize(new { context, packet });
        using var hash=System.Security.Cryptography.SHA256.Create();
        string binding=Convert.ToHexString(hash.ComputeHash(System.Text.Encoding.UTF8.GetBytes(wire))).ToLowerInvariant();
        return new {wire,binding};
    }

    internal object Snapshot(Func<int,int> roomId, int[] legal)
    {
        if (!order.Select(roomId).SequenceEqual(legal)) throw new InvalidOperationException("candidate order");
        return new {
            version = "route-descriptor/1",
            rows = rows.Select((values,i) => new { id=legal[i], values }).ToArray()
        };
    }
}
