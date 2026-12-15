// The action executor owns cross-room tickets. A mission may continue after its ticket
// closes on entry. The point lease and the native deadline remain authoritative.
internal static partial class PatrolBridge
{
    private sealed partial class IntentRound
    {
        private bool DecideGraph(Character c,Request r)
        {
            var plan = r.Plan ?? throw new InvalidOperationException("cache without graph");
            r.Eligible = true;
            r.Reason = plan.Keep ? "graph_keep" : "graph_replace";
            r.Applied = r.Suggested = !plan.Keep;
            return r.Applied;
        }

        private void CheckGraphIndex(Request r,int index)
        {
            if (graph?.Active==true)
                Wire.Require(r.Plan is { Bound:true, Keep:false } plan && plan.Index==index,
                    "graph rank response");
        }

        private void CommitGraph(Character c,Request r,int? goal)
        {
            if (graph==null) return;
            var p=Owner(c);
            var m=p.Mind;
            var before=m.Task;
            if (r.Plan is not { } plan)
            {
                Wire.Require(r.Branch=="no_room" && goal==null && r.New==null,"missing graph plan");
                EndGraph(c,"no_room");
                return;
            }
            bool ranked=r.New!=null;
            Wire.Require(!graph.Active || (plan.Bound==ranked && plan.Keep!=ranked && goal==plan.Goal),
                         "graph return mismatch");
            m.Hidden=plan.Hidden;
            m.LastTime=plan.Now;
            m.Signal=null;
            if (goal==null)
            {
                EndGraph(c,"empty");
                Log(c,"empty",new {proposal=plan.Event,ranked},r.Key.Call);
                return;
            }
            int i=Array.IndexOf(plan.Ids,goal.Value);
            Wire.Require(i>=0,"unknown task room");
            if (!ranked)
            {
                if (before!=null && before.Goal==goal && before.Seq==p.Seq)
                {
                    m.Task=before with {Gap=plan.Gaps[i],Deadline=plan.Deadline};
                    m.LastGap=plan.Gaps[i]; m.GapPoint=before.Point;
                    Log(c,"keep",new {proposal=plan.Event,task=m.Task,deadline=plan.Deadline},r.Key.Call);
                    return;
                }
                // A legacy cache can be resumed without ranking. It receives its real seq only
                // in Opened, after the return. It must not borrow the retired identity.
                Wire.Require(!graph.Active,"inactive graph keep");
                Log(c,"legacy_cache",new {proposal=plan.Event,goal,deadline=plan.Deadline},r.Key.Call);
                return;
            }

            string reason = r.Branch=="expired" ? "expired" :
                r.Branch=="arrived" ? "entered" : before?.Goal==goal ? "retry" : "reassigned";
            EndGraph(c,reason);
            var aim=p.Aim;
            int point=aim?.Id ?? plan.Defaults[i];
            double gap=aim!=null && aim.Target.TryGetTarget(out var wp) ? Gap(c,wp) : plan.Gaps[i];
            m.Task=new Mission(++m.Count,p.Seq,graph.Active ? plan.Kind : "parent",goal.Value,
                               plan.Defaults[i],point,frame,plan.Now,plan.Now+6,gap,"requested",
                               r.New!.Binding,plan.Now+6);
            m.GapPoint=point; m.LastGap=gap;
            Log(c,"commit",new {proposal=plan.Event,before,task=m.Task,binding=r.New!.Binding,
                                 source=graph.Active ? "graph" : "parent"},r.Key.Call);
        }

        internal void GraphSeek(Character c,int seq,int goal,bool final,bool sent)
        {
            if (graph==null) return;
            var p=Owner(c);
            if (p.Mind.Task is not { } t || p.Resumed)
            {
                // The parent allows unranked resumption, or one last steering callback after
                // reaching a point. Record this separately, never fabricate a graph decision.
                Log(c,"unbound_seek",new {seq,goal,final,sent,resumed=p.Resumed});
                return;
            }
            Wire.Require(t.Seq==seq && t.Goal==goal, "graph seek identity");
            if (sent) p.Mind.Task=t with {Phase=final ? "final" : "transit"};
            Log(c,"seek",new {goal,point=t.Point,final,sent,phase=p.Mind.Task!.Phase});
        }

        internal void GraphReceipt(Character c,ActionResult? previous)
        {
            if (graph==null) return;
            var r=Current(c);
            Wire.Require(previous==null || previous.Episode==episode && previous.Actor==r.Key.Seat &&
                         previous.End<=frame && previous.Seq==seats[c].Count,"graph receipt");
            Owner(c).Mind.Delivered=previous?.Seq;
            Log(c,"feedback",new {previous,proposal=r.Plan?.Event},r.Key.Call);
        }

        internal bool CanSeek(Character c,ActionExecutor ex,int goal)
        {
            var p=Owner(c);
            if (!Busy(c) && p.Mind.Task is { } t && t.Goal==goal && t.Seq==p.Seq &&
                (p.Aim==null || Resolve(c)!=null) &&
                (ex.Active==t.Seq && ex.Target==goal && c.CurrentHull?.ID!=goal ||
                 ex.Active==0 && c.CurrentHull is { } h && h.ID==goal && OnFinalLeg(c,h))) return true;
            Log(c,"unbound_seek",new {seq=ex.Active,goal,final=false,sent=false,resumed=p.Resumed});
            return false;
        }

        private void GraphPoint(Character c,Lease lease,string reason)
        {
            if (graph==null || Owner(c).Mind.Task is not { } t || lease.Seq!=t.Seq) return;
            Log(c,"point_end",new {id=lease.Id,reason});
            if (reason=="invalid")
            {
                if (graph.Active) { EndGraph(c,"invalid"); return; }
                var m=Owner(c).Mind;
                m.Task=t with {Point=t.Original};
                m.GapPoint=null;
            }
            else if (reason is "reached" or "left" or "timeout" or "unissued" or "inactive")
                EndGraph(c,reason=="inactive" ? Retired(c) : reason);
        }

        internal void EndGraph(Character c,string reason)
        {
            if (graph==null) return;
            var m=Owner(c).Mind;
            if (m.Task is { } t)
            {
                Log(c,"end",new {task=t,reason});
                m.Task=null;
                m.GapPoint=null;
            }
        }

        private static string Retired(Character c) => c.Removed ? "removed" :
            c.IsDead || Ended113(c) ? "dead" : "incapacitated";

        internal void GraphLife(Character c)
        {
            if (graph==null) return;
            var p=Owner(c);
            if (p.Dead || c.IsDead || c.Removed || c.IsIncapacitated || Ended113(c))
            {
                EndGraph(c,Retired(c));
                if (p.Dead || c.IsDead || c.Removed || Ended113(c)) Array.Clear(p.Mind.Hidden);
                p.Mind.Signal=null;
            }
            else if (p.Mind.Task is { } t && c.CurrentHull?.ID==t.Goal)
            {
                if (p.Aim==null) EndGraph(c,"entered");
                else if (t.Phase!="final")
                {
                    p.Mind.Task=t with {Phase="final"};
                    Log(c,"enter_room",new {task=p.Mind.Task});
                }
            }
        }

        internal void CloseGraph(bool lost)
        {
            var app=AppDomain.CurrentDomain;
            var stale=app.GetData(GraphKey);
            app.SetData(GraphKey,null);
            Wire.Require(stale==null,"unexpected graph rebind");
            if (graph==null) return;
            foreach (var c in seats.Keys) EndGraph(c,lost ? "record_lost" : "episode_end");
        }
    }
}
