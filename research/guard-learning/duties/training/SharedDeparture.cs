using System.Text.Json;

internal static partial class RouteTraining
{
    private static CoverageSetup Shared(CoverageSetup prior,int id)
    {
        if (id<0 || id>7) throw new InvalidDataException("Unknown shared departure");
        return prior with {Recheck=id!=0,StartHead=id is 2 or 4,SplitExit=id>=3,
            MinSpace=id switch {5=>3,6=>4,7=>6,_=>0}};
    }

    private static CoverageSetup OpeningPolicy(CoverageSetup prior,PairForecast joint,int id)
    {
        if (id is <0 or >4) throw new InvalidDataException("Unknown opening policy");
        return prior with {Joint=joint,JointRule=6,ProjectHead=true,
            Recheck=id!=0,Opening=id==0 ? null : new(.25*(id-1),0)};
    }

    private static CoverageSetup LaterPolicy(CoverageSetup prior,PairForecast joint,int id)
    {
        double[] weights=[0,.125,.25,.5,1];
        if (id<0 || id>=weights.Length) throw new InvalidDataException("Unknown plan weight");
        return OpeningPolicy(prior,joint,3) with {Opening=new(.5,weights[id])};
    }

    private static void CompareReplies(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        bool later=schedule.Choice is "later-train" or "later-validation";
        bool opening=later || schedule.Choice is "opening-train" or "opening-validation";
        bool options=schedule.Choice is "options-train" or "options-validation";
        bool projection=options || schedule.Choice is "joint-train" or "joint-validation";
        if (projection || opening) PairForecast.Check();
        bool passage=schedule.Choice is "passage-train" or "passage-validation";
        if (passage)
        {
            bool[] seen=[true,false,false,false];
            double Value(int id,bool same,int second,params int[] report) =>
                CoveragePatrol.PassageCredit(id,same,seen,[1,second,1,0],report,.5);
            if (Value(1,true,2,1,3)!=.25 || Value(2,true,2,1,3)!=.5 || Value(2,false,2,1,3)!=0 ||
                Value(3,false,2,1,3)!=.25 || Value(4,false,2,1,3)!=.5 || Value(4,true,2,1)!=0 ||
                Value(4,true,0,1,3)!=0 || Value(4,true,2,1,3,1,2)!=0 || Value(4,true,2,3,1)!=0)
                throw new InvalidDataException("Incorrect credit at a shared passage");
            seen[1]=true;
            if (Value(4,true,2,1,3)!=0) throw new InvalidDataException("Already visited passage");
        }
        bool moving=schedule.Choice is "moving-train" or "moving-validation";
        if (moving && (CoveragePatrol.RestoreMoving(1,0,1,.5,1)!=0 ||
            CoveragePatrol.RestoreMoving(1,1,1,.5,1)!=.5 || CoveragePatrol.RestoreMoving(2,1,1,.5,1)!=.25 ||
            CoveragePatrol.RestoreMoving(3,1,1,.5,1)!=0 || CoveragePatrol.RestoreMoving(4,2,1,.5,.5)!=.125 ||
            CoveragePatrol.RestoreMoving(3,2,.5,.5,1)!=0))
            throw new InvalidDataException("Wrong reservation for a reported stop");
        bool meeting=schedule.Choice is "meeting-train" or "meeting-validation";
        if (meeting) FirstMeeting.Check();
        bool waypoint=schedule.Choice is "waypoint-train" or "waypoint-validation";
        bool visit=schedule.Choice is "visit-train" or "visit-validation";
        bool window=schedule.Choice is "window-train" or "window-validation";
        bool space=schedule.Choice is "space-train" or "space-validation";
        bool departure=space || schedule.Choice is "shared-train" or "shared-validation";
        bool lag=schedule.Choice is "lag-train" or "lag-validation";
        bool train=schedule.Choice!.EndsWith("-train",StringComparison.Ordinal);
        if (train==schedule.Variant.HasValue) throw new InvalidDataException("Select a single validation policy");
        string split=train ? "train" : "validation";
        int seed=later ? 2670101 : opening ? 2650101 : options ? 2630101 : projection ? 2620101 : passage ? 2610101 :
            moving ? 2600101 : meeting ? 2590101 : waypoint ? 2580101 :
            visit ? 2560101 : window ? 2550101 :
            space ? 2530101 : departure ? 2520101 : lag ? 2510101 : 2500101;
        bool suffixOnly=projection || passage || moving;
        bool fixedModel=opening || departure || window || visit || waypoint || meeting || suffixOnly;
        int[] ids=!train ? [0,schedule.Variant!.Value] : space ? [0,5,6,7] : fixedModel ? [0,1,2,3,4] :
            lag ? [0,10,11,12,13,14,15] : Enumerable.Range(0,10).ToArray();
        var models=ids.Select(id=>fixedModel || id==0 ? null : ReceiptModel(schedule,timing,setup.Forecast,id)).ToArray();
        var jobs=maps[split].ToArray();
        var output=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph)=jobs[i];
            var prior=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var meetings=meeting ? new FirstMeeting(graph,prior.Weights.Mobility,timing) : null;
            var together=projection || opening ? new PairForecast(graph,prior.Weights.Mobility,timing) : null;
            var distances=waypoint ? new WaypointOrder(schedule.Waypoints ??
                throw new InvalidDataException("Missing distance tables"),name,graph,timing,schedule.Weights) : null;
            int index=train ? i : i+maps["train"].Count;
            var cases=Cases(new() { [name]=graph },seed+index*1000,4096,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows=output[i]=new();
            foreach (string profile in Speeds)
            {
                var clock=profiles[profile];
                var joint=ids.Select(_=>new int[16]).ToArray();
                var scores=ids.Select(_=>new double[2]).ToArray();
                var strata=meeting || suffixOnly ? ids.Select(_=>new[] {new double[4],new double[4]}).ToArray() : null;
                var encounters=strata==null ? null : Enumerable.Range(0,2).Select(_=>
                    NoMarker.Select(_=>new double[5]).ToArray()).ToArray();
                var changes=ids.Select(_=>new int[2]).ToArray();
                var exits=ids.Select(_=>new int[2]).ToArray();
                var policies=ids.Select((id,m)=>later ? LaterPolicy(prior,together!,id) :
                    opening ? OpeningPolicy(prior,together!,id) :
                    projection ? prior with {Joint=together,JointRule=options && id>0 ? id+4 : id} :
                    passage ? prior with {SharedPassage=id} :
                    moving ? prior with {MovingCredit=id} :
                    meeting ? prior with {Meetings=meetings,MeetingVariant=id} :
                    waypoint ? prior with {Waypoints=distances,WaypointVariant=id} :
                    visit ? prior with {VisitRule=(ReportVisit)id} :
                    window ? prior with {WindowRule=(ReplanWindow)id} :
                    departure ? Shared(prior,id) : prior with {Receipts=models[m]}).ToArray();
                foreach (var c in cases)
                {
                    var judge=new MarkerReferee(c.Map,c.Start);
                    int[] Walk(CoverageSetup policy,int length,Departure? d=null)
                    {
                        int[] path=new int[NoMarker.Length*2];
                        int end=TimedSearch(c with {Token=NoMarker},clock,true,null,length,
                            coverage:policy,positions:path,departure:d);
                        if (end!=NoMarker.Length) throw new InvalidDataException("Short path");
                        return path;
                    }
                    var silent=Walk(prior,0);
                    int[][] control=new int[2][];
                    int[] firstReply=later ? new int[2] : [];
                    int[]? next=null;
                    int baseMask=0;
                    int? motion=null;
                    for (int m=0;m<ids.Length;m++)
                    {
                        var policy=policies[m];
                        if (m>0 && !silent.SequenceEqual(Walk(policy,0)))
                            throw new InvalidDataException("Silent route changed");
                        int mask=0;
                        int? reselected=null;
                        for (int k=0;k<2;k++)
                        {
                            int length=k==0 ? 4 : 1;
                            var d=new Departure();
                            var path=Walk(policy,length,d);
                            if (d.Received!=(policy.Recheck ? 1 : 0) || d.Changed>d.Received ||
                                !space && policy.SplitExit && d.Changed!=1 || d.Arrivals!=(motion??=d.Arrivals))
                                throw new InvalidDataException("Inconsistent departure or initial travel");
                            if (later && m>0 && d.Exit!=firstReply[k])
                                throw new InvalidDataException("Future reports changed initial reply");
                            if (later && m==0) firstReply[k]=d.Exit;
                            if (k==0) reselected=d.Exit;
                            else if (policy.StartHead && d.Exit!=reselected)
                                throw new InvalidDataException("Unknown suffix affected initial exit");
                            if (space && m>0 && d.Changed==0 && !path.SequenceEqual(control[k]))
                                throw new InvalidDataException("Declined departure changed original path");
                            if (departure && !space && train && k==1 && m>0)
                            {
                                if (ids[m]%2==1) next=path;
                                else if (!next!.SequenceEqual(path)) throw new InvalidDataException("Unsent suffix changed choice");
                            }
                            exits[m][k]+=d.Changed;
                            if (m==0) control[k]=path;
                            else if (!path.SequenceEqual(control[k]))
                            {
                                if (k==1 && (later || suffixOnly || models[m] is {ChangesFirst:false} || waypoint && ids[m]>=2))
                                    throw new InvalidDataException("Unreported stop changed movement");
                                changes[m][k]++;
                            }
                            int t=0;
                            while (t<NoMarker.Length && path[t*2]!=c.Token[t] && path[t*2+1]!=c.Token[t]) t++;
                            if (TimedSearch(c,clock,true,null,length,coverage:policy)!=t)
                                throw new InvalidDataException("Blind decision changed with a marker");
                            if (t<NoMarker.Length) mask |= 1<<k;
                            scores[m][k]+=judge.Score(path,2,encounters:m==0 ? encounters?[k] : null);
                            // Reweight the same blind walk after decisions. The policy
                            // cannot access the marker type or the referee's classes.
                            if (strata!=null)
                                for (int h=0;h<4;h++)
                                    strata[m][k][h]+=judge.Score(path,2,broad:h>=2,moving:h%2==1);
                        }
                        if (m==0) baseMask=mask;
                        joint[m][mask<<2|baseMask]++;
                    }
                }
                for (int j=0;j<ids.Length;j++)
                    rows.Add(strata!=null
                        ? JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,id=ids[j],joint=joint[j],
                            expected=scores[j],changed=changes[j],strata=strata[j],encounters=j==0 ? encounters : null})
                        : departure || opening
                        ? JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,id=ids[j],joint=joint[j],
                            expected=scores[j],changed=changes[j],departures=exits[j]})
                        : JsonSerializer.Serialize(new {split,name,profile,n=cases.Length,id=ids[j],joint=joint[j],
                            expected=scores[j],changed=changes[j]}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
