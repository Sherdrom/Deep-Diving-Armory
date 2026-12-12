using System.Text.Json;

internal static partial class RouteTraining
{
    private const int Draws = 256;

    // Replay Cases' draw order while keeping the original patrol origins and all their
    // decisions fixed. In particular the intervening solo cases also consume draws.
    private static byte[][] Markers(int[][] graph, Case[] cases, int map, int originSeed=2200301)
    {
        var possibilities = cases.Select(c => c.Broad ? Reachable(graph,c.Start)
            : Enumerable.Range(0,graph.Length).Where(j=>c.Map.Distance[c.Start,j] is >=1 and <=4).ToArray()).ToArray();
        int origins = graph.Count(g=>g.Length>=2);
        int steps = NoMarker.Length;
        var result = cases.Select(_=>new byte[2*Draws*steps]).ToArray();
        for (int sample=-1;sample<2*Draws;sample++)
        {
            int seed = sample<0 ? originSeed : 2310000+sample%Draws+(sample<Draws?0:(map+1)*1000);
            var rng = new Random(seed);
            for (int j=0;j<2*cases.Length;j++)
            {
                int index = j/4*2+j%2;
                bool duo = j%4<2;
                rng.Next(origins);
                var pool = possibilities[index];
                int room = pool[rng.Next(pool.Length)];
                for (int t=0;t<steps;t++)
                {
                    if (t>0 && j%2==0 && rng.NextDouble()<.3)
                        room = graph[room][rng.Next(graph[room].Length)];
                    if (!duo) continue;
                    if (sample<0)
                    {
                        if (room!=cases[index].Token[t]) throw new InvalidDataException("Different baseline marker");
                    }
                    else result[index][sample*steps+t] = checked((byte)room);
                }
                int salt = rng.Next();
                if (duo && sample<0 && salt!=cases[index].Salt)
                    throw new InvalidDataException("Different random draw count");
            }
        }
        return result;
    }

    private static int Discover(int[][] paths, ReadOnlySpan<byte> token)
    {
        int mask=0;
        for (int k=0;k<paths.Length;k++)
        {
            var path = paths[k];
            for (int t=0;t<token.Length;t++)
                if (token[t]==path[2*t] || token[t]==path[2*t+1])
                {
                    mask |= 1<<k;
                    break;
                }
        }
        return mask;
    }

    // The allocated marker class is used only after every patrol has finished.
    private static void Allocations(KeyValuePair<string,int[][]>[] checks,
        Dictionary<string,Move[]> profiles, CoverageSetup setup, OpeningSchedule schedule, int[] draw)
    {
        var output = new List<string>[checks.Length];
        Parallel.For(0,checks.Length,new ParallelOptions { MaxDegreeOfParallelism=4 },i =>
        {
            var (name, graph) = checks[i];
            var policy = setup with { History=CompilePlan(graph,profiles) };
            var variant = policy with { Mode=CoverageMode.Unvisited, Deadline=true, WaitHistory=true };
            var rows = output[i] = new();
            var pairs = SplitPairs(name,graph).Select((p,index)=>(p.split,index)).ToArray();
            var markers = Markers(graph,pairs.Select(p=>p.split).ToArray(),i);
            foreach (string profile in Speeds)
            foreach (bool swapped in new[] {false,true})
            foreach (var group in pairs.GroupBy(p=>p.split.Radio))
            {
                int[] joint = new int[16], allocation = new int[4];
                var deltas = Enumerable.Range(0,3).Select(_=>new int[2*Draws]).ToArray();
                double[] average = new double[4], conditional = new double[4];
                double[] union = new double[3], variance = new double[3];
                foreach (var (trial,index) in group)
                {
                    var start = schedule.Pairs[draw[index]];
                    var c = trial with { FirstTick=start[swapped?1:0], PartnerTick=start[swapped?0:1] };
                    int[] Walk(CoverageSetup? rule, int length)
                    {
                        int[] path = new int[2*NoMarker.Length];
                        if (TimedSearch(c with { Token=NoMarker },profiles[profile],true,null,rule==null ? null : length,
                                        coverage:rule,positions:path)!=NoMarker.Length)
                            throw new InvalidDataException("Short marker allocation trace");
                        return path;
                    }
                    int[][] paths = [Walk(null,0), Walk(policy,4), Walk(variant,1), Walk(variant,4)];
                    var judge = new MarkerReferee(c.Map,c.Start);
                    // The paired generator retains cases 0,1,4,5,... in their original order.
                    bool mobile = index%2==0;
                    if (c.Broad!=(index/4%4==0) || !mobile && c.Token.Any(t=>t!=c.Token[0]) ||
                        !c.Broad && c.Map.Distance[c.Start,c.Token[0]] is not (>=1 and <=4))
                        throw new InvalidDataException("Generator allocation drift");
                    allocation[(c.Broad?2:0)+(mobile?1:0)]++;
                    int mask=0;
                    double[] p = new double[4];
                    for (int k=0;k<4;k++)
                    {
                        var path = paths[k];
                        for (int t=0;t<c.Token.Length;t++)
                            if (c.Token[t]==path[2*t] || c.Token[t]==path[2*t+1]) mask |= 1<<k;
                        average[k] += judge.Score(path,2);
                        p[k] = judge.Score(path,2,c.Broad,mobile);
                        conditional[k] += p[k];
                    }
                    joint[mask]++;
                    if (Discover(paths,c.Token.Select(r=>checked((byte)r)).ToArray())!=mask)
                        throw new InvalidDataException("Baseline replay changed discovery");
                    for (int sample=0;sample<2*Draws;sample++)
                    {
                        int m = Discover(paths,markers[index].AsSpan(sample*NoMarker.Length,NoMarker.Length));
                        for (int k=0;k<3;k++) deltas[k][sample] += (m>>3)-((m>>k)&1);
                    }
                    int[] merged = new int[4*NoMarker.Length];
                    for (int k=0;k<3;k++)
                    {
                        for (int t=0;t<c.Token.Length;t++)
                        {
                            Array.Copy(paths[k],2*t,merged,4*t,2);
                            Array.Copy(paths[3],2*t,merged,4*t+2,2);
                        }
                        double u = judge.Score(merged,4,c.Broad,mobile);
                        double varianceHere = 2*u-p[k]-p[3]-Math.Pow(p[k]-p[3],2);
                        if (u+1e-12<Math.Max(p[k],p[3]) || u>Math.Min(1,p[k]+p[3])+1e-12 || varianceHere < -1e-12)
                            throw new InvalidDataException("Unpaired union or impossible variance");
                        union[k] += u;
                        variance[k] += Math.Max(varianceHere,0);
                    }
                }
                rows.Add(JsonSerializer.Serialize(new { name,profile,swapped,radio=group.Key,
                                                       allocation,joint,average,conditional,union,variance,deltas }));
            }
        });
        foreach (var row in output.SelectMany(r=>r)) Console.WriteLine(row);
    }
}
