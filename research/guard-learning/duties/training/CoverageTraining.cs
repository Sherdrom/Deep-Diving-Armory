using System.Text.Json;
using DDA.EnemyAI;

internal static partial class RouteTraining
{
    private static void CheckCoverage()
    {
        CheckMovement();
        var instant = new ArrivalForecast([(1,true)]);
        var stalled = new ArrivalForecast([(1,false)]);
        var retries = new ArrivalForecast([(1,true),(1,false)]);
        var mixed = new ArrivalForecast([(1,true)],[(2,true),(2,true)]);
        for (int k=0; k<ItineraryMap.Steps; k++)
            for (int t=0; t<=ArrivalForecast.Horizon; t++)
                if (instant.Arrive[k,t] != (t == k+1 ? 1 : 0) || instant.Dwell[k,t] != 0
                    || stalled.Arrive[k,t] != 0 || stalled.Dwell[k,t] != 0)
                    throw new InvalidDataException("Unexpected arrival forecast.");
        if (retries.Arrive[0,1] != .5 || retries.Arrive[0,2] != .25 || retries.Dwell[0,2] != .25 ||
            mixed.Arrive[0,1] != .5 || mixed.Arrive[0,2] != .5 || mixed.Arrive[1,3] != 0)
            throw new InvalidDataException("Attempt and profile probabilities were mixed.");
        int[][] links = [[1,2],[0],[0]];
        var map = new ItineraryMap(links);
        var setup = new CoverageSetup(new(.5,.3,.1,.9,0),instant);
        int Exit(int[] message, int count, CoverageMode mode)
        {
            var actor = new CoveragePatrol(links,map,PatrolRoute.Distances(links),0,42,setup with { Mode=mode });
            actor.Visit(0,0);
            actor.Receive(0,message,count,0);
            return actor.Plan(0,0)[0];
        }
        if (Exit([1,2],1,CoverageMode.Normal) != 2 || Exit([2,1],1,CoverageMode.Normal) != 1 ||
            Exit([1],1,CoverageMode.RoomOnly) != Exit([2],1,CoverageMode.RoomOnly) ||
            Exit([1],1,CoverageMode.FirstById) != 1)
            throw new InvalidDataException("Report truncation or first-exit intervention failed.");
    }

    private static void FitCoverage(Dictionary<string,Dictionary<string,int[][]>> maps, string path,
                                    ArrivalForecast forecast, Move[][] clocks)
    {
        if (File.Exists(path)) throw new IOException("Choose a fresh model path.");
        var grid = (from mobile in new[] { .45,.75,.95 }
                    from mobility in new[] { .3,.55 }
                    from reserve in new[] { .6,.95 }
                    from diversity in new[] { .07,.3,.7 }
                    select new CoverageWeights(mobile,mobility,.1,reserve,diversity)).ToArray();
        int[] Rank(string split, int seed, int n, int[] indices)
        {
            var cases = Cases(maps[split],seed,n,mixRanges:true);
            var scores = new int[grid.Length];
            var rows = new string[grid.Length];
            Parallel.ForEach(indices,new ParallelOptions { MaxDegreeOfParallelism=4 }, index =>
            {
                var setup = new CoverageSetup(grid[index],forecast);
                int[] hits = new int[4], early = new int[4];
                for (int p=0; p<2; p++)
                foreach (var c in cases)
                {
                    int t = TimedSearch(c,clocks[p],true,null,4,coverage:setup);
                    if (t == c.Token.Length) continue;
                    int group = 2*p + (c.Duo ? 1 : 0);
                    hits[group]++;
                    early[group] += c.Token.Length-1-t;
                }
                scores[index] = 900*hits.Sum()+early.Sum();
                rows[index] = JsonSerializer.Serialize(new {split,index,weights=grid[index],hits,early,score=scores[index]});
            });
            var ranked = indices.OrderByDescending(i => scores[i]).ThenBy(i => i).ToArray();
            foreach (int i in ranked) Console.WriteLine(rows[i]);
            return ranked;
        }
        var top = Rank("train",2140101,512,Enumerable.Range(0,grid.Length).ToArray())[..4];
        int winner = Rank("validation",2140201,2048,top)[0];
        using var file = new FileStream(path,FileMode.CreateNew);
        JsonSerializer.Serialize(file,grid[winner]);
    }

