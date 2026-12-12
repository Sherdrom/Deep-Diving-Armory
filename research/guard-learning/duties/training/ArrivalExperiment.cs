using System.Text.Json;
using DDA.EnemyAI;

internal static partial class RouteTraining
{
    private static readonly int[] NoMarker = Enumerable.Repeat(-1,10).ToArray();
    private static readonly string[] Speeds = ["regular","slow"];
    private static readonly OrderWeights[] Parameters =
        (from strength in new[] { .6, 1, 1.6 }
         from continuation in new[] { .4, .75, 1 }
         from grace in new[] { 0, 2 }
         select new OrderWeights(strength,continuation,grace)).ToArray();

    // Referee only. Propagate all surviving markers along one fixed patrol trace.
    // The source distribution is the original 3:1 local/reachable mixture.
    private sealed class MarkerReferee(Layout map, int start)
    {
        private readonly int[] pool = Reachable(map.Links,start);
        private readonly int[] near = Enumerable.Range(0,map.Links.Length)
            .Where(i => map.Distance[start,i] is >= 1 and <= 4).ToArray();

        internal double Score(int[] trace, int actors, bool? broad=null, bool moving=false, bool wide=false,
                              double[][]? encounters=null)
        {
            if (encounters!=null && (actors!=2 || broad.HasValue || wide || trace.Length!=2*encounters.Length))
                throw new InvalidDataException("Expected the original blind pair and mixture");
            int n = map.Links.Length;
            Span<double> mobile = stackalloc double[n], stationary = stackalloc double[n], next = stackalloc double[n];
            mobile.Clear();
            if (broad.HasValue)
            {
                stationary.Clear();
                int[] source = broad.Value ? pool : near;
                var mass = moving ? mobile : stationary;
                foreach (int k in source) mass[k] = 1.0/source.Length;
            }
            else
            {
                foreach (int k in pool) mobile[k] = .125/pool.Length;
                foreach (int k in near) mobile[k] += .375/near.Length;
                mobile.CopyTo(stationary);
            }
            double hits = 0;
            for (int t=0; t<trace.Length; t+=actors)
            {
                for (int k=0; k<actors; k++)
                {
                    int at = trace[t+k];
                    if (encounters!=null && mobile[at]>0)
                    {
                        // This movement mass is zeroed below, even if both actors
                        // share the room. Earlier meetings are already removed.
                        int kind = trace[t]==trace[t+1] ? 0 :
                            t>=2 && trace[t-2+k]==at ? 1 :
                            t>=2 && trace[t-1-k]==at ? 2 :
                            Array.IndexOf(trace,at,0,t)>=0 ? 3 : 4;
                        encounters[t/2][kind]+=mobile[at];
                    }
                    hits += mobile[at]+stationary[at];
                    mobile[at] = stationary[at] = 0;
                    if (wide) foreach (int neighbor in map.Links[at])
                    {
                        hits += mobile[neighbor]+stationary[neighbor];
                        mobile[neighbor] = stationary[neighbor] = 0;
                    }
                }
                if (t+actors==trace.Length) break;
                next.Clear();
                for (int i=0; i<n; i++)
                {
                    if (mobile[i]==0) continue;
                    next[i] += .7*mobile[i];
                    double flow = .3*mobile[i]/map.Links[i].Length;
                    foreach (int exit in map.Links[i]) next[exit] += flow;
                }
                next.CopyTo(mobile);
            }
            return hits;
        }
    }

    private sealed class Departure
    {
        internal int Received, Changed, Identical;
        internal int Original, Exit, Arrivals, Retries;
    }

    // Outcome attribution only. The planner receives none of this information.
    private sealed class Difference
    {
        public int N { get; private set; }
        public int Gain { get; private set; }
        public int Loss { get; private set; }
        public double Expected { get; private set; }

        internal void Add(Observation full, Observation control)
        {
            N++;
            if (full.When<NoMarker.Length && control.When==NoMarker.Length) Gain++;
            if (full.When==NoMarker.Length && control.When<NoMarker.Length) Loss++;
            Expected += full.Probability-control.Probability;
        }
    }

    private sealed record Observation(int When, double Probability);

