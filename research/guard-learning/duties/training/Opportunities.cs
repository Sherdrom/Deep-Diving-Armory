using System.Text.Json;

internal static partial class RouteTraining
{
    // Reuse the original clocks and common draws. Record only the decisions
    // actually taken, including the last decision without a later observation.
    private static void RecordOpportunities(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        var jobs=maps["train"].Concat(maps["validation"]).ToArray();
        var output=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph)=jobs[i];
            var prior=ContinuePolicy(setup with { History=CompilePlan(graph,profiles,
                contactCredit:.1*schedule.ContactCredit) },schedule,timing,12);
            var lines=output[i]=new();
            foreach (int seed in new[] {2590101,2600101})
            {
                var cases=Cases(new() { [name]=graph },seed+1000*i,4096,mixRanges:true)
                    .Where(c=>c.Duo && c.Radio).ToArray();
                foreach (string profile in Speeds)
                {
                    var records=new List<int[]>();
                    foreach (var c in cases)
                    {
                        var fields=new List<int>(90);
                        fields.AddRange(c.Token);
                        foreach (int length in new[] {4,1})
                        {
                            var log=new ChoiceLog();
                            var path=new int[20];
                            int end=TimedSearch(c with {Token=NoMarker},profiles[profile],true,null,length,
                                coverage:prior,positions:path,audit:log);
                            if (end!=10 || log.Rows.Count!=path.Length)
                                throw new InvalidDataException("Incomplete paired trace");
                            fields.AddRange(path);
                            for (int j=0;j<path.Length;j++)
                            {
                                var v=log.Rows[j];
                                if (v[0]!=120*(j/2) || v[1]!=j%2 || v[2]!=path[j] ||
                                    v[4]!=(j==0 ? 0 : 1) || v.Length!=5+ItineraryMap.Steps)
                                    throw new InvalidDataException("Wrong clock, message or position");
                                fields.Add(v[3]==0 ? -1 : v[5]);
                            }
                            int t=0;
                            while (t<10 && path[2*t]!=c.Token[t] && path[2*t+1]!=c.Token[t]) t++;
                            if (TimedSearch(c,profiles[profile],true,null,length,coverage:prior)!=t)
                                throw new InvalidDataException("Marker changed an observed path");
                        }
                        records.Add(fields.ToArray());
                    }
                    lines.Add(JsonSerializer.Serialize(new {name,seed,profile,graph,records}));
                }
            }
        });
        foreach (string line in output.SelectMany(x=>x)) Console.WriteLine(line);
    }
}
