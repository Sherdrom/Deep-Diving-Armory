// Appended only to the private projection. Pending records retain identifiers, never world objects.
internal static partial class PatrolBridge
{
    internal const string AuthorityKey="dda.patrol.intent_authority/1";

    private sealed partial class IntentRound
    {
        private sealed record Snapshot(int Id,int Frame,int? Task);
        private sealed record Attempt(int Id,int? Parent,int Actor,int Item,string Source,int? Seek)
        { internal bool Seen; }
        private sealed class Bank
        {
            internal int Count;
            internal int? InNative,InModule;
            internal readonly List<Snapshot> Waiting=new();
            internal int Last;
        }
        private sealed class Checks
        {
            internal string? Live;
            internal bool? Occupied,Current,Next,Interactable,Allowed,Installed;
            internal bool NoTask,CheckedLive,CheckedStatus;
        }
        private readonly Bank[] banks={new(),new()};
        private Bank BankFor(Character c)=>banks[c==recipient?0:1];
        private readonly Stack<Attempt> attempts=new();
        private readonly Action<string> reportAuthority;
        private readonly Func<int> jointCount;
        private int authCount,tryCount;
        private void Row(Character c,string kind,int? seek,object data)
        {
            var m=Owner(c).Mind;
            var t=m.Task;
            reportAuthority(JsonSerializer.Serialize(new {
                schema="intent-authority/1",game=episode,seat=Who(c),actor=(int)c.ID,frame,
                ordinal=checked(++authCount),kind,taskId=t?.Id,seq=t?.Seq,
                proposal=t==null ? null : m.Tools.Current?.Proposal,
                graphEvent=m.Event==0 ? (int?)null : m.Event,
                moduleOrdinal=moduleOrdinal==0 ? (int?)null : moduleOrdinal,seek,data
            },json));
        }

        private static object? Body(Character c)
        {
            if(c.Removed || c.IsDead || c.Submarine is not {} sub) return null;
            var p=c.WorldPosition-sub.WorldPosition;
            return new {hull=c.CurrentHull?.ID,x=p.X,y=p.Y,
                climbing=c.AnimController==null ? (bool?)null : c.IsClimbing,
                primary=c.SelectedItem?.ID,secondary=c.SelectedSecondaryItem?.ID,person=c.SelectedCharacter?.ID,
                canClimb=c.CharacterHealth==null || c.AnimController==null ? (bool?)null : c.CanClimb,
                handsDisabled=c.AnimController==null ? (bool?)null : c.BothHandsDisabled,
                inWater=c.AnimController?.InWater};
        }

        private static object? PathView(Character c,Item? subject,out bool? at,out bool? after)
        {
            at=after=null;
            if(c.Removed || c.IsDead || c.Submarine is not {} sub ||
               c.AIController is not HumanAIController ai ||
               ai.SteeringManager is not IndoorsSteeringManager sm || sm.CurrentPath is not {} p) return null;
            var a=p.CurrentNode; var b=p.NextNode;
            var end=p.Nodes.Count>0 ? p.Nodes[^1] : null;
            var origin=sub.WorldPosition;
            object? Node(WayPoint? w)
            {
                if(w==null) return null;
                var d=w.WorldPosition-origin;
                var i=w.Ladders?.Item;
                var v=i==null || i.Removed ? default : i.WorldPosition-origin;
                return new {id=w.ID,hull=w.CurrentHull?.ID,x=d.X,y=d.Y,inMap=InMap(w,sub),gap=w.ConnectedGap!=null,
                    ladder=i==null ? null : new {id=i.ID,x=i.Removed ? (float?)null : v.X,y=i.Removed ? (float?)null : v.Y,
                        sameSub=ReferenceEquals(i.Submarine,sub),removed=i.Removed,inventory=i.ParentInventory!=null,
                        positive=i.Removed ? (bool?)null : i.Condition>0}};
            }
            if(subject!=null && a?.Ladders?.Item is {} first) at=ReferenceEquals(first,subject);
            if(subject!=null && b?.Ladders?.Item is {} second) after=ReferenceEquals(second,subject);
            return new {count=p.Nodes.Count,unreachable=p.Unreachable,finished=p.Finished,current=Node(a),next=Node(b),
                lastHull=end?.CurrentHull?.ID,lastInMap=end==null ? (bool?)null : InMap(end,sub),
                here=a==null ? (bool?)null : ReferenceEquals(a.CurrentHull,c.CurrentHull),
                linked=a==null || b==null ? (bool?)null : a.linkedTo.Any(x=>ReferenceEquals(x,b)),
                same=a?.Ladders==null || b?.Ladders==null ? (bool?)null : ReferenceEquals(a.Ladders,b.Ladders)};
        }

