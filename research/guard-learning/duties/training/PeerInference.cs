using System.Text.Json;

// A receiver simulates a planner starting at the first reported room. It knows
// its own announcements but cannot observe whether its peer received them.
internal sealed class PeerReader(int[][] graph, ItineraryMap walks, int[,] distance,
    CoverageWeights weights, ArrivalForecast forecast, ArrivalOrder? order)
{
    private CoveragePatrol? peer;
    private int previous=-1, last=-100;
    internal int[]? Estimate { get; private set; }

    internal void Sent(int room,int exit,int step) => peer?.Receive(room,[exit],1,step);

    internal void Heard(int room,int? exit,int step)
    {
        // No private starting room, prior visits, personal salt or travel clock.
        peer ??= new(graph,walks,distance,room,0,new(weights,forecast,Order:order));
        peer.Visit(room,step);
        // A repeated announcement can be a leg still in progress. Keep its
        // original prediction while updating the visit history for later use.
        if (exit==null) Estimate=null;
        else if (last+1!=step || previous!=room || Estimate==null || Estimate[0]!=exit)
        {
            Estimate=peer.Plan(room,step,announcedExit:exit.Value);
            if (Estimate.Length!=ItineraryMap.Steps || Estimate[0]!=exit)
                throw new InvalidDataException("Estimate must respect the reported exit");
        }
        previous=room;
        last=step;
    }
}

internal static partial class RouteTraining
{
    // Referee only. Use decisions still reachable on the one-stop estimate
    // trajectory. Attribute an exit change only at the first fork in each pair.
    private sealed class InferenceAudit
    {
        public int Eligible, WrongSecond, WrongTail, Forks, Gains, Losses;
        public readonly int[] Followed=new int[7];
    }

    // Require four subsequent sender observations on the blind trajectory.
    // Repeated rooms are not entries. A different first exit breaks the prefix.
    private static int FollowedSecond(ChoiceLog log,int index,int estimate)
    {
        var report=log.Rows[index];
        if (report[0]+480>(NoMarker.Length-1)*120) return 0;
        int room=report[2], observations=0;
        for (int j=index+1;j<log.Rows.Count;j++)
        {
            int[] next=log.Rows[j];
            if (next[1]!=report[1]) continue;
            if (next[0]!=report[0]+120*++observations)
                throw new InvalidDataException("Incomplete sender history");
            if (next[2]!=room)
            {
                if (room==report[2])
                {
                    if (next[2]!=report[5]) return 2;
                    room=next[2];
                }
                else return next[2]==report[6] ? 4 : next[2]==estimate ? 5 : 6;
            }
            if (observations==4) return room==report[2] ? 1 : 3;
        }
        throw new InvalidDataException("Missing follow-up");
    }

    private static void CompareReader(Case c,ChoiceLog guess,ChoiceLog delivered,
        Observation predicted,Observation full,InferenceAudit[] groups)
    {
        int fork=guess.FirstDifference(delivered);
        int[] latest=[-1,-1];
        bool counted=false;
        for (int j=0;j<guess.Rows.Count;j++)
        {
            int[] row=guess.Rows[j];
            int tick=row[0], i=row[1], step=tick/120;
            if (tick>=120*predicted.When) break;
            if (latest[i]>=0 && row[3]==1 && step<ArrivalForecast.Horizon && c.Map.Links[row[2]].Length>1)
            {
                int[] report=guess.Rows[latest[i]];
                if (step-report[0]/120<=2)
                {
                    var plan=guess.Estimates![j] ?? throw new InvalidDataException("Missing estimate");
                    if (plan[0]!=report[5]) throw new InvalidDataException("Wrong receipt order");
                    bool wrong=!report.AsSpan(5).SequenceEqual(plan);
                    var cell=groups[report[2]==row[2] ? 0 : 1];
                    cell.Eligible++;
                    if (wrong) cell.WrongTail++;
                    if (report[6]!=plan[1])
                    {
                        cell.WrongSecond++;
                        cell.Followed[FollowedSecond(guess,latest[i],plan[1])]++;
                    }
                    if (fork==j)
                    {
                        if (!wrong || tick>=120*full.When)
                            throw new InvalidDataException("Different exit without a different forecast");
                        counted=true;
                        cell.Forks++;
                        if (predicted.When==NoMarker.Length && full.When<NoMarker.Length) cell.Gains++;
                        if (predicted.When<NoMarker.Length && full.When==NoMarker.Length) cell.Losses++;
                    }
                }
            }
            if (row[4]==1) latest[1-i]=j;
        }
        if (!counted && predicted.When!=full.When)
            throw new InvalidDataException("Unexplained discovery time");
    }

