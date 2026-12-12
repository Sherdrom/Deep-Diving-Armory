using System.Text.Json;

internal static partial class RouteTraining
{
    private sealed class SingleReceipt
    {
        internal int Heard, Choices, Plans, Exits, Paths;
        internal readonly int[] Joint=new int[4];
        internal double Positive, Negative;

        internal void Record(Walk before,Walk after,ChoiceLog original,ChoiceLog revised,int slot)
        {
            Joint[(before.when<NoMarker.Length ? 1 : 0)|(after.when<NoMarker.Length ? 2 : 0)]++;
            if (slot<0) return;
            Heard++;
            for (int j=0;j<=slot;j++)
                if (!original.Rows[j].SequenceEqual(revised.Rows[j]))
                    throw new InvalidDataException("Information changed a previous choice");
            // Agent 1 acts just after 0 reports. Agent 0 acts at the next poll after 1 reports.
            int[] a=original.Rows[slot+1], b=revised.Rows[slot+1];
            bool decides=a[3]==1, alters=!a.SequenceEqual(b), path=!before.trace.SequenceEqual(after.trace);
            if (!a.Take(5).SequenceEqual(b.Take(5)) || alters && !decides || path && !alters)
                throw new InvalidDataException("Changed trace without a new decision");
            if (decides) Choices++;
            if (alters) Plans++;
            if (a[5]!=b[5]) Exits++;
            if (path) Paths++;
            Positive+=Math.Max(0,after.score-before.score);
            Negative+=Math.Max(0,before.score-after.score);
        }
    }

    private static void CheckSingleReceipt(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        var jobs=new[]{"train","validation"}.SelectMany(split=>maps[split].Select(
            pair=>(split,name:pair.Key,graph:pair.Value))).ToArray();
        var output=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (split,name,graph)=jobs[i];
            var policy=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var cases=Cases(new() { [name]=graph },2540101+i*1000,4096,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows=output[i]=new();
            foreach (string profile in Speeds)
            {
                SingleReceipt[] cells=[new(),new(),new(),new()];
                foreach (var c in cases)
                {
                    var judge=new MarkerReferee(c.Map,c.Start);
                    Walk Run(ChoiceLog log,int slot=-1)
                    {
                        var path=new int[2*NoMarker.Length];
                        var clock=profiles[profile];
                        int end=TimedSearch(c with {Token=NoMarker},clock,true,null,1,coverage:policy,
                            positions:path,audit:log,reveal:slot);
                        if (end!=NoMarker.Length || log.Rows.Count!=path.Length)
                            throw new InvalidDataException("Incomplete blind trial");
                        int t=0;
                        while (t<end && path[2*t]!=c.Token[t] && path[2*t+1]!=c.Token[t]) t++;
                        if (TimedSearch(c,clock,true,null,1,coverage:policy,reveal:slot)!=t)
                            throw new InvalidDataException("Marker altered pre-discovery choices");
                        return new(path,judge.Score(path,2),t);
                    }
                    var initial=new ChoiceLog();
                    var before=Run(initial);
                    int[] first=[-1,-1,-1,-1];
                    for (int j=2;j<initial.Rows.Count-2;j++)
                    {
                        int[] prev=initial.Rows[j-2], now=initial.Rows[j];
                        if (prev[4]!=1 || now[4]!=1) continue;
                        if (prev[0]+120!=now[0] || prev[1]!=now[1] || now[1]!=j%2)
                            throw new InvalidDataException("Non-consecutive report");
                        int key=(1-now[1])*2+(prev[2]==now[2] ? 0 : 1);
                        if (first[key]<0) first[key]=j;
                    }
                    for (int k=0;k<first.Length;k++)
                    {
                        int j=first[k];
                        var revised=new ChoiceLog();
                        var after=j<0 ? before : Run(revised,j);
                        cells[k].Record(before,after,initial,revised,j);
                    }
                }
                for (int k=0;k<cells.Length;k++)
                {
                    var cell=cells[k];
                    rows.Add(JsonSerializer.Serialize(new {split,name,profile,receiver=k/2,moved=k%2==1,
                        n=cases.Length,cell.Heard,cell.Choices,cell.Plans,cell.Exits,cell.Paths,
                        cell.Joint,cell.Positive,cell.Negative}));
                }
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
