using System.Text.Json;
using DDA.EnemyAI;

internal static partial class RouteTraining
{
    private sealed record ReportTimes(double[][] Fresh, double[][] Repeat);
    private sealed record OpeningSchedule(OrderWeights Weights, int[][] Pairs, double[][]? Fulfilled = null,
                                          bool Conflict = false, bool Differences = false, string? Choice = null,
                                          ReportTimes? Delivery = null, double ContactCredit = 0,
                                          int? Variant = null, Dictionary<int,double[]>? Curves = null,
                                          WaypointData? Waypoints = null, ShadowInput[]? Observations = null,
                                          int[][]? SignalCases = null, NativePanel[]? Native = null);

    private static void CheckSchedule()
    {
        var instant = new ArrivalForecast([(1,true)]);
        double[][] sample = [[.25,.5,.75],[.125,.25,.375]];
        var both = new ArrivalOrder(new(1,.5,0),[instant],sample);
        var first = new ArrivalOrder(new(1,.5,0),[instant],sample[..1]);
        if (both.Overlap(0,0,0,0)!=.25 || both.Overlap(0,0,0,1)!=.125 ||
            both.Overlap(0,0,3,1)!=.375 || first.Overlap(0,0,0,0)!=.25 ||
            first.Overlap(0,0,0,1)!=0 || first.Overlap(0,0,1,1)!=.5 ||
            both.Overlap(0,0,2,2)!=.25 || both.Overlap(1,1,0,1)!=.25/1.5)
            throw new InvalidDataException("Delivery timing or continuation applied incorrectly");
        int[][] line = [[1],[0,2],[1]];
        WaypointOrder.Check(line);
        foreach (var rule in Enum.GetValues<ReportVisit>())
        {
            var receiver = new CoveragePatrol(line,new(line),PatrolRoute.Distances(line),0,1,
                new(new(.45,.3,.1,.6,0),instant,KeepUnvisited:true,VisitRule:rule));
            var normal = (true,.05);
            if (receiver.VisitCredit(1,0)!=normal) throw new InvalidDataException("Missing first report");
            receiver.Receive(1,[0,2],1,0);
            var change = rule switch
            {
                ReportVisit.AsReported => normal,
                ReportVisit.DeferMark => (false,.05),
                ReportVisit.HalfCredit => (false,.525),
                _ => (false,1.0)
            };
            if (receiver.VisitCredit(1,1)!=normal || receiver.VisitCredit(2,2)!=normal ||
                receiver.VisitCredit(2,1)!=change ||
                receiver.VisitCredit(0,1)!=(rule==ReportVisit.Unexpected ? normal : change))
                throw new InvalidDataException("Incorrect credit for reported position");
        }
        foreach (var rule in Enum.GetValues<ReplanWindow>())
        {
            var observer = new CoveragePatrol(line,new(line),PatrolRoute.Distances(line),0,1,
                new(new(.45,.3,.1,.6,0),instant,WindowRule:rule));
            observer.Visit(0,0);
            observer.Plan(0,0);
            if (observer.LimitWindow(0,1)) throw new InvalidDataException("Unreported change");
            observer.Receive(2,[1,0],1,1);
            bool own = rule is ReplanWindow.Missed or ReplanWindow.Either or ReplanWindow.AfterReport;
            bool repeated = rule is ReplanWindow.Repeated or ReplanWindow.Either or ReplanWindow.AfterReport;
            if (observer.LimitWindow(0,1)!=own || observer.LimitWindow(1,1)!=(rule==ReplanWindow.AfterReport))
                throw new InvalidDataException("Personal arrival classified incorrectly");
            observer.Receive(2,[1,2],1,2);
            if (observer.LimitWindow(1,2)!=repeated || observer.LimitWindow(1,5)!=(rule==ReplanWindow.AfterReport))
                throw new InvalidDataException("Repeated or expired plan classified incorrectly");
            observer.Receive(2,[1,2],1,4);
            if (observer.LimitWindow(1,4)!=(rule==ReplanWindow.AfterReport))
                throw new InvalidDataException("Missing message filled in");
        }
        var trial = new Case(new(line,PatrolRoute.Distances(line)),0,NoMarker,true,false,1,false,1,2,30,135);
        int[] trace = new int[NoMarker.Length*2];
        TimedSearch(trial,Instant,true,null,positions:trace);
        if (!trace.Take(8).SequenceEqual(new[] {0,2,0,2,1,2,2,1}))
            throw new InvalidDataException("Early move before the personal clock");
        var stalled = trial with { FirstTick=120, PartnerTick=120 };
        TimedSearch(stalled,Instant,true,null,positions:trace);
        if (!trace.Take(6).SequenceEqual(new[] {0,2,0,2,1,1}))
            throw new InvalidDataException("Arrival missing at a shared sample boundary");
    }

