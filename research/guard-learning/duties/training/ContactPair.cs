using System.Text.Json;

internal static partial class RouteTraining
{
    private static void CheckPerimeter(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,double credit)
    {
        if (!(credit>0 && credit<1) || setup.Order==null)
            throw new InvalidDataException("Missing contact calibration");
        var jobs = new[]{"train","validation"}.SelectMany(split=>maps[split].Select(
            pair=>(split,name:pair.Key,graph:pair.Value))).ToArray();
        var output = new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (split,name,graph) = jobs[i];
            var prior = setup with {History=CompilePlan(graph,profiles,contactCredit:.1*credit)};
            var proposed = prior with {Perimeter=.1*credit};
            var cases = Cases(new() { [name]=graph },2460101+i*1000,4096,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            {
                int[] joint = new int[16], changed = new int[2];
                double[] exact = new double[4], wide = new double[4];
                foreach (var c in cases)
                {
                    var judge = new MarkerReferee(c.Map,c.Start);
                    int[] Route(CoverageSetup policy,int length)
                    {
                        int[] trace = new int[NoMarker.Length*2];
                        int t = TimedSearch(c with {Token=NoMarker},profiles[profile],true,null,length,
                            coverage:policy,positions:trace);
                        if (t!=NoMarker.Length) throw new InvalidDataException("Missing positions");
                        return trace;
                    }
                    if (!Route(prior,0).SequenceEqual(Route(proposed,0)))
                        throw new InvalidDataException("Unreceived information changed travel");
                    int mask = 0;
                    int[][] paths = new int[4][];
                    for (int k=0;k<4;k++)
                    {
                        var policy = k<2 ? prior : proposed;
                        int length = k%2==0 ? 4 : 1;
                        var route = paths[k] = Route(policy,length);
                        if (k>=2 && !route.SequenceEqual(paths[k-2])) changed[k-2]++;
                        int when=0;
                        while (when<NoMarker.Length && route[when*2]!=c.Token[when] &&
                               route[when*2+1]!=c.Token[when]) when++;
                        if (when!=TimedSearch(c,profiles[profile],true,null,length,coverage:policy))
                            throw new InvalidDataException("Marker altered a paired decision");
                        if (when<NoMarker.Length) mask |= 1<<k;
                        exact[k] += judge.Score(route,2);
                        wide[k] += judge.Score(route,2,wide:true);
                    }
                    joint[mask]++;
                }
                rows.Add(JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,joint,exact,wide,changed}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
