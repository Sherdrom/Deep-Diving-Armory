using System.Text.Json;

internal static partial class RouteTraining
{
    private static void CheckAdjacent(Dictionary<string,Dictionary<string,int[][]>> maps,
                                      Dictionary<string,Move[]> profiles)
    {
        // One move can check exactly one of the three starting neighbors.
        int[][] star = [[1,2,3],[0],[0],[0]];
        var one = new SoloBound(star,[new(9,"arrive")]).Solve(0,1);
        if (Math.Abs(one.best-1.0/3)>1e-12 || one.hand!=one.best)
            throw new InvalidDataException("Nonuniform adjacent marker");
        foreach (string split in new[]{"train","validation"})
        foreach (var (name,graph) in maps[split])
        {
            var standard = CompilePlan(graph,profiles);
            var nearby = CompilePlan(graph,profiles,adjacent:.1);
            foreach (string profile in Speeds)
            {
                // Each worker has private propagation buffers. Both compiled plans are read-only.
                var starts = Enumerable.Range(0,graph.Length).Where(i=>graph[i].Length>=2)
                    .AsParallel().AsOrdered().WithDegreeOfParallelism(4).Select(i =>
                {
                    var reference = new SoloBound(graph,profiles[profile],standard);
                    var candidate = new SoloBound(graph,profiles[profile],nearby);
                    double[] Compare(int start,double weight)
                    {
                        var a = reference.Solve(start,weight);
                        var b = candidate.Solve(start,weight);
                        if (a.hand!=b.hand || a.best!=b.best)
                            throw new InvalidDataException("Different discovery reference");
                        return [a.hand,a.actual,b.actual,a.best];
                    }
                    double[] original = Compare(i,0), adjacent = Compare(i,1), mixed = Compare(i,.1);
                    for (int j=0;j<3;j++)
                        if (Math.Abs(.9*original[j]+.1*adjacent[j]-mixed[j])>1e-11)
                            throw new InvalidDataException("Fixed decisions changed with the hidden distribution");
                    return new {start=i,original,adjacent};
                }).ToArray();
                Console.WriteLine(JsonSerializer.Serialize(new {split,name,profile,starts}));
            }
        }
    }
}
