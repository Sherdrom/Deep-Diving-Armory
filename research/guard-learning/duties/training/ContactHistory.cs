using System.Text.Json;

internal static partial class RouteTraining
{
    private static void CheckContact(Dictionary<string,Dictionary<string,int[][]>> maps,
                                     Dictionary<string,Move[]> profiles,double credit)
    {
        if (!(credit>0 && credit<1)) throw new InvalidDataException("Invalid contact mixture");
        int[][] star = [[1,2,3],[0],[0],[0]];
        var one = new SoloBound(star,[new(9,"arrive")]).Solve(0,1,credit);
        var stay = new SoloBound(star,[new(1,"stay")]).Solve(0,0,credit);
        if (Math.Abs(one.best-credit-(1-credit)/3)>1e-12 ||
            Math.Abs(stay.best-credit-(1-credit)*.5*(1-Math.Pow(.7,9)))>1e-12)
            throw new InvalidDataException("Exposure credited twice or removed a later entry");
        foreach (string split in new[]{"train","validation"})
        foreach (var (name,graph) in maps[split])
        {
            var plans = new[]{0,.1,1}.Select(a=>CompilePlan(graph,profiles,contactCredit:a*credit)).ToArray();
            foreach (string profile in Speeds)
            {
                var starts = Enumerable.Range(0,graph.Length).Where(i=>graph[i].Length>=2)
                    .AsParallel().AsOrdered().WithDegreeOfParallelism(4).Select(start =>
                {
                    var solvers = plans.Select(plan=>new SoloBound(graph,profiles[profile],plan)).ToArray();
                    double[] Score(double weight)
                    {
                        var scores = solvers.Select(s=>s.Solve(start,contactCredit:weight)).ToArray();
                        var (hand,best,_) = scores[0];
                        if (scores.Any(s=>s.hand!=hand || s.best!=best || s.actual>best+1e-11))
                            throw new InvalidDataException("Reference changed");
                        return [hand,scores[0].actual,scores[1].actual,scores[2].actual,best];
                    }
                    double[] original = Score(0), combined = Score(credit), wide = Score(1);
                    for (int j=0;j<4;j++)
                        if (Math.Abs(original[j]*(1-credit)+wide[j]*credit-combined[j])>1e-11)
                            throw new InvalidDataException("History depended on unobserved marker");
                    return new {start,original,combined,wide};
                }).ToArray();
                Console.WriteLine(JsonSerializer.Serialize(new {split,name,profile,starts}));
            }
        }
    }
}
