// This planner only sees a hull graph, elapsed time, visited rooms and delivered messages.
// Timing is integrated over the same empirical mixture for every actor and condition.
internal sealed class ArrivalForecast
{
    internal const int Horizon = 9;
    internal readonly double[,] Arrive = new double[ItineraryMap.Steps, Horizon+1];
    internal readonly double[,] Dwell = new double[ItineraryMap.Steps, Horizon+1];
    internal double By(int leg, int deadline)
    {
        double p = 0;
        for (int t=1; t<=deadline; t++) p += Arrive[leg,t];
        return Math.Min(p,1);
    }

    internal ArrivalForecast(params (int duration, bool moved)[][] histories)
    {
        if (histories.Length == 0 || histories.Any(h => h.Length == 0 || h.Any(m => m.duration < 1)))
            throw new ArgumentException("Missing or invalid arrival times.");
        foreach (var history in histories)
        {
            var mass = new double[ItineraryMap.Steps+2, Horizon+1];
            mass[0,0] = 1;
            for (int t=0; t<Horizon; t++)
                for (int k=0; k<=ItineraryMap.Steps; k++)
                    foreach (var (duration,moved) in history)
                        if (t+duration <= Horizon)
                            mass[k+(moved ? 1 : 0),t+duration] += mass[k,t]/history.Length;

            // mass includes unsuccessful attempts. Count only actual entries as arrivals.
            for (int k=1; k<=ItineraryMap.Steps; k++)
            {
                double present = 0;
                for (int t=1; t<=Horizon; t++)
                {
                    double enter = 0, leave = 0;
                    foreach (var (duration,moved) in history)
                        if (moved && duration <= t)
                        {
                            enter += mass[k-1,t-duration]/history.Length;
                            leave += mass[k,t-duration]/history.Length;
                        }
                    present += enter - leave;
                    Arrive[k-1,t] += enter/histories.Length;
                    Dwell[k-1,t] += Math.Max(0,present-enter)/histories.Length;
                }
            }
        }
    }
}

internal sealed record CoverageWeights(double Mobile, double Mobility, double Distant,
    double Reserve, double Diversity);
internal enum CoverageMode { Normal, FirstById, RoomOnly, Static, EqualTime, Confirmed, Conflict, Fresh, PersonalFresh, Unvisited }
internal enum RepeatRule { Latest, FirstOnly, OriginalAge, RequireRepeat }
internal enum ReplanWindow { Original, Missed, Repeated, Either, AfterReport }

internal enum ReportVisit { AsReported, DeferMark, HalfCredit, Wait, Unexpected }

internal sealed record OpeningForecast(double Hold, double LaterPlan, bool UseOwnPlan=false, bool InferPeer=false,
                                       double ResponseShare=0);

internal sealed record CoverageSetup(CoverageWeights Weights, ArrivalForecast Forecast,
    CoverageMode Mode = CoverageMode.Normal, int Window = 0, BlindPlan? History = null,
    ArrivalOrder? Order = null, bool Recheck = false, bool Retry = false, bool WaitHistory = false,
    bool Deadline = false, RepeatRule Repeat = RepeatRule.Latest, ArrivalOrder? RepeatedOrder = null,
    double Perimeter = 0, double Keep = 0, ContinuationCounts? Measures = null, bool KeepUnvisited = false, bool CheckTail = false,
    ReceiptOrder? Receipts = null, bool StartHead = false, bool SplitExit = false, int MinSpace = 0,
    ReplanWindow WindowRule = ReplanWindow.Original, ReportVisit VisitRule = ReportVisit.AsReported,
    WaypointOrder? Waypoints = null, int WaypointVariant = 0,
    FirstMeeting? Meetings = null, int MeetingVariant = 0, int MovingCredit = 0,
    int SharedPassage = 0, PairForecast? Joint = null, int JointRule = 0, bool ProjectHead = false,
    OpeningForecast? Opening = null);

internal sealed class ContinuationCounts
{
    public int Opportunities, Kept, Revised;
}

// One three-bit digit per observation after the initial room. Zero denotes
// staying. A prefix encodes the start unambiguously even with leading stays.
internal sealed class BlindPlan
{
    private readonly Dictionary<ulong,int> exits = new();
    internal static ulong Start(int room) => (ulong)(256+room);
    internal void Add(ulong key, int exit) => exits.Add(key,exit);
    internal int Exit(ulong key) => exits[key];
}

