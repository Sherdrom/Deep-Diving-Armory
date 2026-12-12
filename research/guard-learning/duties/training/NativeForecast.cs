using DDA.EnemyAI;
using System.Text.Json;

internal static partial class RouteTraining
{
    private sealed record ShadowInput(int[][] Links,int[][][] Actors);

    // The replay provides one actor's observed room and the most recent actual
    // receipt in each interval. Decisions here never affect the recorded walk.
    private static void ReplayForecast(Dictionary<string,Move[]> profiles,CoverageSetup setup,
        OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        if (schedule.Variant!=2 || schedule.Observations is not {Length:2} scenes)
            throw new InvalidDataException("Expected two native layouts and frozen forecast 2");
        foreach (var (links,actors) in scenes)
        {
            var walks=new ItineraryMap(links);
            var distances=PatrolRoute.Distances(links);
            var table=CompilePlan(links,profiles,includeLeaves:true,contactCredit:.1*schedule.ContactCredit);
            var prior=ContinuePolicy(setup with {History=table},schedule,timing,12);
            var projection=prior with {Joint=new PairForecast(links,prior.Weights.Mobility,timing),
                JointRule=6,ProjectHead=true};
            bool Valid(int r) => (uint)r<links.Length && links[r].Length!=0;
            foreach (var samples in actors)
            {
                if (samples.Length!=7 || samples.Any(x=>x.Length!=4 || !Valid(x[1]) || x[0]!=samples[0][0]))
                    throw new InvalidDataException("Expected seven personal samples and a fixed identity");
                CoveragePatrol Create(CoverageSetup policy) =>
                    new(links,walks,distances,samples[0][1],samples[0][0],policy);
                var baseline=Create(prior);
                var current=Create(projection);
                int[] Choose(CoveragePatrol actor,int t)
                {
                    int[] fields=samples[t];
                    int here=fields[1],from=fields[2],goal=fields[3];
                    actor.Visit(here,t);
                    if (from!=-1)
                    {
                        if (!Valid(from) || goal!=-1 && !links[from].Contains(goal))
                            throw new InvalidDataException("Invalid next stop in delivered prefix");
                        actor.Receive(from,goal==-1 ? [] : [goal],1,t);
                    }
                    else if (goal!=-1) throw new InvalidDataException("Goal without a report");
                    var route=actor.Plan(here,t);
                    int at=here;
                    foreach (int next in route)
                    {
                        if (!links[at].Contains(next)) throw new InvalidDataException("Unreachable itinerary");
                        at=next;
                    }
                    return route;
                }
                var outcomes=new List<int[]>();
                for (int t=0;t<samples.Length;t++)
                {
                    var old=Choose(baseline,t);
                    var plan=Choose(current,t);
                    bool eligible=current.HasCurrentPlan(t) && links[samples[t][1]].Length>1;
                    outcomes.Add([old[0],plan[0],eligible ? 1 : 0,current.SkippedRoom ? 1 : 0]);
                }
                Console.WriteLine(JsonSerializer.Serialize(outcomes));
            }
        }
    }
}
