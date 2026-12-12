using System.Text.Json;

internal static partial class RouteTraining
{
    private static CoverageSetup ContinuePolicy(CoverageSetup setup, OpeningSchedule schedule,
        ArrivalForecast[] timing, int variant)
    {
        if (variant==13)
            return ContinuePolicy(setup,schedule,timing,12) with {CheckTail=true};
        if (variant==12)
            return ContinuePolicy(setup,schedule,timing,6) with {KeepUnvisited=true};
        double[] limits = [0,.1,.35,1];
        if (variant<0 || variant>=12 || schedule.Delivery is not { } data ||
            data.Fresh.Length!=3 || data.Repeat.Length!=3)
            throw new InvalidDataException("Invalid continuation model");
        var policy = setup with { Keep=limits[variant%4] };
        return (variant/4) switch
        {
            0 => policy,
            1 => policy with {Order=new ArrivalOrder(schedule.Weights with {Continue=1},timing)},
            _ => policy with { Order=new ArrivalOrder(schedule.Weights,timing,[data.Fresh[0]]),
                RepeatedOrder=new ArrivalOrder(schedule.Weights,timing,[data.Repeat[2]]) }
        };
    }

    private static void CompareContinuation(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        bool tail = schedule.Choice is "tail-train" or "tail-validation";
        bool fresh = tail || schedule.Choice is "keep-train" or "keep-validation";
        bool training = schedule.Choice is "continue-train" or "keep-train" or "tail-train";
        if ((fresh ? schedule.Variant.HasValue : training==schedule.Variant.HasValue) || !(schedule.ContactCredit>0 && schedule.ContactCredit<1))
            throw new InvalidDataException("Expected only the frozen model on selection maps");
        string split = training ? "train" : "validation";
        var layouts = maps[split].ToArray();
        int[] ids = tail ? [0,12,13] : fresh ? [0,6,12] : training ? Enumerable.Range(0,12).ToArray() : [0,schedule.Variant!.Value];
        var output = new List<string>[layouts.Length];
        Parallel.For(0,layouts.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph) = layouts[i];
            var prior = setup with { History=CompilePlan(graph,profiles,contactCredit:.1*schedule.ContactCredit) };
            int index = training ? i : i+maps["train"].Count;
            var cases = Cases(new() { [name]=graph },(tail ? 2480101 : fresh ? 2470101 : 2460101)+index*1000,4096,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            {
                var clock = profiles[profile];
                var policies = ids.Select(id=>ContinuePolicy(prior,schedule,timing,id)).ToArray();
                var counts = ids.Select(_=>new[] {new ContinuationCounts(),new ContinuationCounts()}).ToArray();
                var joint = ids.Select(_=>new int[16]).ToArray();
                int[] paired = new int[16];
                int suffixOnly=0;
                var sums = ids.Select(_=>new double[2]).ToArray();
                var changes = ids.Select(_=>new int[2]).ToArray();
                foreach (var c in cases)
                {
                    var judge = new MarkerReferee(c.Map,c.Start);
                    var blind = c with {Token=NoMarker};
                    int[] PathFor(CoverageSetup policy,int length,ChoiceLog? audit=null)
                    {
                        int[] path = new int[2*NoMarker.Length];
                        int t = TimedSearch(blind,clock,true,null,length,coverage:policy,positions:path,audit:audit);
                        if (t!=NoMarker.Length) throw new InvalidDataException("Blind search stopped");
                        return path;
                    }
                    var baseline = new int[2][];
                    var silent = PathFor(prior,0);
                    int control = 0, originalContinuation = 0;
                    ChoiceLog? originalLog=null;
                    int[]? originalNext=null;
                    for (int v=0;v<ids.Length;v++)
                    {
                        if (!silent.SequenceEqual(PathFor(policies[v],0)))
                            throw new InvalidDataException("A silent pair changed route");
                        int mask=0;
                        for (int k=0;k<2;k++)
                        {
                            int length = k==0 ? 4 : 1;
                            var log=tail && v>0 && k==0 ? new ChoiceLog() : null;
                            var path = PathFor(policies[v],length,log);
                            if (tail && v==1)
                            {
                                if (k==0) originalLog=log;
                                else originalNext=path;
                            }
                            if (tail && v==2)
                            {
                                if (k==1 && !path.SequenceEqual(originalNext!))
                                    throw new InvalidDataException("Future stops used after one-stop message");
                                if (k==0)
                                {
                                    var a=originalLog!.Rows;
                                    var b=log!.Rows;
                                    for (int slot=0;slot<a.Count;slot++)
                                    {
                                        if (a[slot].SequenceEqual(b[slot])) continue;
                                        if (a[slot][3]!=1 || !a[slot].Take(6).SequenceEqual(b[slot].Take(6)))
                                            throw new InvalidDataException("Immediate step changed before suffix");
                                        if (a[slot][0]<120*ArrivalForecast.Horizon) suffixOnly++;
                                        break;
                                    }
                                }
                            }
                            if (v==0) baseline[k]=path;
                            else if (!baseline[k].SequenceEqual(path)) changes[v][k]++;
                            int t=0;
                            while (t<NoMarker.Length && path[2*t]!=c.Token[t] && path[2*t+1]!=c.Token[t]) t++;
                            var measured = policies[v] with {Measures=counts[v][k]};
                            if (TimedSearch(c,clock,true,null,length,coverage:measured)!=t)
                                throw new InvalidDataException("Hidden marker changed travel");
                            if (t<NoMarker.Length) mask |= 1<<k;
                            sums[v][k] += judge.Score(path,2);
                        }
                        if (v==0) control=mask;
                        if (v==1) originalContinuation=mask;
                        if (fresh && v==2) paired[originalContinuation|(mask<<2)]++;
                        joint[v][control|(mask<<2)]++;
                    }
                }
                for (int v=0;v<ids.Length;v++)
                {
                    var kept = counts[v].Select(m=>new[]{m.Opportunities,m.Kept,m.Revised}).ToArray();
                    rows.Add(tail && v==2
                        ? JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,id=ids[v],
                            joint=joint[v],expected=sums[v],changed=changes[v],kept,paired,suffixOnly})
                        : fresh && v==2
                        ? JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,id=ids[v],
                            joint=joint[v],expected=sums[v],changed=changes[v],kept,paired})
                        : JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,id=ids[v],
                            joint=joint[v],expected=sums[v],changed=changes[v],kept}));
                }
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
