using System.Text.Json;

internal static partial class RouteTraining
{
    private static void CheckReadiness(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        var data = schedule.Delivery;
        if (data==null || data.Fresh.Length!=3 || data.Repeat.Length!=3 || setup.Order==null ||
            !(schedule.ContactCredit>0 && schedule.ContactCredit<1))
            throw new InvalidDataException("Missing path availability comparison");
        ArrivalOrder[] Tables(double[][] rates) =>
            rates.Select(row=>new ArrivalOrder(schedule.Weights,timing,[row])).ToArray();
        var fresh = Tables(data.Fresh);
        var repeated = Tables(data.Repeat);
        var jobs = new[]{"train","validation"}.SelectMany(split=>maps[split].Select(
            pair=>(split,name:pair.Key,graph:pair.Value))).ToArray();
        var output = new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (split,name,graph) = jobs[i];
            var prior = setup with {History=CompilePlan(graph,profiles,contactCredit:.1*schedule.ContactCredit)};
            var variants = new[] {prior}.Concat(Enumerable.Range(0,3).Select(j=>
                prior with {Order=fresh[j],RepeatedOrder=repeated[j]})).ToArray();
            var cases = Cases(new() { [name]=graph },2460101+i*1000,4096,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            {
                var clock = profiles[profile];
                int[] joint = new int[256], decisions = new int[2], exits = new int[2], tails = new int[2];
                int affected = 0, changed = 0;
                double[] scores = new double[8];
                double ceiling = 0;
                foreach (var c in cases)
                {
                    var judge = new MarkerReferee(c.Map,c.Start);
                    var blind = c with {Token=NoMarker};
                    int[] Travel(CoverageSetup policy,int length)
                    {
                        int[] trace = new int[NoMarker.Length*2];
                        if (TimedSearch(blind,clock,true,null,length,coverage:policy,positions:trace)!=NoMarker.Length)
                            throw new InvalidDataException("Incomplete blind rollout");
                        return trace;
                    }
                    var silent = Travel(prior,0);
                    if (variants.Skip(1).Any(v=>!silent.SequenceEqual(Travel(v,0))))
                        throw new InvalidDataException("Undelivered message changed a route");
                    bool altered = false;
                    var log = new ChoiceLog { CompareOrders=(actor,here,t)=>
                    {
                        var orders = actor.SameFirst ? repeated : fresh;
                        int bin = actor.SameFirst ? 1 : 0;
                        decisions[bin]++;
                        var a = actor.Plan(here,t,previewOrder:orders[1]);
                        var b = actor.Plan(here,t,previewOrder:orders[2]);
                        if (a[0]!=b[0]) { exits[bin]++; altered=true; }
                        else if (!a.SequenceEqual(b)) tails[bin]++;
                    }};
                    int mask = 0;
                    int[] missing = [];
                    double earlier = 0;
                    for (int k=0;k<8;k++)
                    {
                        var policy = variants[k/2];
                        int length = k%2==0 ? 4 : 1;
                        var path = Travel(policy,length);
                        int t=0;
                        while (t<NoMarker.Length && path[t*2]!=c.Token[t] && path[t*2+1]!=c.Token[t]) t++;
                        if (TimedSearch(c,clock,true,null,length,coverage:policy,audit:k==2 ? log : null)!=t)
                            throw new InvalidDataException("Preview or hidden marker changed first contact");
                        if (t<NoMarker.Length) mask |= 1<<k;
                        double p = judge.Score(path,2);
                        scores[k] += p;
                        if (k==4) { missing=path; earlier=p; }
                        if (k==6)
                        {
                            if (!missing.SequenceEqual(path)) changed++;
                            ceiling += Math.Max(earlier,p);
                        }
                    }
                    if (altered) affected++;
                    joint[mask]++;
                }
                rows.Add(JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,joint,scores,
                    decisions,exits,tails,affected,changed,ceiling}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
