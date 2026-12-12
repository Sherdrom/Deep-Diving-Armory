// First crossing probabilities fitted on the station controls. Only the reported
// room, previous delivered room and delivered itinerary prefix enter the lookup.
internal sealed record WaypointData(double[][] Crossing, Dictionary<string,int[][]> Bands);

internal sealed class WaypointOrder
{
    private const int End = ArrivalForecast.Horizon;
    private readonly Dictionary<(int from,int here,int goal),int> bands = new();
    private readonly Dictionary<int,ArrivalOrder> cache = new();
    private readonly double[][] masses;
    private readonly ArrivalForecast[] clocks;
    private readonly OrderWeights weights;

    internal WaypointOrder(WaypointData data, string name, int[][] graph, ArrivalForecast[] timing,
                           OrderWeights original)
    {
        if (data.Crossing.Length!=3 || data.Crossing.Any(line=>line.Length!=3 ||
            line.Any(x=>!double.IsFinite(x) || x<0 || x>1) || line[0]>line[1] || line[1]>line[2]))
            throw new InvalidDataException("Invalid waypoint crossing probabilities");
        foreach (var edge in data.Bands[name])
        {
            if (edge.Length!=4 || edge[1]<0 || edge[1]>=graph.Length || !graph[edge[1]].Contains(edge[2]) ||
                edge[0]!=-1 && !graph[edge[1]].Contains(edge[0]) || edge[3] is <0 or >3 ||
                !bands.TryAdd((edge[0],edge[1],edge[2]),edge[3]))
                throw new InvalidDataException("Invalid waypoint transition");
        }
        if (bands.Count!=graph.Sum(links=>links.Length*(links.Length+1)))
            throw new InvalidDataException("Missing waypoint distance");
        clocks=timing;
        // ContinuePolicy 12 inherits the same continuation rate as 6.
        weights=original with {Continue=1};
        double[] originalCdf=Enumerable.Range(0,End+1).Select(t=>timing.Average(p=>p.By(0,t))).ToArray();
        masses = data.Crossing.Select(line=>Mass(line,originalCdf)).Append(
            Mass(originalCdf[1..4],originalCdf)).ToArray();
    }

    private static double[] Mass(double[] line,double[] cdf)
    {
        if (cdf[3]>=1) throw new InvalidDataException("No reference tail beyond six seconds");
        double[] values=new double[End+1];
        double previous=0;
        for (int t=1;t<=End;t++)
        {
            double p=t<=3 ? line[t-1] : 1-(1-line[2])*(1-cdf[t])/(1-cdf[3]);
            values[t]=p-previous;
            previous=p;
        }
        return values;
    }

    internal static double[] Convolve(double[] previous,double[] next)
    {
        double[] result=new double[End+1];
        for (int t=1;t<=End;t++)
            for (int d=1;d<=t;d++)
                result[t]+=previous[t-d]*next[d];
        return result;
    }

    // A table is shared only by trials for one map on one worker.
    internal ArrivalOrder For(int from,int here,ReadOnlySpan<int> delivered)
    {
        int code=1;
        foreach (int goal in delivered)
        {
            if (!bands.TryGetValue((from,here,goal),out int band))
                band=bands[(-1,here,goal)];
            code=code*4+band;
            (from,here)=(here,goal);
        }
        if (cache.TryGetValue(code,out var order)) return order;
        double[][] cdf=new double[delivered.Length][];
        double[] current=new double[End+1];
        current[0]=1;
        for (int j=0;j<cdf.Length;j++)
        {
            int band=(code >> (2*(cdf.Length-j-1)))&3;
            current=Convolve(current,masses[band]);
            cdf[j]=new double[End+1];
            for (int t=1;t<=End;t++) cdf[j][t]=Math.Min(1,cdf[j][t-1]+current[t]);
        }
        return cache[code]=new ArrivalOrder(weights,clocks,peerTimes:cdf);
    }

    internal static void Check(int[][] line)
    {
        // With exactly one step left, the first two conditional probabilities
        // below are also the overlaps. The concealed suffix cannot change them.
        List<int[]> edges=new();
        for (int here=0;here<line.Length;here++)
            foreach (int from in line[here].Prepend(-1))
                foreach (int goal in line[here])
                    edges.Add([from,here,goal,from==-1 ? 0 : 1]);
        var data=new WaypointData([[.5,.75,1],[.25,.5,.75],[0,0,0]],new() {["test"]=edges.ToArray()});
        var order=new WaypointOrder(data,"test",line,[new ArrivalForecast([(1,true),(1,false)])],new(1,1,0));
        var shortPlan=order.For(-1,0,[1]);
        var longPlan=order.For(-1,0,[1,2]);
        if (shortPlan.Overlap(End-1,0,0,0)!=.5 || longPlan.Overlap(End-1,0,0,0)!=.5 ||
            order.For(2,1,[0]).Overlap(End-1,0,0,0)!=.25 ||
            longPlan.Overlap(End-1,0,0,1)!=0 || longPlan.Overlap(End-2,0,1,1)!=.125)
            throw new InvalidDataException("Inconsistent distance-band order or prefix");
    }
}
