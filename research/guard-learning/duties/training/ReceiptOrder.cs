// Convert an observed probability curve to the chance that a peer covers a room
// by our own possible arrival. All movement profiles have the same prior.
internal sealed class ReceiptOrder
{
    private const int End=ArrivalForecast.Horizon;
    private sealed record Penalty(double[,,] Moving,double[,,]? Fixed);
    private readonly Dictionary<int,Penalty> tables=new();
    private readonly double[] arrivals=new double[ItineraryMap.Steps];
    private readonly int first;
    private readonly bool blend;
    internal bool ChangesFirst => first==0;

    internal ReceiptOrder(int id,Dictionary<int,double[]> curves,ArrivalForecast[] timing,ArrivalForecast self,double strength)
    {
        if (id<1 || id>15 || timing.Length==0 || Enumerable.Range(1,4).Any(j=>!curves.ContainsKey(j)))
            throw new InvalidDataException("Invalid receiver experiment");
        bool lag=id>=10;
        first=lag ? (id-10)/2 : (id-1)/3;
        int mode=lag ? 3 : (id-1)%3;
        blend=mode==1;
        for (int k=0;k<arrivals.Length;k++) arrivals[k]=self.By(k,End);
        foreach (var (code,curve) in curves)
        {
            if (curve.Length!=End || curve.Where((p,t)=>!double.IsFinite(p) || p<0 || p>1 ||
                    t>0 && curve[t-1]>p).Any())
                throw new InvalidDataException("Non-monotonic arrival curve");
            var weights=new double[End+1,3,ItineraryMap.Steps];
            double[,,]? stationary=lag && id%2==1 ? new double[End+1,3,ItineraryMap.Steps] : null;
            tables.Add(code,new Penalty(weights,stationary));
            for (int step=0;step<End;step++)
            for (int age=0;age<=Math.Min(step,2);age++)
            for (int own=0;own<ItineraryMap.Steps;own++)
            {
                double total=0, covered=0;
                foreach (var profile in timing)
                for (int t=1;t<=End-step;t++)
                {
                    double p=profile.Arrive[own,t];
                    double chance=curve[age+t-1];
                    if (lag)
                    {
                        chance=Remaining(curve,age+t,age+End-step);
                        if (stationary==null) chance=.45*chance+.55*curve[age+End-step-1];
                    }
                    else if (mode==2) chance=.45*chance+.55*curve[age+End-step-1];
                    total+=p;
                    covered+=p*chance;
                }
                if (total>0)
                {
                    weights[step,age,own]=Math.Min(1,strength*covered/total/(1+.5*age));
                    if (stationary!=null)
                        stationary[step,age,own]=Math.Min(1,strength*curve[age+End-step-1]/(1+.5*age));
                }
            }
        }
    }

    internal static double Remaining(double[] curve,int time,int until)
    {
        double overlap=0,previous=0;
        for (int t=1;t<=until;t++)
        {
            overlap+=(curve[t-1]-previous)*Math.Pow(.7,Math.Abs(t-time));
            previous=curve[t-1];
        }
        return overlap;
    }

    internal double Overlap(int key,int step,int age,int own,double prior,double fixedMass,double value)
    {
        if (key/10000<=first) return prior;
        if (!tables.TryGetValue(key,out var values) &&
            !tables.TryGetValue(key/100,out values) &&
            !tables.TryGetValue(key/1000,out values))
            values=tables[key/10000];
        double fitted=values.Moving[step,age,own];
        if (values.Fixed!=null && value>0)
        {
            double fraction=Math.Clamp(fixedMass*arrivals[own]/value,0,1);
            fitted+=fraction*(values.Fixed[step,age,own]-fitted);
        }
        return blend ? .5*(prior+fitted) : fitted;
    }
}

internal static partial class RouteTraining
{
    private static ReceiptOrder ReceiptModel(OpeningSchedule schedule,ArrivalForecast[] timing,ArrivalForecast self,int id)
        => new(id,schedule.Curves ?? throw new InvalidDataException("No first-entry estimates"),
            timing,self,schedule.Weights.Strength);
}
