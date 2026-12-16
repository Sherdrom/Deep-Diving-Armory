namespace DDA.EnemyAI;

internal static partial class PatrolBridge
{
    private static PatrolChoice? selector;
    private static Character? recipient;
    private static Submarine? boat;
    private static readonly List<float[]> positions = new();
    private static string cue = "", prior = "";
    private static bool contact, urgent;
    private static int calls;
    private static string? pending;

    private static float[] Position(Character c)
    {
        if (c.Removed || boat==null) return [frame,0,0,0,0];
        Vector2 p = c.WorldPosition - boat.WorldPosition;
        return [frame,p.X,p.Y,c.CurrentHull?.ID ?? 0,c.Submarine==boat ? 1 : 0];
    }

    internal static void Arm(string arm, Character[] party)
    {
        recipient=seats.Keys.First();
        if (arm!="N") throw new InvalidOperationException(); selector=new(arm);
        boat=recipient.Submarine;
        calls=0; routeCalls[0]=routeCalls[1]=0;
        positions.Clear();
        Write("starts",new {episode, ids=seats.Keys.Select(c=>c.ID).ToArray(),
            initial=party.OrderBy(c=>(int)c.TeamID).ThenBy(c=>c.ID).Select(Position).ToArray()});
    }

    // An independent trace, irrespective of decisions and completion flags. Do not read it from the selector.
    private static bool Ended113(Character c) =>
        System.AppDomain.CurrentDomain.GetData("probe.life113") is System.Func<object,bool> ended && ended(c);
    private static void Sample()
    {
        if (recipient!=null && !Ended113(recipient)) positions.Add(Position(recipient));
    }

    internal static void Context(Character c, CueKind seen, bool hasContact, GuardAction old, bool emergency)
    {
        if (GraphEnabled(c)) LiveIntent.ContextGraph(c,hasContact,emergency);
        ListenTick(c,old,hasContact,emergency);
        if (c!=recipient) return;
        Sample();
        cue=seen.ToString();
        prior=old.ToString();
        contact=hasContact;
        urgent=emergency;
    }


    private static readonly int[] routeCalls = new int[2];
    internal static void RouteInput(Character actor, int origin, int[] legal, RouteCapture capture, Func<int,int> mapId)
    {
        if (!seats.TryGetValue(actor,out var ex)) return;
        if (Ended113(actor)) throw new InvalidOperationException("posthumous route");
        var (opening,geometry) = (openingKey,layoutKey);
        int side = actor==recipient ? 0 : 1;
        var context=new {game=episode,opening,geometry,frame,seat="h"+side,seq=ex.Count+1,
                         call=++routeCalls[side],origin,legal};
        if (pending!=null) throw new InvalidOperationException("pending");
        var packet=capture.Snapshot(mapId,legal);
        var sealedInput=RouteCapture.Seal(context,packet);
        pending=System.Text.Json.JsonSerializer.Serialize(new {context,packet});
        Write("route_inputs",sealedInput);
    }
    internal static int Rank(Character c, int original, int room, int x, int[] legal,
        List<double> scores, PatrolChoice.Neighbor[] adjacent, int received, ActionResult? previous)
    {
        if (!seats.TryGetValue(c,out var ex)) return original;
        LiveIntent.BindGraph(c,pending!,legal);
        bool first=c==recipient && calls++==0;
        bool available=first && frame is >=1 and <=30 && ex.Count==0 && previous==null &&
            !contact && !urgent && cue=="None" && prior=="Guard" && received==0;
        var pick = c==recipient ? selector!.Select(original,legal,x,adjacent,available) :
            new PatrolChoice.Pick(original,null,null,"peer");
        var evaluate=(Func<string,string,int,int,int,int,int[],double[],int>)AppDomain.CurrentDomain.GetData("probe.evaluate")!;
        int index=evaluate(pending ?? throw new InvalidOperationException("missing"),Who(c),ex.Count+1,
            frame,room,original,legal.ToArray(),scores.ToArray());
        LiveIntent.Stage(c,pending!,index,legal);
        pending=null;
        if (legal.Length==0 ? index!=-1 : (uint)index>=legal.Length) throw new InvalidOperationException("index");
        if (AppDomain.CurrentDomain.GetData("eval120.learned") is not bool learned)
            throw new InvalidOperationException("unbound arm");
        if (learned) pick=pick with { Actual=index==-1?0:legal[index], Status="external" };
        else if (pick.Actual!=original || original!=(index==-1?0:legal[index]))
            throw new InvalidOperationException("N observer changed route");
        Write("ranks",new {episode, frame, seat=c==recipient ? "h0" : "h1", id=c.ID, seq=ex.Count+1,
            room, x, legal, scores, original, pick, received, previousSeq=previous?.Seq,
            prefix=first ? new {cue,prior,contact,urgent,position=Position(c)} : null});
        return pick.Actual;
    }

    internal static void Successor(Character c, GuardAction next, bool safety)
    {
        ListenSwitch(c,next,safety);
        if (seats.TryGetValue(c,out var ex) && ex.Active!=0)
            Write("switches",new {episode, frame, actor=c==recipient ? "h0" : "h1", seq=ex.Active,
                next=next.ToString(), safety});
    }

    private static readonly List<object[]> observations=new();
    internal static void Sense(Character c,GuardObservation obs)
    {
        if (seats.ContainsKey(c) && !Ended113(c)) observations.Add([frame,c.ID,obs.Cue.ToString(),obs.Contact!=0]);
    }

    private static void EndTrace()
    {
        Write("senses",new {episode,observations});
        observations.Clear();
        Write("positions",new {episode,positions});
        positions.Clear();
        recipient=null;
        selector=null;
        boat=null;
    }
}
