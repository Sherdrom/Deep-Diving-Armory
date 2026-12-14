    // Only synthetic frame inputs. The production Emit, Main, Boot prologue,
    // Qualify, Life, Evaluate, Session111 and DecisionPort are compiled unchanged.
    static Life life;
    static void Play(JsonElement job) {
        object[] roster={new(),new(),new()};
        int[] ids=null, rooms=job.GetProperty("rooms").Deserialize<int[]>();
        string Mode()=>Qualify(job.GetProperty("lifeRule").GetString()=="n8-single-life/1",true,0,true,"Normal",false);
        Life.State State(int i)=>new(ids[i],i==0 && tick>=18,i==2 && tick==30,false,
                                      i==2 && tick==30 ? ids[0] : 0,rooms[i]);
        object Pos(int i)=>new {id=ids[i],x=tick*3,y=1,hull=rooms[i],path=2};
        object Sample(int i)=>new {position=Pos(i),state=State(i),loss="0.000",removed=false};
        string Raw(int i) {
            var s=State(i);
            return $"DDARAID id={s.id} removed=False dead={s.dead} down={s.down} captured=False lastattacker={s.lastattacker} hull={s.hull} entrantVitalityLoss=0.000";
        }
        foreach(var e in Script.GetProperty("frames").EnumerateArray()) {
            string kind=e.GetProperty("kind").GetString();
            if(kind=="load") game=job.GetProperty("episode").GetString();
            worlds=e.GetProperty("worlds").GetInt32();
            tick=e.GetProperty("tick").GetInt32();
            var d=e.GetProperty("data");
            if(kind=="stage") {
                Emit(kind,d);
                ids=d.GetProperty("ids").Deserialize<int[]>();
                life=new Life(game,roster,ids,Mode(),Emit);
            } else if(kind=="request") {
                var c=d.GetProperty("context");
                int[] legal=c.GetProperty("legal").Deserialize<int[]>();
                Evaluate(d.GetRawText(),c.GetProperty("seat").GetString(),c.GetProperty("seq").GetInt32(),
                    tick,c.GetProperty("origin").GetInt32(),legal.FirstOrDefault(),legal,new double[legal.Length]);
            } else if(kind=="motion") {
                if(tick==18) life.Death(0,tick,roster[0],roster[0],State(0),null,null);
                if(tick>0) Need(Mode()=="outside-crew","mode");
                for(int i=0;i<3;i++) {
                    bool gone=i==0 && tick>=25;
                    life.CheckIdentity(i,tick,roster[i],gone?null:roster[i],!gone,gone,State(i).dead,true);
                }
                life.Track(tick,Pos);
            } else if(kind=="sample") {
                bool end=life.Poll(tick,life.Active.Select(Raw).ToArray(),Sample,State,
                                   tick/60d,tick/60d,tick/60d,3,decisions,.1,.1);
                Need(end==(tick==30),"first terminal");
            } else Emit(kind,d);
        }
    }