        internal void BeforeNative(Character c,int goal)
        {
            var b=BankFor(c);
            Wire.Require(b.InNative==null && b.InModule==null,"nested steering callback");
            b.Last=checked(++b.Count);
            b.InNative=b.Last;
            b.Waiting.Add(new(b.Last,frame,Owner(c).Mind.Task?.Id));
            Row(c,"pre",b.Last,new {joint=jointCount(),goal,body=Body(c),path=PathView(c,null,out _,out _)});
        }
        internal void AfterNative(Character c,int goal)
        {
            var b=BankFor(c);
            Wire.Require(b.InNative==b.Last,"steering return");
            b.InNative=null;
            Row(c,"post",b.Last,new {joint=jointCount(),goal,body=Body(c),path=PathView(c,null,out _,out _)});
        }

        private void TryRow(Character c,Item item,Attempt a,bool? ran,bool? result)
        {
            var path=PathView(c,item,out var at,out var after);
            Row(c,ran==null ? "attempt":"return",a.Seek,new {joint=jointCount(),call=a.Id,parent=a.Parent,
                source=a.Source,item=a.Item,type=item.Prefab.Identifier.ToString(),current=at,next=after,
                body=Body(c),path,ran,result,seen=ran.HasValue ? (bool?)a.Seen : null});
        }
        internal void TryBegin(Character c,Item item)
        {
            var b=BankFor(c);
            int? parent=attempts.Count==0 ? null : attempts.Peek().Id;
            string source=parent!=null ? "nested" : b.InNative!=null ? "native" : b.InModule!=null ? "g2":"outside";
            var a=new Attempt(checked(++tryCount),parent,c.ID,item.ID,source,parent!=null ? null:b.InNative??b.InModule);
            attempts.Push(a);
            TryRow(c,item,a,null,null);
        }
        private void Seen(Character c,int id)
        {
            var a=attempts.Peek();
            Wire.Require(a.Item==id && a.Actor==c.ID && !a.Seen,"unexpected observer");
            a.Seen=true;
        }
        internal void TryEnd(Character c,Item item,bool ran,bool result)
        {
            var a=attempts.Pop();
            Wire.Require(a.Actor==c.ID && a.Item==item.ID,"interaction stack");
            TryRow(c,item,a,ran,ran ? result : null);
        }

