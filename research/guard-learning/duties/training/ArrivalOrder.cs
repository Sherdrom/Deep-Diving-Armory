// Probability that a reported destination is covered by the time we check it.
// Neither the actual travel profile nor an undelivered route enters this table.
internal sealed record OrderWeights(double Strength, double Continue, int Grace);

internal sealed class ArrivalOrder
{
    private const int End = ArrivalForecast.Horizon, Steps = ItineraryMap.Steps;
    private readonly double[,,,] overlap = new double[End+1,3,Steps,Steps];
    internal double Overlap(int step, int age, int own, int peer) => overlap[step,age,own,peer];

    internal ArrivalOrder(OrderWeights weights, ArrivalForecast[] profiles, double[][]? observed = null,
                          double[][]? peerTimes = null)
    {
        if (profiles.Length == 0) throw new ArgumentException("Missing transit distribution.");
        if (observed != null)
        {
            if (observed.Length is <1 or >2 || observed.Any(a => a.Length!=3 ||
                a.Any(p=>!double.IsFinite(p) || p<0 || p>1) || a[0]>a[1] || a[1]>a[2]) ||
                observed.Length==2 && observed[1].Where((p,i)=>p>observed[0][i]).Any())
                throw new ArgumentException("Invalid delivery probabilities.");
        }
        for (int step=0; step<End; step++)
        for (int age=0; age<=Math.Min(step,2); age++)
        for (int own=0; own<Steps; own++)
        for (int peer=0; peer<(peerTimes?.Length ?? Steps); peer++)
        {
            // The two characters share a profile but draw durations independently.
            // Condition on reaching our room while there is still time to check it.
            double both = 0, self = 0;
            foreach (var timing in profiles)
            for (int t=1; t<=End-step; t++)
            {
                double p = timing.Arrive[own,t];
                int limit = age + Math.Min(End-step,t+weights.Grace);
                self += p;
                if (observed == null)
                    both += p * (peerTimes==null ? timing.By(peer,limit) : peerTimes[peer][limit]);
                else
                {
                    // The measured prefix already includes the chance of changing course.
                    int index = Math.Min(limit,3)-1;
                    double covered = peer < observed.Length ? observed[peer][index]
                        : Math.Min(observed[^1][index], timing.By(peer,limit)*Math.Pow(weights.Continue,peer));
                    both += p * covered;
                }
            }
            if (self>0)
            {
                double confidence = (observed == null ? Math.Pow(weights.Continue,peer) : 1)/(1+.5*age);
                overlap[step,age,own,peer] = Math.Min(1,weights.Strength*confidence*both/self);
            }
        }
    }
}