    private static Observation Measure(Case c, MarkerReferee judge, Move[] clock, bool local, CoverageSetup? policy,
                                       int length=4, float[]? released=null, Departure? departure=null,
                                       List<int[]>? blind=null, ChoiceLog? audit=null,
                                       (int tick,int receiver)? showAt=null, (int tick,int speaker)? holdExit=null)
    {
        int actors = c.Duo ? 2 : 1;
        var trace = new int[actors*NoMarker.Length];
        int? report = policy == null ? null : length;
        int finish = TimedSearch(c with {Token=NoMarker},clock,local,released,report,coverage:policy,
                                 positions:trace,departure:departure,audit:audit,showAt:showAt,holdExit:holdExit);
        if (finish!=c.Token.Length) throw new InvalidDataException("Incomplete patrol trace.");
        int when = finish;
        for (int t=0; t<finish; t++)
            if (trace[t*actors]==c.Token[t] || actors==2 && trace[t*actors+1]==c.Token[t])
            {
                when = t;
                break;
            }
        if (when!=TimedSearch(c,clock,local,released,report,coverage:policy,showAt:showAt,holdExit:holdExit))
            throw new InvalidDataException("Marker visibility changed the pre-discovery path.");
        blind?.Add(trace);
        return new(when,judge.Score(trace,actors));
    }

    private static void CheckOrder()
    {
        var instant = new ArrivalForecast([(1,true)]);
        var strict = new ArrivalOrder(new(1,1,0),[instant]);
        var slack = new ArrivalOrder(new(1,.5,1),[instant]);
        var split = new ArrivalOrder(new(1,1,0),[instant,new ArrivalForecast([(2,true)])]);
        if (strict.Overlap(0,0,0,1)!=0 || strict.Overlap(0,0,1,0)!=1 ||
            strict.Overlap(1,1,0,1)!=1/1.5 || slack.Overlap(0,0,0,1)!=.5 ||
            slack.Overlap(8,0,0,1)!=0 || split.Overlap(8,0,0,0)!=1 || split.Overlap(9,0,0,0)!=0)
            throw new InvalidDataException("Temporal overlap test failed.");
        int[][] fork = [[1,2],[0],[0]];
        var judge = new MarkerReferee(new(fork,PatrolRoute.Distances(fork)),0);
        if (judge.Score([0,0,0,0],2,false,false)!=0 ||
            Math.Abs(judge.Score([0,0,0,0],2,true,true)-.3)>1e-12 ||
            judge.Score([1,1,2,2],4,true,false)!=1 || judge.Score([1,1,1,1],4,false,true)!=.5)
            throw new InvalidDataException("Wrong conditional marker distribution.");
        // The marker starts at either leaf. Visiting the root catches only movers.
        // Duplicate observers do not count twice. Two leaves miss only the root.
        if (Math.Abs(judge.Score([0,0,0,0],2)-.15)>1e-12 ||
            Math.Abs(judge.Score([0,0,1,2],2)-.85)>1e-12 ||
            Math.Abs(judge.Score([0,1,1],1)-(.425+.15*.15))>1e-12 ||
            Math.Abs(judge.Score([0,0,0],1)-(.15+.105))>1e-12)
            throw new InvalidDataException("Conditional discovery calculation failed.");
    }