    private sealed record WindowModel(CoverageWeights Weights,int Window);

    private static void SelectWindow(Dictionary<string,Dictionary<string,int[][]>> maps,
                                      Dictionary<string,Move[]> profiles, CoverageSetup setup)
    {
        int[] Rank(string split, int seed, int n, int[] windows)
        {
            var cases = Cases(maps[split],seed,n,mixRanges:true).Where(c => c.Radio && c.Duo).ToArray();
            var plans = maps[split].Values.AsParallel().WithDegreeOfParallelism(4)
                .Select(g => (g,plan:CompilePlan(g,profiles))).ToDictionary(p => p.g,p => p.plan);
            var ranked = windows.Select(window =>
            {
                var hits = new[] { "regular","slow" }.Select(profile => cases.Count(c =>
                    TimedSearch(c,profiles[profile],true,null,4,coverage:setup with {
                        Window=window, History=plans[c.Map.Links] }) < c.Token.Length)).ToArray();
                return new {split,model=new WindowModel(setup.Weights,window),n=cases.Length,hits};
            }).OrderByDescending(r => r.hits.Sum()).ThenBy(r => r.model.Window).ToArray();
            foreach (var row in ranked) Console.WriteLine(JsonSerializer.Serialize(row));
            return ranked.Select(r => r.model.Window).ToArray();
        }
        var top = Rank("train",2141101,512,[3,5,7,9])[..2];
        Rank("validation",2141201,2048,top);
    }

    private static void Openings(int[][] graph, Dictionary<string,Move[]> profiles, CoverageSetup setup)
    {
        var plans = CompilePlan(graph,profiles);
        var distance = PatrolRoute.Distances(graph);
        var walks = new ItineraryMap(graph);
        for (int start=0; start<graph.Length; start++)
        {
            if (graph[start].Length<2) continue;
            int[] counts = new int[graph.Length];
            for (int salt=0; salt<128; salt++)
            {
                var actor = new CoveragePatrol(graph,walks,distance,start,salt,setup);
                actor.Visit(start,0);
                counts[actor.Plan(start,0)[0]]++;
            }
            var revised = new CoveragePatrol(graph,walks,distance,start,0,setup with { History=plans });
            revised.Visit(start,0);
            Console.WriteLine(JsonSerializer.Serialize(new {start,counts,revised=revised.Plan(start,0)[0]}));
        }
    }