        private static bool Tap(ref bool? field,bool answer) { field=answer;return answer; }
        private static string? TapLive(Checks t,string? value) { t.CheckedLive=true;return t.Live=value; }
        private void Gate(Character c,int goal,string? reason,Checks t)
        {
            var bank=BankFor(c);
            var tools=Owner(c).Mind.Tools;
            var f=tools.Current;
            var continuation=f==null ? null : new[]{f.X[9],f.Scene[15],f.Scene[6],f.Scene[7]};
            bool? occupied=t.Occupied,path=null,ladder=null,geometry=null,attempted=null;
            if(!c.Removed && !c.IsDead)
            {
                if(!occupied.HasValue && c.AnimController!=null && c.CharacterHealth!=null)
                    occupied=c.IsClimbing || !c.CanClimb || c.BothHandsDisabled || c.SelectedItem!=null ||
                        c.SelectedSecondaryItem!=null || c.SelectedCharacter!=null || c.AnimController.InWater;
                if(c.AIController is HumanAIController ai && ai.SteeringManager is IndoorsSteeringManager sm &&
                   sm.CurrentPath is {} p && p.CurrentNode is {} a && p.NextNode is {} b && c.Submarine is {} sub)
                {
                    path=p.Unreachable || p.Finished || p.Nodes.Count<2 || p.Nodes[^1].CurrentHull?.ID!=goal ||
                        !InMap(a,sub) || !InMap(b,sub) || !InMap(p.Nodes[^1],sub) ||
                        !ReferenceEquals(a.CurrentHull,c.CurrentHull) || !a.linkedTo.Any(x=>ReferenceEquals(x,b)) ||
                        a.ConnectedGap!=null || b.ConnectedGap!=null;
                    var i=a.Ladders?.Item;
                    if(i==null || !ReferenceEquals(a.Ladders,b.Ladders) || i.Removed || !ReferenceEquals(i.Submarine,sub)
                       || i.ParentInventory!=null || !(i.Condition>0)) ladder=true;
                    else ladder=!(t.Current & t.Next);
                    if(i!=null) attempted=tools.Attempted.Contains(i.ID);
                    if(i!=null && !i.Removed)
                    {
                        double dy=(double)b.WorldPosition.Y-a.WorldPosition.Y;
                        geometry=Math.Abs((double)c.WorldPosition.X-i.WorldPosition.X)<=50 && Math.Abs(dy)>=50 &&
                            Math.Abs(a.WorldPosition.X-b.WorldPosition.X)<=20 && Math.Abs(a.WorldPosition.Y-c.WorldPosition.Y)<=100 &&
                            (b.WorldPosition.Y-c.WorldPosition.Y)*Math.Sign(dy)>0;
                    }
                }
                else path=true;
            }
            Row(c,"gate",bank.Last,new {joint=jointCount(),goal,module=moduleOrdinal,reason,eligible=reason==null,
                flags=new {no_task=t.NoTask,live=t.CheckedLive ? t.Live!=null : (bool?)null,
                    no_continuation=f==null ? (bool?)null : f.X[9]!=1 || f.Scene[15]!=1 || f.Scene[6]!=1 || f.Scene[7]!=0,
                    native_attempt=tools.LastInteraction==frame,occupied,path,ladder,spent=attempted,
                    range=!(geometry & t.Interactable & t.Allowed),
                    status=t.CheckedStatus ? reason=="missing_status" : (bool?)null,observer=!t.Installed},
                raw=new {continuation,lastInteraction=tools.LastInteraction<0 ? (int?)null : tools.LastInteraction,
                    attempted,geometry,live=t.Live,currentMatch=t.Current,nextMatch=t.Next,
                    interactable=t.Interactable,canInteract=t.Allowed,observer=t.Installed}});
        }

        private void Motion(int tick)
        {
            Wire.Require(frame==tick,"motion clock");
            foreach(var c in seats.Keys) FinishSamples(c,null);
        }
        private void FinishSamples(Character c,string? ending)
        {
            var waiting=BankFor(c).Waiting;
            for(int i=0;i<waiting.Count;)
            {
                var a=waiting[i];
                if(ending==null && frame==a.Frame) { i++; continue; }
                var reason=c.Removed ? "removed" : c.IsDead ? "dead" :
                    ending=="episode_end" ? "round_end" : ending=="record_lost" ? "lost" :
                    ending!=null || Owner(c).Mind.Task?.Id!=a.Task ? "task_end" : frame!=a.Frame+1 ? "gap" : null;
                var body=reason==null && ReferenceEquals(c.Submarine,Submarine.MainSub) ? Body(c) : null;
                if(body==null && reason==null) reason="unavailable";
                Row(c,"next",a.Id,new {joint=jointCount(),from=a.Frame,reason,body});
                waiting.RemoveAt(i);
            }
        }
        internal void EndAuthority(bool lost)
        {
            foreach(var c in seats.Keys) FinishSamples(c,lost?"record_lost":"episode_end");
            Wire.Require(attempts.Count==0 && banks.All(b=>b.InNative==null && b.InModule==null) &&
                AppDomain.CurrentDomain.GetData(AuthorityKey)==null,"authority incomplete");
        }
    }
}
