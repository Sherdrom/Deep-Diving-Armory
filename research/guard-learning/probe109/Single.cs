static partial class Probe
{
    static Port port;
    static string policyHash;
    static int Evaluate(string wire,string seat,int seq,int frame,int origin,int original,int[] legal,double[] scores)
    {
        try {
            Offline();
            Need(frame==tick && scores.Length==legal.Length,"callback scope");
            var (ticket,index)=port.Ask(wire,seat,seq,tick,origin,legal);
            int action=port.Consume(ticket,index,tick);
            int nIndex=Port.First(scores);
            Need(original==(nIndex<0?0:legal[nIndex]),"N mismatch");
            Emit("choice",new {n=++decisions,ticket,index=action,count=legal.Length,
                target=action<0?0:legal[action],nIndex,original,policy=policyHash});
            return action;
        } catch(Exception err) {
            lock(Errors) Errors.Add("policy rejection "+err.GetType().Name);
            throw;
        }
    }
    static Character[] roster;
    static string Loss(Character c) => roster==null ? null : c.CharacterHealth.GetAllAfflictions()
        .Where(a=>a.Source is {TeamID:CharacterTeamType.Team1} src && roster.Contains(src) && a.Strength>0)
        .Sum(a=>Math.Max(0,a.GetVitalityDecrease(c.CharacterHealth))).ToString("F3",CultureInfo.InvariantCulture);
    static State[] last;
    static State ReadState(Character c)=>new(c.ID,c.Removed,c.IsDead,c.IsIncapacitated,
        c.LockHands && c.Submarine==Submarine.MainSub,c.LastAttacker?.ID??0,c.CurrentHull?.ID??0);
    static void Death(Character c,CauseOfDeath cause) {
        int slot=Array.IndexOf(roster,c);
        Emit("death",new {slot,state=ReadState(c),same=ReferenceEquals(Entity.FindEntityByID(c.ID),c)});
    }
    // One observation after each native world step. Keep the last real state separate from absences.
    static void Track(int[] ids) {
        for(int i=0;i<3;i++) {
            var c=roster[i];
            var current=Entity.FindEntityByID((ushort)ids[i]);
            if(c.Removed) {
                Need(current==null && !Character.CharacterList.Contains(c) && last[i]?.dead==true,"unknown disappearance");
                if(Gone.Add(ids[i])) Emit("removed",new {slot=i,id=ids[i],lastTick=tick-1,prior=last[i],
                    removed=c.Removed,registered=current!=null,listed=Character.CharacterList.Contains(c)});
            } else {
                Need(ReferenceEquals(current,c) && !Gone.Contains(ids[i]) && c.ID==ids[i],"roster identity");
                last[i]=ReadState(c);
                if(c.IsDead) Dead.Add(ids[i]);
                else Need(!Dead.Contains(ids[i]),"revival");
            }
        }
        var positions=roster.Select(c=>c.Removed?null:new {id=c.ID,
            x=c.WorldPosition.X-Submarine.MainSub.WorldPosition.X,y=c.WorldPosition.Y-Submarine.MainSub.WorldPosition.Y,
            hull=c.CurrentHull?.ID??0,path=(c.AIController?.SteeringManager as IndoorsSteeringManager)?.CurrentPath?.Nodes.Count,
            dead=c.IsDead}).ToArray();
        Emit("motion",new {positions});
    }
    static int Main(string[] args)
    {
        try {
            Need(args.Length==1 && (args[0]=="dev" || args[0]=="formal"),"mode");
            dev=args[0]=="dev"; limit=dev?300:5400+536;
            using var doc=JsonDocument.Parse(File.ReadAllBytes("jobs.json"));
            var job=doc.RootElement.EnumerateArray().Single();
            var bytes=File.ReadAllBytes("policy.json");
            policyHash=Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            Need(policyHash==Environment.GetEnvironmentVariable("POLICY_SHA256"),"policy identity");
            port=new Port(new Policy(bytes),job.GetProperty("episode").GetString());
            Boot();
            Play(job);
            Clear();
            Emit("done",new {dev,elapsed=Now,worlds,policy=policyHash});
            return 0;
        } catch(Exception e) {
            Emit("fault",new {error=e.GetType().Name,detail=e.Message.Split('\n')[0],stack=e.StackTrace});
            return 1;
        }
    }
}
