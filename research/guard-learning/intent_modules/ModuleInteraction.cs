// Passive attempt observer. Never skips, replaces or edits a native call or its return value.
internal static partial class PatrolBridge
{
    [HarmonyPatch(typeof(Item),nameof(Item.TryInteract))]
    private static class InteractionObserver
    {
        private static void Prefix(Item __instance,Character __0)
        {
            if (__0!=null && GraphActing(__0) && LiveIntent.Enabled(3))
                LiveIntent.SawInteraction(__0,__instance.ID);
        }

        internal static bool Installed()
        {
            var original=typeof(Item).GetMethod(nameof(Item.TryInteract),
                new[]{typeof(Character),typeof(bool),typeof(bool),typeof(bool)});
            return original!=null && HarmonyLib.Harmony.GetPatchInfo(original)?.Prefixes
                .Any(p=>p.PatchMethod.DeclaringType==typeof(InteractionObserver) &&
                        p.PatchMethod.Name==nameof(Prefix))==true;
        }
    }

    private sealed partial class IntentRound
    {
        internal void SawInteraction(Character c,int id)
        {
            var m=Owner(c).Mind;
            m.Tools.LastInteraction=frame;
            if (m.Task!=null) m.Tools.Attempted.Add(id);
        }

        // Runs AFTER an acknowledged cross-room native steering callback. If the native AI
        // already tried to interact (even unsuccessfully), there is no second attempt.
        internal void LadderOpportunity(Character c,int seq,int goal)
        {
            if (!Enabled(3)) return;
            var mind=Owner(c).Mind;
            var tools=mind.Tools;
            var task=mind.Task;
            void Skip(string reason) => RecordModule(c,3,"skip",new {reason,goal});
            if (task==null || task.Seq!=seq) { Skip("no_task"); return; }
            if (Live(c,goal,GameMain.GameSession?.RoundDuration ?? double.NaN,task.Deadline,true) is string why)
            { Skip(why); return; }
            var f=tools.Current!;
            if (f.X[9]!=1 || f.Scene[15]!=1 || f.Scene[6]!=1 || f.Scene[7]!=0)
            { Skip("no_continuation"); return; }
            if (tools.LastInteraction==frame) { Skip("native_attempt"); return; }
            if (c.IsClimbing || !c.CanClimb || c.BothHandsDisabled || c.SelectedItem!=null ||
                c.SelectedSecondaryItem!=null || c.SelectedCharacter!=null ||
                c.AnimController==null || c.AnimController.InWater)
            { Skip("occupied"); return; }
            if (c.AIController is not HumanAIController ai ||
                ai.SteeringManager is not IndoorsSteeringManager steering ||
                steering.CurrentPath is not {Unreachable:false,Finished:false} path ||
                path.CurrentNode is not { } a || path.NextNode is not { } b ||
                path.Nodes.Count<2 || path.Nodes[^1].CurrentHull?.ID!=goal ||
                c.Submarine is not { } sub || !InMap(a,sub) || !InMap(b,sub) ||
                !InMap(path.Nodes[^1],sub) || !ReferenceEquals(a.CurrentHull,c.CurrentHull) ||
                !a.linkedTo.Any(n=>ReferenceEquals(n,b)) ||
                a.ConnectedGap!=null || b.ConnectedGap!=null)
            { Skip("path"); return; }
            if (a.Ladders is not { } ladder || !ReferenceEquals(ladder,b.Ladders) ||
                ladder.Item is not {Removed:false} item || !ReferenceEquals(item.Submarine,sub) ||
                item.ParentInventory!=null || !(item.Condition>0) ||
                !ReferenceEquals(steering.GetCurrentLadder(),ladder) ||
                !ReferenceEquals(steering.GetNextLadder(),ladder))
            { Skip("ladder"); return; }
            int id=item.ID;
            if (tools.Attempted.Contains(id)) { Skip("spent"); return; }
            double actorX=c.WorldPosition.X,itemX=item.WorldPosition.X;
            double fromY=a.WorldPosition.Y,toY=b.WorldPosition.Y;
            double dx=Math.Abs(actorX-itemX), dy=toY-fromY;
            if (!(dx<=50 && Math.Abs(dy)>=50 && Math.Abs(a.WorldPosition.X-b.WorldPosition.X)<=20 &&
                  Math.Abs(a.WorldPosition.Y-c.WorldPosition.Y)<=100 &&
                  (b.WorldPosition.Y-c.WorldPosition.Y)*Math.Sign(dy)>0) ||
                !item.IsInteractable(c) || !c.CanInteractWith(item,checkLinked:false))
            { Skip("range"); return; }
            var health=Health(c,out var status);
            if (health==null) { Skip("missing_status"); return; }
            if (!InteractionObserver.Installed()) { Skip("no_observer"); return; }
            double progress=f.Scene[4]==1 ? f.Scene[5] : 0;
            var local=new[]{health[0],health[1],health[2],health[3],Math.Min(dx/200,1),
                Math.Min(Math.Abs(dy)/400,1),dy>0 ? 1d : 0,progress};
            double score=Score(3,f,local);
            bool requested=score>0, apply=requested && Acting(3);
            int request=RecordModule(c,3,"ladder",new {goal,ladder=id,from=a.ID,to=b.ID,
                actorX,itemX,fromY,toY,dx,dy,status,local,score,requested,apply});
            if (!apply) return;
            Wire.Require(tools.Attempted.Add(id),"duplicate ladder");
            bool accepted=item.TryInteract(c,forceSelectKey:true);
            Wire.Require(tools.LastInteraction==frame,"missing interaction observer");
            int result=RecordModule(c,3,"result",new {request,ladder=id,accepted});
            tools.Climb=Measure(c,result,f.Proposal,id);
        }
    }
}