// Native replay compares two suggestions on one history and commits just one.
internal sealed class ProjectionAudit(bool project)
{
    internal readonly bool Project=project;
    internal bool KeepOnPosition;
    internal int Before, After;
}

internal sealed class CoveragePatrol
{
    private readonly int[][] links;
    private readonly ItineraryMap walks;
    private readonly CoverageSetup setup;
    private readonly int salt;
    private readonly ReceiptHistory? receipts;
    internal readonly PeerReader? Reader;
    private readonly int[,] distances;
    private readonly double[] fixedMass, moving, future, incoming, score, discount;
    private readonly double[]? meetingDiscount;
    // Temporary score for the first predicted approach to a room or any of its neighbors.
    private readonly double[]? perimeter;
    private readonly bool[]? nearHistory;
    private readonly bool[]? counted;
    private int time, received = -100, firstReceipt = -100, count;
    private int[] intent = [];
    private int[] lastChoice = [];
    internal bool SameFirst { get; private set; }
    private bool first = true;
    private readonly bool[]? visited;
    private ulong history;
    internal bool SkippedRoom { get; private set; }
    // A native actor can visit multiple rooms in a single history interval.
    internal void MissHistory() => SkippedRoom=true;
    internal ProjectionAudit? Audit { get; init; }
    private int previous = -1;
    private int peerFrom = -1;
    private int origin = -1, firstGoal = -1;
    internal bool Retried { get; private set; }
    private int peerRoom = -1, confirmed = -100;

    internal CoveragePatrol(int[][] links, ItineraryMap walks, int[,] distances, int start,
                            int salt, CoverageSetup setup)
    {
        this.links = links;
        this.distances = distances;
        if (setup.Receipts!=null) receipts=new ReceiptHistory();
        this.walks = walks;
        this.salt = salt;
        this.setup = setup;
        if (setup.Opening is {InferPeer:true})
            Reader=new(links,walks,distances,setup.Weights,setup.Forecast,setup.Order);
        int n = links.Length;
        if (setup.KeepUnvisited || setup.Mode is CoverageMode.Fresh or CoverageMode.PersonalFresh or CoverageMode.Unvisited)
            visited = new bool[n];
        fixedMass = new double[n];
        moving = new double[n];
        future = new double[n];
        incoming = new double[n];
        score = new double[n*ItineraryMap.Steps];
        if (setup.MeetingVariant!=0)
        {
            if (setup.MeetingVariant is <1 or >4 || setup.Meetings==null || setup.Order==null ||
                setup.Deadline || setup.WindowRule!=ReplanWindow.Original || setup.Perimeter!=0)
                throw new InvalidDataException("Incompatible first meeting setup");
            meetingDiscount=new double[score.Length];
        }
        discount = new double[n];
        if (setup.Perimeter>0)
        {
            perimeter = new double[score.Length];
            nearHistory = new bool[n];
            counted = new bool[n];
        }
        double fraction = setup.Mode == CoverageMode.Static ? 0 : setup.Weights.Mobile;
        for (int i=0; i<n; i++)
        {
            int hops = distances[start,i];
            // The production distance table stops at six edges. A zero may also mean far away.
            if (i == start) continue;
            double prior = hops is >= 1 and <= 4 ? 1 : setup.Weights.Distant;
            moving[i] = prior*fraction;
            fixedMass[i] = prior*(1-fraction);
        }
    }

    private void Diffuse(double[] values)
    {
        Array.Clear(incoming);
        double p = setup.Weights.Mobility;
        for (int i=0; i<links.Length; i++)
        {
            if (values[i] == 0 || links[i].Length == 0) continue;
            double share = p*values[i]/links[i].Length;
            foreach (int next in links[i]) incoming[next] += share;
        }
        for (int i=0; i<links.Length; i++)
            values[i] = (1-p)*values[i] + incoming[i];
    }

    private void Advance(int step)
    {
        if (step < time) throw new InvalidOperationException("Out-of-order report");
        while (time < step)
        {
            Diffuse(moving);
            time++;
        }
    }

