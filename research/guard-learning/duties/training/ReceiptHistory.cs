using System.Text.Json;

// Rolling evidence available at a receiver. A gap discards stale transitions.
// No unreported future stop, movement duration or simulation outcome is needed.
internal sealed class ReceiptHistory
{
    private int step = -100, origin, first, same, moved, changed;
    internal int State { get; private set; }

    internal void Add(int now,int room,int goal)
    {
        if (now<=step) throw new InvalidDataException("Report time did not advance");
        if (now!=step+1)
            same=moved=changed=0;
        else
        {
            bool advance = origin!=room;
            bool redirect = advance ? first!=room : goal!=first;
            same = !advance && !redirect ? Math.Min(3,same+1) : 0;
            moved = (moved*2+(advance ? 1 : 0))&7;
            changed = (changed*2+(redirect ? 1 : 0))&7;
        }
        origin=room;
        first=goal;
        step=now;
        static int Count(int bits) => (bits&1)+((bits>>1)&1)+(bits>>2);
        State = 100*same+10*Count(moved)+Math.Min(2,Count(changed));
    }

    internal int Key(int leg,int distance)
    {
        if (leg<0 || leg>=ItineraryMap.Steps || distance<0 || distance>leg+1 || leg==0 && distance!=1)
            throw new InvalidDataException("Invalid reported distance");
        return (leg+1)*10000+distance*1000+State;
    }
}

internal static partial class RouteTraining
{
    private static void CheckReceiptHistory()
    {
        // A point mass at the second sample, with the other half still censored.
        double[] point=[0,.5,.5];
        if (ReceiptOrder.Remaining(point,1,1)!=0 || ReceiptOrder.Remaining(point,2,3)!=.5 ||
            Math.Abs(ReceiptOrder.Remaining(point,1,3)-.35)>1e-12 ||
            Math.Abs(ReceiptOrder.Remaining(point,3,3)-.35)>1e-12)
            throw new InvalidDataException("Bad lag or censored arrival mass");
        var h=new ReceiptHistory();
        h.Add(1,1,2); h.Add(2,1,2);
        if (h.Key(1,2)!=22100) throw new InvalidDataException("Bad wait");
        h.Add(3,2,3);
        if (h.State!=10) throw new InvalidDataException("Missed advance");
        h.Add(4,2,4); h.Add(5,5,2);
        if (h.State!=22) throw new InvalidDataException("Missed diversion");
        h.Add(6,5,2);
        if (h.State!=112) throw new InvalidDataException("Stale progress");
        h.Add(8,6,2);
        if (h.State!=0) throw new InvalidDataException("Bridged a missing receipt");
    }

    private static void ObserveReceipts(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        CheckReceiptHistory();
        var jobs = new[]{"train","validation"}.SelectMany(split=>maps[split].Select(
            pair=>(split,name:pair.Key,graph:pair.Value))).ToArray();
        var output=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (split,name,graph)=jobs[i];
            var policy=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var cases=Cases(new() { [name]=graph },2490101+i*1000,4096,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows=output[i]=new();
            foreach (string profile in Speeds)
            {
                // For every cell store exposures, still-at-risk counts and first entries at each deadline.
                var cells = new SortedDictionary<int,int[]>();
                foreach (var c in cases)
                {
                    var log = new ChoiceLog();
                    int[] pos = new int[NoMarker.Length*2];
                    int end=TimedSearch(c with {Token=NoMarker},profiles[profile],true,null,4,
                        coverage:policy,positions:pos,audit:log);
                    if (end!=NoMarker.Length || log.Rows.Count!=pos.Length)
                        throw new InvalidDataException("Incomplete observation path");
                    ReceiptHistory[] history=[new(),new()];
                    for (int slot=0;slot<log.Rows.Count;slot++)
                    {
                        var r=log.Rows[slot];
                        int t=slot/2, who=slot%2;
                        if (r[0]!=t*120 || r[1]!=who || r[2]!=pos[slot] || r[4]!=(slot==0 ? 0 : 1) ||
                            r.Length!=5+ItineraryMap.Steps)
                            throw new InvalidDataException("Changed delivery order or forecast horizon");
                        if (r[4]==0 || t==end-1) continue;
                        var h=history[1-who];
                        h.Add(t,r[2],r[5]);
                        for (int leg=0;leg<ItineraryMap.Steps;leg++)
                        {
                            int goal=r[5+leg];
                            int key=h.Key(leg,c.Map.Distance[r[2],goal]);
                            if (!cells.TryGetValue(key,out var bin))
                                cells[key]=bin=new int[3*(end-1)];
                            bool seen=false;
                            for (int j=t+1;j<end;j++)
                            {
                                int d=j-t-1;
                                bin[d*3]++;
                                if (!seen) bin[d*3+1]++;
                                if (!seen && pos[j*2+who]==goal && pos[(j-1)*2+who]!=goal)
                                {
                                    bin[d*3+2]++;
                                    seen=true;
                                }
                            }
                        }
                    }
                }
                rows.Add(JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,
                    cells=cells.Select(kv=>new int[]{kv.Key}.Concat(kv.Value))}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
