using System.Text.Json;

internal static partial class RouteTraining
{
    private sealed class PrefixGroup
    {
        public int Cases, Live, Exits, Gains, Losses;
        public double Delta;
    }

    private static void FirstPrefixChange(ChoiceLog shorter,ChoiceLog longer,int newIndex,int[][] paths,
                                         int[] end,PrefixGroup[] groups,double[] scores)
    {
        int slot = -1;
        if (shorter.Rows.Count!=longer.Rows.Count) throw new InvalidDataException("Different clocks");
        for (int j=0;j<longer.Rows.Count;j++)
        {
            if (!shorter.Rows[j].SequenceEqual(longer.Rows[j])) { slot=j; break; }
        }
        int k=newIndex;
        if (slot<0 || longer.Rows[slot][0]>=120*ArrivalForecast.Horizon)
        {
            if (!paths[k-1].SequenceEqual(paths[k]))
                throw new InvalidDataException("Different travel without a choice");
            return;
        }
        var before = shorter.Rows[slot];
        var after = longer.Rows[slot];
        int step = after[0]/120;
        if (before[3]!=1 || !before.Take(5).SequenceEqual(after.Take(5)) ||
            (Math.Min(end[k-1],end[k])<=step && end[k-1]!=end[k]))
            throw new InvalidDataException("Not a paired decision");
        var message = longer.Rows.Take(slot).Last(r=>r[1]!=after[1] && r[4]==1);
        int sender=message[1], issued=message[0]/120, added=message[5+k];
        if (step-issued>2 || message.Skip(5).Take(k).Contains(added))
            throw new InvalidDataException("Stale or duplicate report changed selection");
        bool Entered(int[] trace)
        {
            if (trace[issued*2+sender]!=message[2]) throw new InvalidDataException("Unmatched sender");
            for (int t=issued+1;t<NoMarker.Length;t++)
                if (trace[2*t+sender]==added && trace[2*(t-1)+sender]!=added) return true;
            return false;
        }
        int outcome=(Entered(paths[k-1]) ? 1 : 0) | (Entered(paths[k]) ? 2 : 0);
        var row=groups[outcome];
        row.Cases++;
        if (step<Math.Min(end[k-1],end[k]))
        {
            row.Live++;
            if (before[5]!=after[5]) row.Exits++;
        }
        if (end[k]<NoMarker.Length && end[k-1]==NoMarker.Length) row.Gains++;
        if (end[k-1]<NoMarker.Length && end[k]==NoMarker.Length) row.Losses++;
        row.Delta += scores[k]-scores[k-1];
    }

    private static void PrefixDifference(Dictionary<string,int[][]> maps,Dictionary<string,Move[]> profiles,
        CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        var layouts = maps.ToArray();
        var output = new List<string>[layouts.Length];
        var options = new JsonSerializerOptions {IncludeFields=true};
        Parallel.For(0,layouts.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph) = layouts[i];
            var prior = setup with {History=CompilePlan(graph,profiles,contactCredit:.1*schedule.ContactCredit)};
            var policy = ContinuePolicy(prior,schedule,timing,12);
            var cases = Cases(new() { [name]=graph },2170301,2048,mixRanges:true).Where(c=>c.Duo).ToArray();
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            {
                var clock = profiles[profile];
                var groups = Enumerable.Range(0,3).Select(_=>Enumerable.Range(0,4)
                    .Select(_=>new PrefixGroup()).ToArray()).ToArray();
                int[] joint = new int[16];
                double[] expected = new double[4];
                for (int j=0;j<cases.Length;j++)
                {
                    var c=cases[j];
                    if (!c.Radio) continue;
                    var judge = new MarkerReferee(c.Map,c.Start);
                    var logs = Enumerable.Range(0,4).Select(_=>new ChoiceLog()).ToArray();
                    int[][] paths = new int[4][];
                    int[] end = new int[4];
                    double[] scores = new double[4];
                    int mask=0;
                    for (int k=0;k<4;k++)
                    {
                        int[] trace = paths[k] = new int[2*NoMarker.Length];
                        if (TimedSearch(c with {Token=NoMarker},clock,true,null,k+1,coverage:policy,
                            positions:trace,audit:logs[k])!=NoMarker.Length)
                            throw new InvalidDataException("Incomplete trace");
                        int t=0;
                        while (t<NoMarker.Length && trace[2*t]!=c.Token[t] && trace[2*t+1]!=c.Token[t]) t++;
                        end[k]=t;
                        if (t<NoMarker.Length) mask |= 1<<k;
                        scores[k] = judge.Score(trace,2,c.Broad,j%2==0);
                        expected[k] += scores[k];
                        if (k>0) FirstPrefixChange(logs[k-1],logs[k],k,paths,end,groups[k-1],scores);
                    }
                    joint[mask]++;
                }
                rows.Add(JsonSerializer.Serialize(new {name,profile,joint,expected,groups},options));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
