using DDA.EnemyAI;
using System.Text.Json;

internal static partial class RouteTraining
{
    private sealed record NativePanel(int[][] Graph, NativeActor[] Actors);
    private sealed record NativeActor(int Id, bool Project, int[][] Events, int[][] Windows);

    // Keep the native order of rooms and neighbors. Both tie breaking and the
    // personal history table use indices, not the in-game labels.
    private static void ReplayNative(Dictionary<string,Move[]> profiles, CoverageSetup setup,
        OpeningSchedule schedule, ArrivalForecast[] timing)
    {
        if (schedule.Native is not {Length:>0} panels)
            throw new InvalidDataException("Missing native graph");
        foreach (var (graph,actors) in panels)
        {
            int[] labels=graph.Select(row=>row[0]).ToArray();
            var index=labels.Select((id,i)=>(id,i)).ToDictionary(x=>x.id,x=>x.i);
            var links=graph.Select(row=>row.Skip(1).Select(id=>index[id]).ToArray()).ToArray();
            int Room(int i) => i<0 ? 0 : labels[i];
            var walks=new ItineraryMap(links);
            var distances=PatrolRoute.Distances(links);
            var starts=actors.Select(a=>index[a.Events[0][1]]).Distinct();
            var table=CompilePlan(links,profiles,includeLeaves:true,contactCredit:.1*schedule.ContactCredit,
                                  starts:starts);
            var prior=ContinuePolicy(setup with {History=table},schedule,timing,12);
            var policy=prior with {Joint=new PairForecast(links,prior.Weights.Mobility,timing),
                JointRule=6,ProjectHead=true};
            foreach (var actor in actors)
            {
                // An event is a visit, a receipt, or a request to choose. No
                // recorded exit, future move, or other actor's pose is supplied.
                IEnumerable<int[]> Replay(int hideFrom=-1,int through=-1,bool keepOnPosition=false)
                {
                    var audit=new ProjectionAudit(actor.Project);
                    int here=-1,sampled=-1,source=-1,first=-1,last=-1,n=0,previous=0;
                    CoveragePatrol? planner=null;
                    foreach (int[] e in actor.Events)
                    {
                        int tick=e[0],t=tick/120;
                        if (tick<previous || tick<1 || tick>720)
                            throw new InvalidDataException("Out of order native input");
                        previous=tick;
                        if (e.Length==2)
                        {
                            int room=index[e[1]];
                            if (links[room].Length==0 || sampled==t && here==room) continue;
                            planner ??=new(links,walks,distances,room,actor.Id,policy) {Audit=audit};
                            if (sampled+1!=t) planner.MissHistory();
                            planner.Visit(room,t);
                            sampled=t;
                            here=room;
                        }
                        else if (e.Length==3 && planner!=null)
                        {
                            source=index[e[1]];
                            first=index.TryGetValue(e[2],out int dest) && links[source].Contains(dest) ? dest : -1;
                            bool hidden=hideFrom>=0 && tick>=hideFrom;
                            if (hidden) first=-1;
                            // Control: preserve only the opportunity to keep our
                            // own second stop on a fresh position-only receipt.
                            audit.KeepOnPosition=keepOnPosition && (hideFrom<0 || hidden);
                            planner.Receive(source,first<0 ? [] : [first],1,t);
                            last=tick;
                            n++;
                        }
                        else if (e.Length==1 && planner!=null && sampled==t)
                        {
                            int exit=planner.Plan(here,t)[0];
                            bool usable=links[here].Length>1 && planner.HasCurrentPlan(t);
                            yield return [tick,t,Room(here),last,Room(source),Room(first),n,usable ? 1 : 0,
                                Room(audit.Before),Room(audit.After),Room(exit),planner.SkippedRoom ? 1 : 0,
                                links[here].Length];
                            if (tick==through) yield break;
                        }
                        else throw new InvalidDataException("Unobserved native input");
                    }
                }

                var original=Replay().ToArray();
                int[][] Branch(int[] window,bool keepOnPosition)
                {
                    int start=window[0],end=window[1],i=0;
                    var decisions=new List<int[]>();
                    foreach (var row in Replay(start,end,keepOnPosition))
                    {
                        int[] factual=original[i++];
                        if (row[0]<start)
                        {
                            if (!row.SequenceEqual(factual)) throw new InvalidDataException("Different history");
                            continue;
                        }
                        decisions.Add(row);
                        if (row[10]!=factual[10]) break;
                    }
                    return decisions.ToArray();
                }
                // With the original inbox intact, also screen a rule which
                // accepts a fresh location as enough to keep one's own plan.
                IEnumerable<int[]> Candidate()
                {
                    int i=0;
                    foreach (var row in Replay(keepOnPosition:true))
                    {
                        yield return row;
                        if (row[10]!=original[i++][10]) yield break;
                    }
                }
                Console.WriteLine(JsonSerializer.Serialize(new { original,
                    branches=actor.Windows.Select(w=>Branch(w,false)),
                    keep=actor.Windows.Select(w=>Branch(w,true)), candidate=Candidate() }));
            }
        }
    }
}
