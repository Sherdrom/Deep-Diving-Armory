#if !GRAPH_BCL || SERVER || CLIENT
#error Offline BCL exercise only
#endif
using System.IO;
using DDA.EnemyAI;
using static Resident;

static partial class Hand
{
    static void Setup(string name,Character[] crew,GuardDutyController[] duties,WayPoint[] points,WayPoint alt)
    {
        GuardSystem.Connected=false;
        foreach(var c in crew)
            GuardSystem.guards.Add(c,new Guard(duties[Array.IndexOf(crew,c)]));
        if (name is "radio" or "mute" or "room_only")
        {
            GuardSystem.Connected=name!="mute";
            foreach(var g in GuardSystem.guards) g.Value.Duty.Route!.Observe(g.Key.CurrentHull,0);
        }
        if (name=="room_only")
        {
            // Explicit prior visits and pre-existing reservations, before either new request.
            duties[1].Route!.Observe(points[1].CurrentHull,0);
            duties[1].Route!.Observe(points[0].CurrentHull,0);
            foreach (var duty in duties)
                duty.Route!.Receive(points[1].CurrentHull,points[1].CurrentHull,0);
        }
        if (name=="geometry") alt.Offset=new(-350,0);
        if (name=="single") alt.ConnectedGap=new object();
        if (name=="nolanding") alt.ConnectedGap=points[1].ConnectedGap=new object();
        if (name=="overflow")
        {
            for (int i=0;i<65;i++)
            {
                var w=new WayPoint(points[1].CurrentHull){ID=800+i,Offset=new(i,15)};
                w.linkedTo.Add(points[0]);
                points[0].linkedTo.Add(w);
                WayPoint.WayPointList.Add(w);
            }
        }
        if (name=="status") crew[0].CharacterHealth=null;
        HarmonyLib.Harmony.Observed=name!="ladder_nohook";
        if (!name.StartsWith("ladder")) return;
        var actor=crew[0];
        var sub=actor.Submarine;
        var item=new Item(sub) {WorldPosition=actor.WorldPosition,Accept=name!="ladder_failed",
                                Allowed=name!="ladder_denied"};
        if(name=="ladder_inventory") item.ParentInventory=new object();
        if(name=="ladder_removed") item.Removed=true;
        if(name=="ladder_drag") actor.SelectedCharacter=crew[1];
        if(name=="ladder_busy") actor.SelectedItem=item;
        if(name=="ladder_hands") actor.BothHandsDisabled=true;
        if(name=="ladder_water") actor.AnimController.InWater=true;
        if(name=="ladder_forbid") actor.CanClimb=false;
        if(name=="ladder_missing") actor.CharacterHealth=null;
        if(name=="ladder_low") item.WorldPosition+=new Vector2(45,0);
        if(name=="ladder_far") item.WorldPosition+=new Vector2(250,0);
        var l=new TestLadder(item);
        var a=new WayPoint(actor.CurrentHull){ID=400,Ladders=l};
        var b=new WayPoint(actor.CurrentHull){ID=401,Offset=new(0,name=="ladder_flat"?10:name=="ladder_low"?70:350),Ladders=l};
        if (name!="ladder_disconnected") a.linkedTo.Add(b);
        var path=new SyntheticPath(name=="ladder_blocked",false);
        path.Nodes.AddRange(new[]{a,b,name=="ladder_wrong"?points[2]:points[1]});
        actor.AIController!.Path=path;
    }

    static void RegisterModules(string name)
    {
#if MODULE_PROJECTED
        string[] flags=File.ReadAllLines("switches");
        if(flags.All(x=>x=="off") && !name.StartsWith("bad")) return;
        byte[] data=File.ReadAllBytes("modules");
        string sha=Hash(data);
        switch(name)
        {
            case "badCount": flags=flags[..3]; break;
            case "badMode": flags[2]="maybe"; break;
            case "badOff": Array.Fill(flags,"off"); break;
            case "badPin": sha=new string('0',64); break;
            case "badModel": data[42]^=1; sha=Hash(data); break;
        }
        void Log(string s) { Line("modules",s); Line("joint",s); }
        App.SetData(PatrolBridge.ModulesKey,Tuple.Create(data,sha,flags,(Action<string>)Log));
        // The bridge must copy the incoming switches exactly once. Mutated after Start.
        Pending=flags;
#endif
    }
    static string[]? Pending;

    static void Started()
    {
        if (Pending!=null) Array.Fill(Pending,"off");
        Pending=null;
    }
    static void NativeAttempt(string name,Character c)
    {
        if(name=="ladder_native")
        {
            var item=c.AIController!.SteeringManager.GetCurrentLadder()!.Item;
            item.Accept=false;
            item.TryInteract(c,forceSelectKey:true);
        }
    }
    static void Query(Character c,GuardAction action,int tick)
    {
        GuardSystem.guards[c].Action=action;
        bool run=GuardSystem.Ask(c);
        Check(!GuardSystem.Ask(c,false) && GuardSystem.Ask(c,true,true),"gait authority");
        Record("gait",new {c.ID,tick,run});
    }
    static void Finish()
    {
        Check(App.GetData("dda.patrol.intent_modules/1")==null,"module slot left");
        GuardSystem.guards.Clear();
        GuardSystem.Connected=false;
        HarmonyLib.Harmony.Observed=true;
    }
}