    private static int[] PairDraw()
    {
        int[] draw=Enumerable.Range(0,1024).Select(i=>i%16).ToArray();
        new Random(2200501).Shuffle(draw);
        return draw;
    }

    private static void CompareSchedules(Dictionary<string,Dictionary<string,int[][]>> maps,
                                         Dictionary<string,Move[]> profiles, CoverageSetup setup,
                                         float[] shipped, OpeningSchedule schedule, ArrivalForecast[] timing)
    {
        CheckSchedule();
        if (schedule.Pairs.Length!=16 || schedule.Pairs.Any(p=>p.Length!=2 ||
            p.Any(t=>t<=30 || t%30!=0 || t>1080)))
            throw new InvalidDataException("Invalid station start pair");
        if (schedule.Fulfilled is { Length: not 2 } ||
            new[] {schedule.Fulfilled!=null,schedule.Conflict,schedule.Differences,schedule.Choice!=null}.Count(b=>b)>1)
            throw new InvalidDataException("Expected a single schedule experiment.");
        var both = schedule.Fulfilled == null ? null : new ArrivalOrder(schedule.Weights,timing,schedule.Fulfilled);
        var first = schedule.Fulfilled == null ? null : new ArrivalOrder(schedule.Weights,timing,schedule.Fulfilled[..1]);
        if (schedule.Choice is "renewal-train" or "renewal-validation")
        {
            string split = schedule.Choice=="renewal-train" ? "train" : "validation";
            Renewal(maps[split],profiles,setup,schedule,split=="train" ? 0 : 4,timing);
            return;
        }
        if (schedule.Choice is "continue-train" or "continue-validation" or "keep-train" or "keep-validation"
            or "tail-train" or "tail-validation")
        {
            CompareContinuation(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="single-receipt")
        {
            CheckSingleReceipt(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="native-forecast")
        {
            ReplayForecast(profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="native-replay")
        {
            ReplayNative(profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="peer-signal")
        {
            CompareSignals(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice is "peer-window-train" or "peer-window-validation" or
            "peer-response-train" or "peer-response-validation")
        {
            ComparePeerWindows(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="peer-deadline")
        {
            ComparePeerDeadlines(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="peer-inference")
        {
            CompareInferences(ForkMaps(maps),profiles,setup,shipped,schedule,timing);
            return;
        }
        if (schedule.Choice=="opportunities")
        {
            RecordOpportunities(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="shared-value")
        {
            ExplainDeparture(maps["replication"],profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice is "later-train" or "later-validation" or "opening-train" or "opening-validation" or
            "options-train" or "options-validation" or "joint-train" or "joint-validation" or
            "passage-train" or "passage-validation" or
            "moving-train" or "moving-validation" or "meeting-train" or "meeting-validation" or
            "waypoint-train" or "waypoint-validation" or
            "visit-train" or "visit-validation" or "window-train" or "window-validation" or
            "shared-train" or "shared-validation" or "space-train" or "space-validation"
            or "receipt-train" or "receipt-validation" or "lag-train" or "lag-validation")
        {
            CompareReplies(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="receipt-fit")
        {
            ObserveReceipts(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="keep-difference")
        {
            PrefixDifference(maps["replication"],profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="keep-length")
        {
            CheckPrefix(maps["replication"],profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Choice=="ready")
        {
            CheckReadiness(maps,profiles,setup,schedule,timing);
            return;
        }
        if (schedule.Delivery!=null) throw new InvalidDataException("Unexpected report times");
        if (schedule.Choice=="perimeter")
        {
            CheckPerimeter(maps,profiles,setup,schedule.ContactCredit);
            return;
        }
        if (schedule.Choice=="contact")
        {
            CheckContact(maps,profiles,schedule.ContactCredit);
            return;
        }
        if (schedule.ContactCredit!=0) throw new InvalidDataException("Unexpected contact credit");
        if (schedule.Choice=="adjacent")
        {
            CheckAdjacent(maps,profiles);
            return;
        }
        var checks = ForkMaps(maps);
        var output = new List<string>[checks.Length];
        // Identical pair allocation across layouts and speed conditions.
        int[] draw = PairDraw();
        if (schedule.Choice=="allocation")
        {
            Allocations(checks,profiles,setup,schedule,draw);
            return;
        }
        if (schedule.Differences)
        {
            Differences(checks,profiles,setup,schedule,draw);
            return;
        }
        Parallel.For(0,checks.Length,new ParallelOptions { MaxDegreeOfParallelism=4 },i =>
        {
            var (name,graph) = checks[i];
            var policy = setup with { History=CompilePlan(graph,profiles) };
            var variant = schedule.Choice switch
            {
                "fresh" => policy with { Mode=CoverageMode.Fresh },
                "personal" => policy with { Mode=CoverageMode.PersonalFresh },
                "unvisited" => policy with { Mode=CoverageMode.Unvisited },
                "deadline" => policy with { Mode=CoverageMode.Unvisited, Deadline=true },
                "aligned" => policy with { Mode=CoverageMode.Unvisited, Deadline=true, WaitHistory=true },
                null when schedule.Conflict => policy with { Mode=CoverageMode.Conflict },
                null when both != null => policy with { Order=both },
                null => policy with { WaitHistory=true },
                _ => throw new InvalidDataException("Unknown opening policy")
            };
            var firstOnly = policy with { Order=first };
            var aligned = policy with { WaitHistory=true };
            var starts = SplitPairs(name,graph).Select((p,j)=>(c:p.split,index:draw[j])).ToArray();
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            foreach (var group in starts.GroupBy(x=>x.c.Radio))
            {
                string[] modes = ["immediate","mean","paired","swapped"];
                const int arms = 8;
                var joint = modes.Select(_=>new int[1<<arms]).ToArray();
                var expected = modes.Select(_=>new double[arms]).ToArray();
                // Per-policy 4-bit mask for paired comparisons across start clocks.
                var across = Enumerable.Range(0,arms).Select(_=>new int[16]).ToArray();
                int[] frequencies = new int[16];
                foreach (var (trial,index) in group)
                {
                    frequencies[index]++;
                    var times = schedule.Pairs[index];
                    int a = times[0], b = times[1], mid = (a+b)/2;
                    (int left,int right)[] clocks = [(0,0),(mid,mid),(a,b),(b,a)];
                    var judge = new MarkerReferee(trial.Map,trial.Start);
                    int[] changed = new int[arms];
                    for (int n=0; n<clocks.Length; n++)
                    {
                        var (left,right) = clocks[n];
                        var c = trial with { FirstTick=left, PartnerTick=right };
                        Observation Run(CoverageSetup? plan,int length=4,float[]? weights=null)
                            => Measure(c,judge,profiles[profile],true,plan,length,weights);
                        Observation[] scores = [Run(null), Run(null,weights:shipped), Run(policy),
                                                 Run(policy,1), Run(policy,0), Run(variant),
                                                 Run(variant,1), schedule.Conflict ? Run(variant,2) :
                                                 both == null ? Run(variant,0) : Run(firstOnly)];
                        if ((schedule.Choice!=null && scores[7] != (variant.WaitHistory ? Run(aligned,0) : scores[4])) ||
                            (schedule.Conflict && scores[4]!=Run(variant,0)))
                            throw new InvalidDataException("Private choices changed without deliveries");
                        if (both != null && scores[6] != Run(firstOnly,1))
                            throw new InvalidDataException("A hidden second stop changed a first-only message");
                        if (variant.WaitHistory && !variant.Deadline && n == 0 && !scores.Skip(2).Take(3).SequenceEqual(scores.Skip(5)))
                            throw new InvalidDataException("An immediate departure acquired a waiting history");
                        int mask = 0;
                        for (int k=0; k<scores.Length; k++)
                        {
                            if (scores[k].When<c.Token.Length)
                            {
                                mask |= 1<<k;
                                changed[k] |= 1<<n;
                            }
                            expected[n][k] += scores[k].Probability;
                        }
                        joint[n][mask]++;
                    }
                    for (int k=0; k<changed.Length; k++) across[k][changed[k]]++;
                }
                rows.Add(JsonSerializer.Serialize(new {name, profile, radio=group.Key, modes,
                                                       frequencies, joint, expected, across}));
            }
        });
        foreach (var row in output.SelectMany(r=>r)) Console.WriteLine(row);
    }
}
