// Standalone BCL surface only. No host, native code, job, dispatch or approval loader.
using System.IO;
using System.Reflection;
using System.Text.Json;
using static Resident;
namespace DDA.EnemyAI;

static class Fixture
{
    static readonly string root = Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT")!;
    static Action Hook(string t,string m) => typeof(PatrolBridge).GetNestedType(t,BindingFlags.NonPublic)!
        .GetMethod(m,BindingFlags.NonPublic|BindingFlags.Static)!.CreateDelegate<Action>();

    static void Round(int index, string mode)
    {
        string game = "fixture"+index, opening = "same", geometry = "line";
        int tick = 0;
        int[] ids = {31,52,88};
        void Emit(string kind,object data)
        {
            if (kind!="life_motion")
                File.AppendAllText(Path.Combine(root,"events.jsonl"),
                    JsonSerializer.Serialize(new {kind,game,tick,data})+"\n");
        }
        var sub = new Submarine();
        var rooms = Enumerable.Range(1,9).Select(i=>new Hull(10*i,sub)).ToArray();
        var points = rooms.Select(h=>new WayPoint(h)).ToArray();
        WayPoint.WayPointList.AddRange(points);
        for (int j=0;j<(index==1 ? 7 : 8);j++) points[j].linkedTo.Add(points[j+1]);
        var a = ids.Select((id,i)=>new Character(id,rooms[index==1 && i==0 ? 8 : 0])).ToArray();
#if TAP
        // h0 sees the declared boat. h1 sees the same room numbers and six-hop
        // candidates on a synthetic second boat without the last edge.
        if (mode=="far")
        {
            var other = new Submarine();
            var alt = rooms.Select(h=>new WayPoint(new Hull(h.ID,other))).ToArray();
            for (int j=0;j<7;j++) alt[j].linkedTo.Add(alt[j+1]);
            WayPoint.WayPointList.AddRange(alt);
            a[1] = new Character(ids[1],alt[0].CurrentHull);
        }
#endif
        Character.CharacterList.AddRange(a);
        var crew = a.Take(2).ToArray();
        var routes = crew.Select(c=>new HunterPatrol(c,PatrolStyle.Coordinated)).ToArray();
        File.WriteAllText(Path.Combine(root,game+".registration"),
            JsonSerializer.Serialize(new {game,opening,geometry}));
        PatrolBridge.Start(game,crew);
        PatrolBridge.Arm("N",a);
        var declaration = Binding.Graph(typeof(HunterPatrol),sub,h=>((Hull)h).ID);
        Emit("graph",declaration);
        var life = new Life(game,a,ids,"outside-crew",Emit);
#if TAP
        using var output = new StreamWriter(Path.Combine(root,"columns.jsonl"),true);
        using var capture = new Capture(game,opening,geometry,ids,JsonSerializer.SerializeToElement(declaration),
            ()=>mode=="clock" && tick>0 ? tick+1 : tick,life.Live,output);
#endif
        void Publish(string kind,object data)
        {
            if (kind=="proposal")
            {
                var ticket = JsonSerializer.SerializeToElement(data).GetProperty("ticket");
                life.Request(ticket.GetProperty("seat").GetString()=="h0"?0:1,tick,ticket.GetProperty("seq").GetInt32());
#if TAP
                if (mode=="wrong") ticket = JsonSerializer.SerializeToElement(new {game="stale"});
                capture.Confirm(ticket);
#endif
            }
            Emit(kind,data);
        }
        var port = new Resident(game,index,Publish);
        AppDomain.CurrentDomain.SetData("probe.life113",(Func<object,bool>)(c=>!life.Live(Array.IndexOf<object>(a,c))));
        var pre = Hook("Clock","Prefix");
        var post = Hook("Progress","Postfix");
        void Choose(int i)
        {
            var c = a[i];
            routes[i].Observe(c.CurrentHull,tick/60d);
            PatrolBridge.Observe(c);
            PatrolBridge.Context(c,CueKind.None,false,GuardAction.Guard,false);
            var target = routes[i].Choose(tick/60d);
            if (target!=null) PatrolBridge.Seek(c,target.ID,()=>{});
        }
        Life.State State(int i)=>new(ids[i],a[i].IsDead,false,false,0,a[i].CurrentHull.ID);
        void Die(int i)
        {
            a[i].IsDead=true;
            life.Death(i,tick,a[i],a[i],State(i),null,null);
        }
        for (;;tick++)
        {
            Check(tick<=390,"endpoint");
            if (tick>0) pre();
            if (tick==1) { Choose(0); Choose(1); }
            if (tick==2) { PatrolBridge.Yield(a[1],"policy_change"); Choose(0); Choose(1); }
            if (tick==3) Die(0);
            if (tick==362) Choose(mode=="dead" ? 0 : 1);
            if (tick==375) Die(2);
            if (tick>0) post();
            life.Track(tick,i=>new {id=ids[i]});
            if (tick%30==0 && life.Poll(tick,life.Active.Select(i=>"fixture").ToArray(),i=>State(i),
                                           State,tick/60d,0,0,0,port.Count,0,0)) break;
        }
#if TAP
        capture.Complete(port.Count);
#endif
        PatrolBridge.Stop(false);
        port.Detach(typeof(PatrolBridge),Emit);
        Character.CharacterList.Clear();
        WayPoint.WayPointList.Clear();
    }

    static void Main(string[] args)
    {
        string mode = args.Single();
        if (mode=="pair")
        {
            Round(0,mode);
            Check(AppDomain.CurrentDomain.GetData("route.capture.reach6/1")==null,"retained hook");
            Round(1,mode);
            Check(AppDomain.CurrentDomain.GetData("route.capture.reach6/1")==null,"retained hook");
            return;
        }
#if TAP
        try { Round(0,mode); }
        catch (FormatException e) when (mode=="far" && e.Message=="graph changed") { return; }
        catch (InvalidOperationException e) when (mode=="dead" && e.Message=="posthumous route") { return; }
        catch (InvalidOperationException e) when (mode=="wrong" && e.Message=="capture: ticket") { return; }
        catch (InvalidOperationException e) when (mode=="clock" && e.Message=="capture: route identity") { return; }
#endif
        throw new Exception("expected rejection");
    }
}
