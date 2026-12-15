// Injected only into the synthetic fixture loop.
if (layout.StartsWith("pause_"))
{
    var actor = actors[0];
    int stopAt = layout switch { "pause_deadline" => 350, "pause_renew" => 78, _ => 20 };
    int next = stopAt + (layout switch { "pause_edge" => 60, "pause_late" => 61, _ => 16 });
    if (tick==1)
    {
        foreach (var a in actors) a.AIController = new HumanAIController();
        Choose(0);
        if (layout=="pause_duo") Choose(1);
    }
    if (tick==61 && layout=="pause_renew") Choose(0);
    if (tick==10 && layout=="pause_badpath") actor.AIController!.Path = new(true,false);
    if (tick==11 && layout=="pause_badpath") actor.AIController!.Path = new(false,false);
    if (tick==stopAt)
    {
        if (layout=="pause_unknown") actor.AIController!.Path=null;
        if (layout=="pause_moved") actor.CurrentHull=rooms[5];
    }
    if (tick==stopAt || (layout=="pause_twice" && tick==52))
    {
        bool urgent=layout=="pause_emergency";
        var change=layout=="pause_other" ? GuardAction.Guard : GuardAction.Listen;
        PatrolBridge.Observe(actor);
        PatrolBridge.Successor(actor,change,urgent);
        PatrolBridge.Yield(actor,urgent ? "safety" : layout=="pause_contact" ? "contact" : "policy_change");
        routes[0].Broadcast(false,tick/60d);
        if (layout=="pause_duo")
        {
            PatrolBridge.Observe(actors[1]);
            PatrolBridge.Successor(actors[1],GuardAction.Listen,false);
            PatrolBridge.Yield(actors[1],"policy_change");
            routes[1].Broadcast(false,tick/60d);
        }
    }
    if (tick==stopAt+2)
    {
        if (layout=="pause_disturbed") PatrolBridge.Context(actor,CueKind.None,true,GuardAction.Listen,false);
        if (layout=="pause_replaced") PatrolBridge.Successor(actor,GuardAction.Guard,false);
        if (layout=="pause_leave") actor.CurrentHull=rooms[5];
        if (layout=="pause_stun") actor.IsIncapacitated=true;
    }
    if (tick==stopAt+3)
    {
        actor.IsIncapacitated=false;
        actor.CurrentHull=rooms[0];
    }
    if (tick==next || tick==next+1 || (tick==68 && layout=="pause_twice"))
    {
        Choose(0);
        if (layout=="pause_duo") Choose(1);
    }
}
