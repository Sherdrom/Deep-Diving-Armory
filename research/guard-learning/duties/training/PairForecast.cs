// Policy-side estimate on two proposed routes. Never receives the marker,
// the actual transit profile, a trial random stream or the peer's current state.
internal sealed class PairForecast
{
    private const int End=ArrivalForecast.Horizon, Stops=ItineraryMap.Steps;
    private readonly int[][] links;
    private readonly double mobility;
    private readonly bool untilArrival, protectNearby;
    private readonly List<(int[] Self,int[] Peer)> clocks=new();
    private readonly Dictionary<(int,int,int,int,ulong),double[]> cache=new();

    internal PairForecast(int[][] graph,double mobility,ArrivalForecast[] profiles,
                          bool untilArrival=false,bool protectNearby=false)
    {
        if (graph.Length>256 || profiles.Length==0 || !double.IsFinite(mobility) || mobility is <0 or >1)
            throw new InvalidDataException("Invalid paired route model");
        links=graph;
        this.mobility=mobility;
        this.untilArrival=untilArrival;
        this.protectNearby=protectNearby;
        // Stratify the first-exit CDF separately at every leg. Give both
        // officers each sample on both sides of the comparison.
        var random=new Random(327113);
        foreach (var profile in profiles)
        {
            const int samples=16;
            int[][] paths=Enumerable.Range(0,samples).Select(_=>new int[End+1]).ToArray();
            int[] elapsed=new int[samples];
            for (int k=0;k<Stops;k++)
            {
                int[] ranks=Enumerable.Range(0,samples).ToArray();
                random.Shuffle(ranks);
                for (int j=0;j<samples;j++)
                {
                    double u=(ranks[j]+.5)/samples;
                    int d=1;
                    while (d<=End && profile.By(0,d)<u) d++;
                    elapsed[j]+=d;
                    for (int t=elapsed[j];t<=End;t++) paths[j][t]=k+1;
                }
            }
            for (int j=0;j<samples;j++) clocks.Add((paths[j],paths[j^1]));
        }
    }

    // The cache stores one linear functional of the receiver's current beliefs
    // per path pair. Each worker has its own graph and cache.
    private double[] Weights(int here,int[] path,int reported,int[] plan,int age,int horizon)
    {
        if (path.Length!=Stops || plan.Length!=Stops || age<0 || horizon<=0 || age+horizon>End)
            throw new InvalidDataException("Expected a complete delivered route and valid clock");
        ulong code=0;
        for (int i=0;i<Stops;i++) code=(code<<16) | ((ulong)path[i]<<8) | (uint)plan[i];
        var key=(here,reported,age,horizon,code);
        if (cache.TryGetValue(key,out var weights)) return weights;
        int n=links.Length;
        var later=new double[n];
        var now=new double[n];
        weights=new double[2*n];
        Span<int> checkedAt=stackalloc int[n];
        checkedAt.Clear();
        int trial=0;
        bool nearby=protectNearby && links[here].Contains(plan[1]);
        foreach (var (self,peer) in clocks)
        {
            trial++;
            int limit=nearby ? 1 : Stops;
            if (untilArrival && !nearby)
            {
                // A new personal choice can invalidate the rest of the announced route.
                // Keep at least its head. Use sampled times only, never actual movement.
                int due=1;
                while (due<horizon && self[due]==0) due++;
                limit=Math.Max(1,peer[due+age]);
            }
            Array.Clear(later);
            for (int t=horizon;t>=1;t--)
            {
                int a=self[t]==0 ? here : path[self[t]-1];
                int leg=Math.Min(limit,peer[t+age]);
                int b=leg==0 ? reported : plan[leg-1];
                if (checkedAt[a]!=trial) { weights[a]++; checkedAt[a]=trial; }
                if (checkedAt[b]!=trial) { weights[b]++; checkedAt[b]=trial; }
                // A match at this sample replaces, rather than adds to, later
                // chances. Integrate one marker transition back to the prior time.
                later[a]=later[b]=1;
                for (int i=0;i<n;i++)
                {
                    double sum=0;
                    foreach (int j in links[i]) sum+=later[j];
                    now[i]=links[i].Length==0 ? later[i] :
                        (1-mobility)*later[i]+mobility*sum/links[i].Length;
                }
                (now,later)=(later,now);
            }
            for (int i=0;i<n;i++) weights[n+i]+=later[i];
        }
        for (int i=0;i<weights.Length;i++) weights[i]/=clocks.Count;
        return cache[key]=weights;
    }

    internal double Value(int here,int[] path,int reported,int[] plan,int age,int horizon,
                          double[] stationary,double[] mobile)
    {
        var weights=Weights(here,path,reported,plan,age,horizon);
        double score=0;
        for (int i=0;i<links.Length;i++) score+=stationary[i]*weights[i]+mobile[i]*weights[links.Length+i];
        return score;
    }

    internal static void Check()
    {
        int[][] line=[[1],[0,2],[1]];
        int[] left=[0,1,0,1],right=[2,1,2,1];
        double[] zero=[0,0,0],both=[1,0,1];
        var model=new PairForecast(line,.5,[new([(1,true)])]);
        double Score(int[] peer,int t,double[] a,double[] b) => model.Value(1,left,1,peer,0,t,a,b);
        if (Score(left,4,both,zero)!=1 || Score(right,1,both,zero)!=2 ||
            Score(right,1,zero,both)!=1 || Score(right,2,zero,both)!=1.5 ||
            Score(left,1,zero,[0,1,0])!=.25 || Score(right,1,zero,[0,1,0])!=.5)
            throw new InvalidDataException("Double credit or wrong marker timing in pair projection");
        var slow=new PairForecast(line,.5,[new([(2,true)])]);
        if (slow.Value(1,left,1,right,0,1,both,zero)!=0 ||
            slow.Value(1,left,1,right,1,1,both,zero)!=1 || slow.Value(1,left,1,right,0,2,both,zero)!=2)
            throw new InvalidDataException("Reported plan age ignored");
        int[][] fork=[[1,2],[0,3],[0,3],[1,2]];
        double Second(bool cap,bool protect,int age,bool near=true) =>
            new PairForecast(fork,0,[new([(1,true)])],cap,protect).Value(0,[2,0,2,0],
                near ? 2 : 0,near ? [3,1,3,1] : [1,3,1,3],age,2,near ? [0,1,0,0] : [0,0,0,1],new double[4]);
        if (Second(false,false,0)!=1 || Second(true,false,0)!=0 || Second(true,false,1)!=1 ||
            Second(false,true,1)!=0 || Second(false,true,0,false)!=1 || Second(true,true,1)!=0)
            throw new InvalidDataException("Wrong forecast at a simultaneous or nearby second entry");
    }
}