    private static void CompareInferences(KeyValuePair<string,int[][]>[] checks,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,float[] shipped,
        OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        PairForecast.Check();
        var format=new JsonSerializerOptions {IncludeFields=true};
        int[] draw=PairDraw();
        var output=new List<string>[checks.Length];
        Parallel.For(0,checks.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph)=checks[i];
            var prior=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var policy=OpeningPolicy(prior,new(graph,prior.Weights.Mobility,timing),0)
                with {Opening=new(0,1)};
            var estimate=policy with {Opening=new(0,1,InferPeer:true)};
            var starts=SplitPairs(name,graph).Select((pair,j)=>(pair,slot:draw[j],mobile:j%2==0)).ToArray();
            var rows=output[i]=new();
            foreach (string profile in Speeds)
            foreach (var group in starts.GroupBy(x=>x.pair.same.Radio))
            foreach (string mode in new[]{"same","immediate","mean","paired","swapped"})
            {
                int[] joint=new int[32], frequencies=new int[16];
                double[] expected=new double[5];
                int paths=0,initial=0;
                double gainMass=0,lossMass=0;
                InferenceAudit[] audit=[new(),new()];
                foreach (var (pair,slot,mobile) in group)
                {
                    frequencies[slot]++;
                    var times=schedule.Pairs[slot];
                    int a=times[0],b=times[1],mid=(a+b)/2;
                    var c=mode switch
                    {
                        "same"=>pair.same,
                        "immediate"=>pair.split,
                        "mean"=>pair.split with {FirstTick=mid,PartnerTick=mid},
                        "paired"=>pair.split with {FirstTick=a,PartnerTick=b},
                        "swapped"=>pair.split with {FirstTick=b,PartnerTick=a},
                        _=>throw new InvalidDataException("Unknown schedule")
                    };
                    var judge=new MarkerReferee(c.Map,c.Start);
                    var clock=profiles[profile];
                    var guess=new ChoiceLog {Estimates=[]};
                    var delivered=new ChoiceLog();
                    var traces=new List<int[]>();
                    Observation[] scores=[
                        Measure(c,judge,clock,true,null),
                        Measure(c,judge,clock,true,null,released:shipped),
                        Measure(c,judge,clock,true,policy,1),
                        Measure(c,judge,clock,true,estimate,1,blind:traces,audit:guess),
                        Measure(c,judge,clock,true,policy,4,blind:traces,audit:delivered)];
                    if (scores[3].When==0) initial++;
                    if (mode=="same" && (!guess.Rows[0].AsSpan(5).SequenceEqual(guess.Rows[1].AsSpan(5))
                        || !guess.Rows[1].AsSpan(5).SequenceEqual(guess.Estimates[2])
                        || guess.Rows[0][4]!=0 || guess.Rows[1][4]!=1))
                        throw new InvalidDataException("Shared initial plans or receipt order changed");
                    CompareReader(c,guess,delivered,scores[3],scores[4],audit);
                    if (!traces[0].AsSpan().SequenceEqual(traces[1])) paths++;
                    var delta=Delta(judge,c,mobile,traces[1],traces[0]);
                    gainMass+=delta.Gain;
                    lossMass+=delta.Loss;
                    int mask=0;
                    for (int k=0;k<scores.Length;k++)
                    {
                        if (scores[k].When<NoMarker.Length) mask |= 1<<k;
                        expected[k]+=scores[k].Probability;
                    }
                    joint[mask]++;
                }
                rows.Add(JsonSerializer.Serialize(new {name,profile,radio=group.Key,mode,frequencies,
                    initial,joint,expected,paths,gainMass,lossMass,audit},format));
            }
        });
        foreach (var row in output.SelectMany(x=>x)) Console.WriteLine(row);
    }
}