    internal void Visit(int room, int step)
    {
        Advance(step);
        if (setup.History != null && !SkippedRoom)
        {
            int edge=previous<0 || room==previous ? 0 : 1+Array.IndexOf(links[previous],room);
            // Missing intermediate rooms cannot be encoded as a stay.
            SkippedRoom=previous>=0 && room!=previous && edge==0;
            history = previous < 0 ? BlindPlan.Start(room)
                : (history<<3) | (uint)edge;
            previous = room;
        }
        if (visited != null) visited[room] = true;
        fixedMass[room] = moving[room] = 0;
        RecordNeighborhood(room);
    }

    // Adjacent reports can show a change of room, never how long the peer stayed.
    // Only the previously delivered head is available before the new plan is stored.
    internal (bool mark,double remaining) VisitCredit(int room,int step)
    {
        if (step!=received+1 || peerRoom==room) return (true,.05);
        return setup.VisitRule switch
        {
            ReportVisit.AsReported => (true,.05),
            ReportVisit.DeferMark => (false,.05),
            ReportVisit.HalfCredit => (false,.525),
            ReportVisit.Wait => (false,1),
            ReportVisit.Unexpected when count>0 && room!=intent[0] => (false,1),
            ReportVisit.Unexpected => (true,.05),
            _ => throw new InvalidDataException("Unknown reported visit rule")
        };
    }

    internal void Receive(int room, int[] plan, int length, int step)
    {
        Advance(step);
        if (Reader!=null)
        {
            if (length is <0 or >1 || plan.Length!=length)
                throw new InvalidDataException("At most one delivered stop may reach the estimator");
            Reader.Heard(room,length==0 ? null : plan[0],step);
        }
        // A position report discounts a visit. An announced route only reserves future time.
        RecordNeighborhood(room);
        var credit=VisitCredit(room,step);
        if (setup.KeepUnvisited && credit.mark) visited![room]=true;
        fixedMass[room] *= credit.remaining;
        moving[room] *= credit.remaining;
        if (setup.Mode == CoverageMode.Confirmed)
        {
            if (peerRoom != room)
                confirmed = count>0 && intent[0]==room && step-received<=2 ? step : -100;
            else if (count==0 || length==0 || plan.Length==0 || intent[0]!=plan[0]) confirmed = -100;
        }
        int visible = setup.Mode == CoverageMode.RoomOnly ? 0 : Math.Min(length, plan.Length);
        if (visible>0) receipts?.Add(step,room,plan[0]);
        SameFirst = step==received+1 && room==peerRoom && visible>0 && count>0 && intent[0]==plan[0];
        // Only the received prefix participates. A missed poll or a changed suffix
        // starts a new run, and the first stop always uses the latest timestamp.
        if (step != received+1 || room != peerRoom || !intent.AsSpan().SequenceEqual(plan.AsSpan(0,visible)))
            firstReceipt = step;
        if (setup.Waypoints!=null)
        {
            if (step!=received+1) peerFrom=-1;
            else if (room!=peerRoom) peerFrom=peerRoom;
        }
        peerRoom = room;
        received = step;
        count = visible;
        intent = plan[..count];
    }

    private void RecordNeighborhood(int room)
    {
        if (nearHistory==null) return;
        nearHistory[room] = true;
        foreach (int k in links[room]) nearHistory[k] = true;
    }

    private void PreparePerimeter(int step,int age,ArrivalOrder order,int available)
    {
        score.CopyTo(perimeter!,0);
        nearHistory!.CopyTo(counted!,0);
        for (int j=0;j<available;j++)
        {
            void Reserve(int room)
            {
                if (counted![room]) return;
                counted[room] = true;
                for (int k=0;k<ItineraryMap.Steps;k++)
                    perimeter![k*links.Length+room] *= 1-order.Overlap(step,age,k,j);
            }
            Reserve(intent[j]);
            foreach (int next in links[intent[j]]) Reserve(next);
        }
    }

    private double Potential(int[] path)
    {
        nearHistory!.CopyTo(counted!,0);
        double total = 0;
        for (int k=0;k<path.Length;k++)
        {
            void Add(int room)
            {
                if (counted![room]) return;
                counted[room] = true;
                total += perimeter![k*links.Length+room];
            }
            Add(path[k]);
            foreach (int next in links[path[k]]) Add(next);
        }
        return total;
    }