    internal static void CoverageExperiment(string command, Dictionary<string,Dictionary<string,int[][]>> maps,
                                             string path, string samples)
    {
        CheckCoverage();
        var profiles = JsonSerializer.Deserialize<Dictionary<string,Move[]>>(File.ReadAllText(samples))!;
        Move[][] clocks = [profiles["regular"],profiles["slow"]];
        if (clocks.Any(p => p is not { Length: > 0 } ||
            p.Any(m => m.steps is < 1 or > 12 || m.outcome is not ("arrive" or "stay" or "divert"))))
            throw new InvalidDataException("Invalid move histories.");
        if (command == "coverage-fork") { FirstFork(maps, profiles, path); return; }
        var forecast = new ArrivalForecast(clocks.Select(p => p.Select(m => (m.steps,m.outcome != "stay")).ToArray()).ToArray());
        if (command is "coverage-order-fit" or "coverage-order-test" or "coverage-departure" or "coverage-retry" or "coverage-origin" or "coverage-onset")
        {
            ArrivalExperiment(command,maps,path,profiles,forecast);
            return;
        }
        if (command == "coverage-train") { FitCoverage(maps,path,forecast,clocks); return; }
        var json = File.ReadAllText(path);
        bool revised = command is "coverage-confirm" or "coverage-delivery";
        var model = revised ? JsonSerializer.Deserialize<WindowModel>(json)
            : new WindowModel(JsonSerializer.Deserialize<CoverageWeights>(json)!,0);
        if (model?.Weights == null || revised && model.Window is not (3 or 5 or 7 or 9))
            throw new InvalidDataException("Invalid coverage model.");
        var w = model.Weights;
        if (w.Mobile is < 0 or > 1 || w.Mobility is < 0 or > 1 || w.Distant is < 0 or > 1 ||
            w.Diversity is < 0 or > 1 || w.Reserve is < 0 or > 1) throw new InvalidDataException("Bad weights");
        var setup = new CoverageSetup(w,forecast,Window:model.Window);
        if (command == "coverage-window") { SelectWindow(maps,profiles,setup); return; }
        if (command == "coverage-openings")
        {
            Openings(maps["confirmation"]["deep_meet_on_the_battleground"],profiles,setup);
            return;
        }
        if (command == "coverage-bound") { CoverageBound(maps["replication"],profiles); return; }
        if (command == "coverage-delivery") { Delivery(maps["replication"],profiles,setup); return; }
        TestCoverage(maps,profiles,setup);
    }

    // Evaluate after the run. This trace is never visible to either planner.
    private static void Delivery(Dictionary<string,int[][]> maps, Dictionary<string,Move[]> profiles,
                                 CoverageSetup setup)
    {
        foreach (var (name,graph) in maps)
        {
            var candidate = setup with { History=CompilePlan(graph,profiles) };
            var cases = Cases(new() { [name]=graph },2141301,2048,mixRanges:true)
                .Where(c => c.Duo && c.Radio).ToArray();
            foreach (string profile in new[] { "regular","slow" })
            {
                int[] early = new int[6], late = new int[6];
                int[] forecast = new int[2], confirmed = new int[2], paired = new int[8];
                var progress = candidate with { Mode=CoverageMode.Confirmed };
                foreach (var c in cases)
                {
                    var trace = new (int room,int[]? plan,int preview)[20];
                    var empty = c with { Token=Enumerable.Repeat(-1,10).ToArray() };
                    int Follow(CoverageSetup arm, int[] tally)
                    {
                        TimedSearch(empty,profiles[profile],true,null,4,coverage:arm,trace:trace);
                        int found = 10;
                        for (int i=0; i<20; i++)
                        {
                            if (trace[i].room == c.Token[i/2]) found = Math.Min(found,i/2);
                            if (i>=18 || trace[i].plan==null || trace[i].preview==trace[i].plan![0]) continue;
                            bool covered = false;
                            for (int j=(i/2+1)*2; j<20; j++)
                                if (trace[j].room==trace[i].preview) covered = true;
                            tally[covered ? 1 : 0]++;
                        }
                        if (found != TimedSearch(c,profiles[profile],true,null,4,coverage:arm))
                            throw new InvalidDataException("Trace changed a scored decision.");
                        return found;
                    }
                    int one = TimedSearch(c,profiles[profile],true,null,1,coverage:candidate);
                    int newTime = Follow(progress,confirmed);
                    int full = Follow(candidate,forecast); // Retain the original plan trace for the bins below.
                    paired[(full<10 ? 1:0) | (one<10 ? 2:0) | (newTime<10 ? 4:0)]++;
                    int NextChoice(int at)
                    {
                        int j=at+2;
                        while (j<trace.Length && trace[j].plan==null) j+=2;
                        return j;
                    }
                    // Actor zero reports first, except for the dropped first message.
                    // On each subsequently issued decision the other actor has already
                    // sent the plan from its latest turn, possibly still en route.
                    int[] last = [0,1];
                    for (int i=2; i<18; i++)
                    {
                        if (trace[i].plan == null) continue;
                        last[i%2] = i;
                        int peer = last[1-i%2];
                        var announced = trace[peer].plan!;
                        int first = NextChoice(peer);
                        var bucket = i<10 ? early : late;
                        if (first>=20) { bucket[0]++; continue; }
                        if (trace[first].room != announced[0]) { bucket[1]++; continue; }
                        if (first>=18) { bucket[2]++; continue; }
                        if (trace[first].plan![0] != announced[1]) { bucket[3]++; continue; }
                        int second = NextChoice(first);
                        bucket[second<20 && trace[second].room == announced[1] ? 5 : 4]++;
                    }
                }
                Console.WriteLine(JsonSerializer.Serialize(new {profile,name,n=cases.Length,early,late,forecast,confirmed,paired}));
            }
        }
    }