    private static void ArrivalExperiment(string command, Dictionary<string,Dictionary<string,int[][]>> maps,
        string path, Dictionary<string,Move[]> profiles, ArrivalForecast forecast)
    {
        CheckOrder();
        var timing = Speeds.Select(p => new ArrivalForecast(profiles[p]
            .Select(m => (m.steps,m.outcome!="stay")).ToArray())).ToArray();
        var original = new CoverageSetup(new(.45,.3,.1,.6,.3),forecast,Window:3);
        var cores = new ParallelOptions { MaxDegreeOfParallelism=4 };
        int[] Rank(string split, int seed, int n, int[] indices)
        {
            var data = Cases(maps[split],seed,n,mixRanges:true).Where(c => c.Duo && c.Radio)
                .Select(c => (c,judge:new MarkerReferee(c.Map,c.Start))).ToArray();
            var plans = maps[split].Values.AsParallel().WithDegreeOfParallelism(4)
                .Select(g => (g,plan:CompilePlan(g,profiles))).ToDictionary(p=>p.g,p=>p.plan);
            var rows = new string[Parameters.Length];
            var score = new double[Parameters.Length];
            Parallel.ForEach(indices,cores,index =>
            {
                var weights = Parameters[index];
                var candidate = original with { Order=new ArrivalOrder(weights,timing) };
                var rates = Speeds.Select(p => data.Average(pair =>
                {
                    var (c,judge) = pair;
                    var policy = candidate with {History=plans[c.Map.Links]};
                    return Measure(c,judge,profiles[p],true,policy).Probability;
                })).ToArray();
                score[index] = rates.Average();
                rows[index] = JsonSerializer.Serialize(new {split,index,weights,n=data.Length,rates});
            });
            var ranked = indices.OrderByDescending(i=>score[i]).ThenBy(i=>i).ToArray();
            foreach (int i in ranked) Console.WriteLine(rows[i]);
            return ranked;
        }
        if (command=="coverage-order-fit")
        {
            if (File.Exists(path)) throw new IOException("Choose a new model path.");
            var top = Rank("train",2170101,512,Enumerable.Range(0,Parameters.Length).ToArray())[..4];
            int winner = Rank("validation",2170201,2048,top)[0];
            using var file = new FileStream(path,FileMode.CreateNew);
            JsonSerializer.Serialize(file,Parameters[winner]);
            return;
        }

        var settings = File.ReadAllBytes(path);
        var schedule = command == "coverage-onset"
            ? JsonSerializer.Deserialize<OpeningSchedule>(settings) ?? throw new InvalidDataException("Missing schedule")
            : null;
        var selected = schedule?.Weights ?? JsonSerializer.Deserialize<OrderWeights>(settings);
        if (selected == null || !Parameters.Contains(selected)) throw new InvalidDataException("Unknown order model.");
        bool retry = command=="coverage-retry";
        bool recheck = retry || command=="coverage-departure";
        var order = new ArrivalOrder(selected,timing);
        using var res = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
        var shipped = JsonSerializer.Deserialize<float[]>(res)!;
        double contactCredit = 0;
        bool repeat=schedule?.Choice=="options-repeat";
        bool opening=schedule?.Choice is "opening-test" or "opening-repeat" or "opening-fresh";
        if (opening || schedule?.Choice is "contact-test" or "keep-test" or "shared-test" or "options-test" or "options-repeat")
        {
            contactCredit = schedule!.Choice=="contact-test" ? schedule.ContactCredit : .1*schedule.ContactCredit;
            if (!(contactCredit>0 && contactCredit<=1)) throw new InvalidDataException("Invalid credit.");
        }
        else if (schedule != null)
        {
            CompareSchedules(maps, profiles, original with { Order=order }, shipped, schedule, timing);
            return;
        }
        if (command == "coverage-origin")
        {
            CompareOrigins(maps, profiles, original with { Order=order }, shipped);
            return;
        }
        var checks = maps["replication"].Concat(maps["audit"].Where(p => p.Key is "Dugong" or "deep_contract_room")).ToArray();
        var margins=opening ? Speeds.ToDictionary(p=>p,p=>maps["replication"].Select(_=>new OpeningMargins()).ToArray()) : null;
        var output = new List<string>[checks.Length];
        Parallel.For(0,checks.Length,cores,i =>
        {
            var (name,graph) = checks[i];
            var prior = original with {History=CompilePlan(graph,profiles,contactCredit:contactCredit)};
            var originalOrder = prior with {Order=order};
            var departurePlan = originalOrder with {Recheck=true};
            var current = originalOrder with {Recheck=recheck,Retry=retry};
            if (schedule?.Choice is "keep-test" or "shared-test" or "options-test" or "options-repeat")
            {
                current=ContinuePolicy(originalOrder,schedule,timing,12);
                if (schedule.Choice=="shared-test")
                    current=Shared(current,schedule.Variant ?? throw new InvalidDataException("No selected reply"));
                if (schedule.Choice is "options-test" or "options-repeat")
                {
                    if (schedule.Variant!=2) throw new InvalidDataException("Expected frozen forecast 2.");
                    current=current with {Joint=new PairForecast(graph,current.Weights.Mobility,timing),JointRule=6};
                }
            }
            var control = repeat ? current with {ProjectHead=true} : retry ? departurePlan : recheck ? originalOrder : prior;
            if (opening)
            {
                if (schedule!.Variant!=3) throw new InvalidDataException("Expected selected opening 3.");
                var foundation=ContinuePolicy(originalOrder,schedule,timing,12);
                var model=new PairForecast(graph,foundation.Weights.Mobility,timing);
                current=OpeningPolicy(foundation,model,3);
                control=OpeningPolicy(foundation,model,0);
            }
            int seed=schedule?.Choice switch
            {
                "opening-repeat" or "options-repeat" => 2640101+1000*i,
                "opening-fresh" => 2660101+1000*i,
                _ => 2170301
            };
            var cases = Cases(new() { [name]=graph },seed,2048,mixRanges:true);
            var indices=opening ? cases.Select((c,k)=>(c,k)).ToDictionary(x=>x.c,x=>x.k) : null;
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            foreach (var group in cases.GroupBy(c=>(duo:c.Duo,radio:c.Radio)))
            foreach (bool local in new[] { true,false })
            {
                var (duo,radio) = group.Key;
                if (!local && (!duo || radio)) continue;
                int[] counts = new int[32], joint = new int[64];
                double[] expected = new double[6];
                var full = new Departure();
                var one = new Departure();
                int sameExit=0, sameTrace=0, sameResult=0;
                var guessed=opening && duo && (local || radio)
                    ? current with {Opening=current.Opening! with {UseOwnPlan=true}} : null;
                var legs = Enumerable.Range(0,5).Select(_ => new Difference()).ToArray();
                var exits = new[] {new Difference(),new Difference()};
                var audit=margins!=null && i<margins[profile].Length && (!duo || radio) ? margins[profile][i] : null;
                foreach (var c in group)
                {
                    List<int[]>? traces=audit==null && guessed==null ? null : new(7);
                    var judge = new MarkerReferee(c.Map,c.Start);
                    int previous = full.Changed;
                    full.Arrivals = one.Arrivals = 0;
                    Observation Run(CoverageSetup? policy,int length=4,float[]? baseline=null,Departure? check=null)
                        => Measure(c,judge,profiles[profile],local,policy,length,baseline,check,traces);
                    Observation[] trials = [Run(null),Run(null,baseline:shipped),Run(current,check:full),
                                            Run(current,1,check:one),Run(current,0),Run(control,repeat || opening ? 1 : 4)];
                    audit?.Add(judge,c,indices![c],traces!);
                    if (opening && full.Arrivals!=one.Arrivals)
                        throw new InvalidDataException("Different initial draw after an opening reply");
                    if (guessed!=null)
                    {
                        var own=new Departure();
                        Observation copy=Run(guessed,1,check:own);
                        if (own.Received!=1 || own.Arrivals!=full.Arrivals)
                            throw new InvalidDataException("Changed receipt or travel in own-plan comparison");
                        if (own.Exit==full.Exit) sameExit++;
                        if (traces![6].AsSpan().SequenceEqual(traces[2])) sameTrace++;
                        if (copy==trials[2]) sameResult++;
                    }
                    if ((!duo || !local && !radio) && trials.Skip(2).Distinct().Count()!=1)
                        throw new InvalidDataException("Decisions changed in the absence of communication.");
                    if (recheck && duo && (radio || local))
                    {
                        if (full.Arrivals!=one.Arrivals)
                            throw new InvalidDataException("First transit draws changed between paired trials.");
                        legs[full.Changed==previous ? 4 : full.Arrivals].Add(trials[2],trials[5]);
                        exits[full.Exit==one.Exit ? 0 : 1].Add(trials[2],trials[3]);
                    }
                    int mask = 0;
                    for (int j=0; j<trials.Length; j++)
                    {
                        if (trials[j].When < c.Token.Length) mask |= 1<<j;
                        expected[j] += trials[j].Probability;
                    }
                    counts[mask&31]++;
                    joint[mask]++;
                }
                if (opening)
                {
                    int delivered=duo && (radio || local) ? group.Count() : 0;
                    if (full.Received!=delivered || one.Received!=delivered || full.Identical!=one.Identical)
                        throw new InvalidDataException("Reconsidered an undelivered opening");
                    int[] replies=[delivered,full.Changed,one.Changed];
                    var ownPlan=new {identical=full.Identical,sameExit,sameTrace,sameResult};
                    rows.Add(JsonSerializer.Serialize(new {profile,name,duo,radio,local,counts,joint,expected,replies,ownPlan}));
                }
                else if (recheck)
                {
                    int delivered = duo && (radio || local) ? group.Count() : 0;
                    if (one.Received!=delivered || full.Received!=delivered)
                        throw new InvalidDataException("A lost or undelivered report affected departure.");
                    int[] departure = [delivered,full.Changed,one.Changed];
                    if (retry)
                    {
                        int[] retries = [full.Retries,one.Retries];
                        rows.Add(JsonSerializer.Serialize(new {profile,name,duo,radio,local,counts,joint,expected,departure,legs,exits,retries}));
                    }
                    else rows.Add(JsonSerializer.Serialize(new {profile,name,duo,radio,local,counts,joint,expected,departure,legs,exits}));
                }
                else rows.Add(JsonSerializer.Serialize(new {profile,name,duo,radio,local,counts,joint,expected}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
        if (margins!=null)
            foreach (string profile in Speeds) Console.WriteLine(OpeningMargins.Summary(profile,margins[profile]));
    }
}