    internal int TailAge(int step) => setup.Repeat switch
    {
        RepeatRule.FirstOnly when firstReceipt<received => int.MaxValue,
        RepeatRule.RequireRepeat when firstReceipt==received => int.MaxValue,
        RepeatRule.OriginalAge => step-firstReceipt,
        _ => step-received
    };

    // Apply the original reservation to the stationary component. Only a
    // delivered suffix can restore any of the moving component.
    internal static double RestoreMoving(int rule,int peer,double value,double stationary,double overlap)
    {
        if (rule is <1 or >4) throw new InvalidDataException("Unknown mobile reservation");
        if (peer<(rule<=2 ? 1 : 2)) return 0;
        return Math.Max(0,value-stationary)*overlap*(rule%2==1 ? 1 : .5);
    }

    internal static double PassageCredit(int rule,bool same,bool[] visited,int[] path,
                                         ReadOnlySpan<int> report,double reserved)
    {
        if (rule is <1 or >4) throw new InvalidDataException("Unknown passage rule");
        if (report.Length<2 || (rule<=2 && !same) || path[0]!=report[0] ||
            visited[path[0]] || visited[path[1]] || report[1..].Contains(path[1])) return 0;
        return rule%2==1 ? .5*reserved : reserved;
    }

    internal bool SameOpening(int room, int goal) =>
        received == 0 && peerRoom == room && count > 0 && intent[0] == goal;

    // Distinct rooms reachable from this exit in two more moves, without
    // going through the shared origin. Both sides can include the same loop.
    internal static int Beyond(int[][] graph,int origin,int exit)
    {
        var seen=new HashSet<int> {origin,exit};
        foreach (int first in graph[exit])
        {
            if (first==origin) continue;
            seen.Add(first);
            foreach (int second in graph[first]) seen.Add(second);
        }
        return seen.Count-1;
    }

    internal int[] Reconsider(int here,int goal)
    {
        if (!SameOpening(here,goal)) throw new InvalidOperationException("No initial conflict");
        var original=lastChoice;
        var proposed=Plan(here,0,prefix:setup.StartHead ? 1 : ItineraryMap.Steps,
                          avoid:setup.SplitExit && links[here].Length>1 ? goal : -1);
        if (setup.MinSpace==0) return proposed;
        if (original.Length==0 || original[0]!=goal)
            throw new InvalidDataException("Original plan unavailable");
        if (6*Beyond(links,here,proposed[0]) < setup.MinSpace*Beyond(links,here,goal))
            lastChoice=original;
        return lastChoice;
    }

    private double Personal(int here, int exit)
    {
        uint sample = unchecked((uint)(salt + 104729*here + 179425453*exit));
        sample = unchecked((sample ^ (sample >> 16))*0x7feb352du);
        sample = unchecked((sample ^ (sample >> 15))*0x846ca68bu);
        return (sample ^ (sample >> 16)) / 4294967296.0;
    }

    internal bool HasCurrentPlan(int step) => count>0 && step>=received && step-received<=2;

    // Read only the previous personal choice and the prefix already delivered.
    // Neither failing to leave nor a repeated message identifies a movement outcome.
    internal bool LimitWindow(int here,int step)
    {
        if (received<0 || step==0) return false;
        bool missed=lastChoice.Length>0 && lastChoice[0]!=here;
        bool repeated=SameFirst && HasCurrentPlan(step);
        return setup.WindowRule switch
        {
            ReplanWindow.Original => false,
            ReplanWindow.Missed => missed,
            ReplanWindow.Repeated => repeated,
            ReplanWindow.Either => missed || repeated,
            ReplanWindow.AfterReport => true,
            _ => throw new InvalidDataException("Unknown planning window")
        };
    }