    private static void TestCoverage(Dictionary<string,Dictionary<string,int[][]>> maps,
                                     Dictionary<string,Move[]> profiles, CoverageSetup setup)
    {
        using var res = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
        var shipped = JsonSerializer.Deserialize<float[]>(res)!;
        var checks = maps["replication"].Concat(maps["audit"].Where(p => p.Key is "Dugong" or "deep_contract_room"));
        var plans = setup.Window == 0 ? null : checks.AsParallel().WithDegreeOfParallelism(4)
            .Select(p => (p.Key,plan:CompilePlan(p.Value,profiles))).ToDictionary(p => p.Key,p => p.plan);
        var jobs = (from profile in new[] { "regular","slow" } from item in checks select (profile,item)).ToArray();
        var output = new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},j =>
        {
            var (profile,(name,graph)) = jobs[j];
            var clock = profiles[profile];
            var candidate = setup with { History=plans?[name] };
            var first = candidate with { Mode=CoverageMode.FirstById };
            var current = candidate with { Mode=CoverageMode.RoomOnly };
            var frozen = candidate with { Mode=CoverageMode.Static };
            var instant = candidate with { Mode=CoverageMode.EqualTime, Forecast=new ArrivalForecast([(1,true)]) };
            var cases = Cases(new() { [name] = graph },plans==null ? 2140301 : 2141301,2048,mixRanges:true);
            var rows = output[j] = new();
            var indexed = cases.Select((c,i) => (c,i));
            foreach (var group in indexed.GroupBy(pair => (pair.c.Duo,pair.c.Radio)))
            foreach (bool local in new[] {true,false})
            {
                if (!local && (!group.Key.Duo || group.Key.Radio)) continue;
                int[] counts = new int[32];
                var detail = new SortedDictionary<int,int>();
                foreach (var (c,i) in group)
                {
                    int Run(CoverageSetup arm,int length=4) => TimedSearch(c,clock,local,null,length,coverage:arm);
                    int full = Run(candidate), one = Run(candidate,1), mute = Run(candidate,0), room = Run(current);
                    if ((!c.Duo || (!c.Radio && !local)) && (full != one || full != mute || full != room))
                        throw new InvalidDataException("An unsent report affected a patrol.");
                    int[] times = [TimedSearch(c,clock,local,null), TimedSearch(c,clock,local,shipped),
                                   full, one, mute, Run(first), room, Run(frozen), Run(instant)];
                    int mask = 0;
                    for (int bit=0; bit<times.Length; bit++) if (times[bit]<c.Token.Length) mask |= 1<<bit;
                    counts[mask & 31]++;
                    // Evaluation labels only. Cases alternates between mobile and stationary markers.
                    if (i%2 == 0) mask |= 512;
                    detail[mask] = detail.GetValueOrDefault(mask)+1;
                }
                rows.Add(JsonSerializer.Serialize(new {profile,name,duo=group.Key.Duo,radio=group.Key.Radio,local,counts,detail}));
            }
        });
        foreach (var row in output.SelectMany(x => x)) Console.WriteLine(row);
    }
}
