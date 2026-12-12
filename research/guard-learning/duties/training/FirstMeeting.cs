// For each proposed walk, value a moving marker only on the first shared sample.
// The cache is local to one graph and training worker. It never sees a trial marker.
internal sealed class FirstMeeting
{
    private const int End = ArrivalForecast.Horizon, Steps = ItineraryMap.Steps;
    private readonly int[][] graph;
    private readonly double mobility;
    private readonly double[][] hazards;
    private readonly Dictionary<(int,int[]),double[]> cache = new();
    private readonly double[] a,b,buffer;

    internal FirstMeeting(int[][] graph,double mobility,ArrivalForecast[] timing)
    {
        if (timing.Length==0 || mobility is <0 or >1 || !double.IsFinite(mobility))
            throw new InvalidDataException("Missing or invalid first meeting model");
        this.graph=graph;
        this.mobility=mobility;
        hazards=timing.Select(clock =>
        {
            // The first-exit distribution already includes retries. Reuse it only
            // after actually moving, keeping the speed profile fixed within a walk.
            var probabilities=new double[End];
            double remaining=1;
            for (int age=0;age<End;age++)
            {
                double mass=clock.Arrive[0,age+1];
                probabilities[age]=remaining>1e-12 ? Math.Clamp(mass/remaining,0,1) : 0;
                remaining-=mass;
            }
            return probabilities;
        }).ToArray();
        a=new double[(Steps+1)*(End+1)*Steps*graph.Length];
        b=new double[a.Length];
        buffer=new double[graph.Length];
    }

    internal double[] Weights(int origin,int[] path)
    {
        if (cache.TryGetValue((origin,path),out var result)) return result;
        if (path.Length!=Steps) throw new InvalidDataException("Expected a full walk");
        int n=graph.Length;
        result=new double[n*Steps];
        int Index(int leg,int age,int credit) => ((leg*(End+1)+age)*Steps+credit)*n;
        foreach (var hazard in hazards)
        {
            var (next,current)=(a,b);
            Array.Clear(next);
            for (int t=End-1;t>=0;t--)
            {
                for (int leg=0;leg<=Math.Min(t,Steps);leg++)
                for (int age=leg==0 ? t : 0;age<=t-leg;age++)
                for (int credit=0;credit<Steps;credit++)
                {
                    int here=leg==0 ? origin : path[leg-1];
                    int stay=Index(leg,age+1,credit), move=Index(leg+1,0,credit);
                    int offset=Index(leg,age,credit);
                    double p=hazard[age];
                    for (int j=0;j<n;j++)
                    {
                        // A meeting ends the walk, including while waiting at the
                        // origin. No exit receives credit before the first move.
                        double wait=j!=here ? next[stay+j] : credit==leg-1 ? 1 : 0;
                        double go=leg==Steps ? 0 : j!=path[leg] ? next[move+j] : credit==leg ? 1 : 0;
                        buffer[j]=(1-p)*wait+p*go;
                    }
                    for (int i=0;i<n;i++)
                    {
                        double neighbors=0;
                        foreach (int j in graph[i]) neighbors+=buffer[j];
                        current[offset+i]=graph[i].Length==0 ? buffer[i] :
                            (1-mobility)*buffer[i]+mobility*neighbors/graph[i].Length;
                    }
                }
                (current,next)=(next,current);
            }
            for (int i=0;i<result.Length;i++) result[i]+=next[i]/hazards.Length;
        }
        return cache[(origin,path)]=result;
    }

    internal static void Check()
    {
        int[][] graph=[[1],[0]];
        int[] path=[1,0,1,0];
        ArrivalForecast[] clocks=[new([(1,true),(1,false)]),new([(2,true)])];
        var test=new FirstMeeting(graph,.5,clocks);
        var values=test.Weights(0,path);
        // In this two-room chain, conditional on any walk the first meeting
        // at sample t has probability 2^-t. Compare to independent occupancies.
        for (int k=0;k<Steps;k++)
        {
            double exact=0;
            for (int t=1;t<=End;t++)
                exact+=clocks.Average(c=>c.Arrive[k,t]+c.Dwell[k,t])/Math.Pow(2,t);
            if (Math.Abs(exact-values[2*k+1])>1e-10)
                throw new InvalidDataException("First meeting or dwell counted incorrectly");
        }
        ArrivalForecast[] instant=[new([(1,true)])];
        var fixedMark=new FirstMeeting(graph,0,instant).Weights(0,path);
        var swaps=new FirstMeeting(graph,1,instant).Weights(0,path);
        if (fixedMark[1]!=1 || fixedMark[5]!=0 || Enumerable.Range(0,Steps).Any(k=>swaps[2*k+1]!=0))
            throw new InvalidDataException("Repeated visit or crossing credited a second time");
    }
}