    internal int[] Plan(int here, int step, bool previewNextOnly=false, bool conflictOnce=false,
                        ArrivalOrder? previewOrder=null, int prefix=ItineraryMap.Steps, int avoid=-1,
                        int announcedExit=-1, int[]? singleReport=null)
    {
        Advance(step);
        bool byId = first && setup.Mode == CoverageMode.FirstById;
        int required = byId ? links[here][0] : announcedExit;
        bool personal = setup.Mode is CoverageMode.Conflict or CoverageMode.Fresh or CoverageMode.PersonalFresh;
        if (!byId && setup.History != null && !SkippedRoom && (received < 0 || personal || conflictOnce)
            && step < ArrivalForecast.Horizon && links[here].Length>1)
        {
            int preferred = setup.History.Exit(history);
            int stops = previewNextOnly ? Math.Min(1,count) : count;
            bool free = step-received > 2 || (peerRoom != preferred && Array.IndexOf(intent,preferred,0,stops)<0);
            if (received < 0 || (visited?[preferred] != true && (free || setup.Mode==CoverageMode.PersonalFresh)))
                required = preferred;
        }
        bool unvisitedOnly = setup.Mode==CoverageMode.Unvisited && received>=0 && links[here].Any(exit=>!visited![exit]);
        if (!previewNextOnly && previewOrder==null) first = false;
        int n = links.Length;
        var timing = setup.Forecast;
        var w = setup.Weights;
        Array.Clear(score);
        moving.CopyTo(future, 0);
        Array.Fill(discount, 1.0);
        int age = step-received;
        bool meeting=meetingDiscount!=null && received>=0;
        if (meeting) Array.Fill(meetingDiscount!,1);
        // In the opening experiment both receivers generate identical alternatives
        // from the head. Only the paired estimate can consult a delivered suffix.
        var opening=setup.Opening;
        bool nextOnly = previewNextOnly || opening!=null || (setup.Mode==CoverageMode.Confirmed && step-confirmed>2);
        if (age <= 2 && setup.Order == null)
            for (int i=0; i<(nextOnly ? Math.Min(1,count) : count); i++)
            {
                double p = i == 0 || setup.Window == 0 ? 1 : timing.By(i,setup.Window);
                discount[intent[i]] = Math.Min(discount[intent[i]], 1-p*w.Reserve/(1+.3*i+.5*age));
            }
        int horizon = ArrivalForecast.Horizon - (setup.Deadline || LimitWindow(here,step) ? step : 0);
        for (int t=1; t<=horizon; t++)
        {
            Diffuse(future);
            for (int k=0; k<ItineraryMap.Steps && k<t; k++)
            {
                double arrival = timing.Arrive[k,t], dwell = timing.Dwell[k,t];
                if (arrival == 0 && dwell == 0) continue;
                for (int i=0; i<n; i++)
                    score[k*n+i] += arrival*(fixedMass[i]+future[i]) + dwell*incoming[i];
            }
        }
        var order = previewOrder ?? (SameFirst ? setup.RepeatedOrder ?? setup.Order : setup.Order);
        double reserved=0;
        int reported=0;
        if (order != null && age <= 2)
        {
            int available = Math.Min(prefix,nextOnly ? Math.Min(1,count) : count);
            if (setup.SharedPassage!=0 && available>=2 && links[intent[0]].Length>1)
                reported=available;
            int fromStop=setup.WaypointVariant switch { 1=>0, 2 or 4=>1, 3=>2, _=>ItineraryMap.Steps };
            var adjusted=available>fromStop
                ? setup.Waypoints?.For(peerFrom,peerRoom,intent.AsSpan(0,available)) : null;
            if (perimeter!=null) PreparePerimeter(step,age,order,available);
            for (int j=0; j<available; j++)
            {
                int since = j==0 ? age : TailAge(step);
                if (since>2 || Array.IndexOf(intent,intent[j],0,j)>=0) continue;
                int key=receipts?.Key(j,distances[peerRoom,intent[j]]) ?? 0;
                for (int k=0; k<ItineraryMap.Steps; k++)
                {
                    double overlap=order.Overlap(step,since,k,j);
                    if (adjusted!=null && j>=fromStop)
                    {
                        double p=adjusted.Overlap(step,since,k,j);
                        overlap=setup.WaypointVariant==4 ? .5*(overlap+p) : p;
                    }
                    if (setup.Receipts!=null)
                        overlap=setup.Receipts.Overlap(key,step,since,k,overlap,fixedMass[intent[j]],score[k*n+intent[j]]);
                    int index=k*n+intent[j];
                    if (reported>1 && k==0 && j==0) reserved=score[index]*overlap;
                    double restore=setup.MovingCredit==0 || j==0 ? 0 : RestoreMoving(setup.MovingCredit,
                        j,score[index],fixedMass[intent[j]]*timing.By(k,horizon),overlap);
                    score[index]=score[index]*(1-overlap)+restore;
                    if (meeting) meetingDiscount![k*n+intent[j]]=1-overlap;
                }
            }
        }
        // On the first new choice, a fresh message can confirm that the
        // partner is elsewhere. The simulation's move category is unavailable.
        bool retry = setup.Retry && step>0 && origin==here && received>0 && age<=2 &&
            count>0 && peerRoom!=firstGoal && intent[0]!=firstGoal;
        // Only movement to our own first stop can activate the original second stop.
        // Keeping a plan is voluntary and independent of whether our peer heard it.
        bool arriving = (setup.Keep>0 || setup.Measures!=null) &&
            (HasCurrentPlan(step) || Audit is {KeepOnPosition:true} && age is >=0 and <=2) &&
            lastChoice.Length>=2 && here==lastChoice[0];
        int continuation = arriving ? lastChoice[1] : -1;
        int[] consistent = [];
        double consistentHigh = double.NegativeInfinity;
        double high = double.NegativeInfinity, retryHigh = double.NegativeInfinity;
        int[] best = [], repeat = [];
        bool compare=setup.JointRule>0 && !previewNextOnly && previewOrder==null &&
            (count==ItineraryMap.Steps || setup.ProjectHead && count==1 ||
                count==2 && opening is {ResponseShare:>0}) &&
            age<=2 && links[here].Length>1 && step<ArrivalForecast.Horizon;
        if (singleReport!=null && (!compare || count!=1 || singleReport.Length!=ItineraryMap.Steps
            || singleReport[0]!=intent[0] || opening==null || setup.JointRule!=6))
            throw new InvalidDataException("Wrong single-decision report");
        var alternates=compare && setup.JointRule>=3 ? new Dictionary<int,(double value,int[] path)>() : null;
        foreach (int[] path in walks.Walks[here])
        {
            if (path[0]==avoid || required >= 0 && path[0] != required) continue;
            if (unvisitedOnly && visited![path[0]]) continue;
            double sum = 0,adjustedSum=0;
            var weights=meeting ? setup.Meetings!.Weights(here,path) : null;
            for (int k=0; k<path.Length; k++)
            {
                int room = path[k];
                bool fresh=room!=here && Array.IndexOf(path,room,0,k)<0;
                if (fresh)
                    sum += score[n*k+room]*discount[room];
                if (weights!=null && (fresh || setup.MeetingVariant%2==0))
                {
                    double mass=fresh ? fixedMass[room]*timing.By(k,horizon) : 0;
                    for (int i=0;i<n;i++) mass+=moving[i]*weights[n*k+i];
                    adjustedSum+=mass*meetingDiscount![n*k+room];
                }
            }
            if (meeting) sum=setup.MeetingVariant<=2 ? adjustedSum : .5*(adjustedSum+sum);
            if (reserved>0)
                sum+=PassageCredit(setup.SharedPassage,here==peerRoom,visited!,path,
                                   intent.AsSpan(0,reported),reserved);
            if (perimeter!=null && order!=null && age<=2)
                sum += setup.Perimeter*(Potential(path)-sum);
            // Keep the per-actor preference stable when two routes are nearly tied.
            sum *= 1 + w.Diversity*(Personal(here,path[0])-.5);
            if (sum > high) { high = sum; best = path; }
            if (alternates!=null && (!alternates.TryGetValue(path[0],out var old) || sum>old.value))
                alternates[path[0]]=(sum,path);
            if (path[0]==continuation && sum>consistentHigh) { consistentHigh=sum; consistent=path; }
            if (retry && path[0]==firstGoal && sum>retryHigh) { retryHigh = sum; repeat = path; }
        }
        if (!previewNextOnly && previewOrder==null && setup.Retry)
        {
            origin = step==0 ? here : -1;
            if (step==0) firstGoal = best[0];
            if (retry && best[0]!=firstGoal) Retried = true;
        }
        var choice = retry ? repeat : best;
        bool revise = setup.Keep>0 && consistent.Length>0 && choice[0]!=continuation &&
                      (!setup.KeepUnvisited || !visited![continuation]) &&
                      consistentHigh>=high*(1-setup.Keep);
        if (revise) choice=consistent;
        var beforeProjection=choice;
        if (compare)
        {
            int[] shortPlan=count==1 || opening!=null ? choice : Plan(here,step,previewNextOnly:true);
            bool keep=setup.JointRule>=7 && continuation==choice[0] && !visited![continuation];
            if (!keep && (setup.JointRule>=5 || shortPlan[0]!=choice[0]))
            {
                int left=Math.Min(ArrivalForecast.Horizon-step,setup.JointRule%2==0 ? 4 : ArrivalForecast.Horizon);
                // Estimates affect only joint scoring, never the stored receipt or proposals.
                bool useOwn=opening is {UseOwnPlan:true} && step==0 && count==1 &&
                    lastChoice.Length==ItineraryMap.Steps && SameOpening(here,lastChoice[0]);
                var hypothesis=singleReport ?? (useOwn ? lastChoice : Reader?.Estimate);
                double tail=hypothesis!=null ? 1 : count==1 ? 0 : step==0 ? 1 : opening?.LaterPlan ?? 1;
                double hold=step==0 ? opening?.Hold ?? 0 : 0;
                bool feedback=opening is {ResponseShare:>0};
                var head=tail<1 || feedback ? Enumerable.Repeat(intent[0],ItineraryMap.Steps).ToArray() : null;
                int second=feedback ? (count>=2 ? intent[1] : hypothesis?[1] ?? -1) : -1;
                // One move by us can make the sender reconsider its second stop.
                // Use only the announced junction, our own visit memory and
                // alternative adjacent rooms. No future response is observed.
                int[][]? replies=second>=0 && !visited![second] && links[here].Contains(second)
                    ? links[intent[0]].Where(k=>k!=second && !visited[k])
                        .Select(k=>new[]{intent[0],k,k,k}).ToArray() : null;
                var waiting=hold>0 ? Enumerable.Repeat(peerRoom,ItineraryMap.Steps).ToArray() : null;
                double Score(int[] plan)
                {
                    double Value(int[] path) => setup.Joint!.Value(here,plan,peerRoom,path,age,left,fixedMass,moving);
                    if (feedback)
                    {
                        double normal=Value(head!);
                        if (plan[0]!=second || replies is not {Length:>0}) return normal;
                        return normal+opening!.ResponseShare*(replies.Average(Value)-normal);
                    }
                    double movingPeer=tail==0 ? Value(head!) : tail==1 ? Value(hypothesis ?? intent) :
                        tail*Value(intent)+(1-tail)*Value(head!);
                    return waiting==null ? movingPeer : movingPeer*(1-hold)+Value(waiting)*hold;
                }
                double value=Score(choice);
                void Consider(int[] path)
                {
                    if (ReferenceEquals(choice,path)) return;
                    double next=Score(path);
                    if (next>value+1e-10) { choice=path; value=next; }
                }
                Consider(shortPlan);
                if (alternates!=null)
                    foreach (var alternative in alternates.Values) Consider(alternative.path);
            }
        }
        if (Audit!=null && !previewNextOnly && previewOrder==null)
        {
            Audit.Before=beforeProjection[0];
            Audit.After=choice[0];
            if (!Audit.Project) choice=beforeProjection;
        }
        if (setup.CheckTail && count>2 && age<=2 && !previewNextOnly && previewOrder==null)
        {
            // Read the same personal history twice. Commit only one plan and never
            // substitute a different immediate exit in this comparison.
            var shortPlan=Plan(here,step,previewOrder:order ?? throw new InvalidOperationException(),prefix:2);
            if (shortPlan[0]==choice[0]) choice=shortPlan;
        }
        if (!previewNextOnly && previewOrder==null &&
            (setup.Keep>0 || setup.Measures!=null || setup.WindowRule!=ReplanWindow.Original))
        {
            if (arriving && step<ArrivalForecast.Horizon && setup.Measures is { } counts)
            {
                counts.Opportunities++;
                if (choice[0]==continuation) counts.Kept++;
                if (revise) counts.Revised++;
            }
            lastChoice = choice;
        }
        return choice;
    }
}
