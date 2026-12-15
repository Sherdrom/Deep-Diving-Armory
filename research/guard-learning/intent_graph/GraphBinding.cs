// Embedded in Resident. Register before Play; fetch the independent roster after Stage.
// This object never owns a character or a game assembly.
    private GraphSession graphSession;
    internal Action<string> BindGraph(Func<int[]> ids,string mode,Action<string> sink)
    {
        Check(graphSession==null && Count==0 && policy!=null && ids!=null && sink!=null &&
              mode==Trust.GraphMode && mode is "active" or "shadow","graph host binding");
        graphSession=new GraphSession(game,mode,ids,sink);
        return graphSession.Accept;
    }

    private sealed class GraphSession(string game,string mode,Func<int[]> roster,Action<string> sink)
    {
        private readonly int[] ordinals=new int[2], turns=new int[2], ranks=new int[2];
        private int[] actors;
        private int side=-1, frame, turnFrame, origin, proposed, seq, pick, target;
        private int[] domain;
        private string digest, previous;
        private bool via, served, closed, observed;
        private readonly int thread=Environment.CurrentManagedThreadId;
        private static int N(JsonElement r,string key)=>r.GetProperty(key).GetInt32();
        private static int[] Legal(JsonElement d)=>d.GetProperty("legal").EnumerateArray().Select(i=>i.GetInt32()).ToArray();
        private static string Prior(JsonElement r)=>r.GetProperty("taskId").GetRawText()+"/"+r.GetProperty("seq").GetRawText();

        internal void Accept(string line)
        {
            Check(!closed && thread==Environment.CurrentManagedThreadId,"graph callback lifecycle");
            using var doc=JsonDocument.Parse(line);
            var row=doc.RootElement;
            int i=row.GetProperty("seat").GetString() switch { "h0"=>0,"h1"=>1,_=>-1 };
            actors??=roster().Take(2).ToArray();
            Check(i>=0 && actors.Length==2 && actors[0]>0 && actors[1]>0 && actors[0]!=actors[1] &&
                N(row,"actor")==actors[i] && row.GetProperty("game").GetString()==game &&
                row.GetProperty("schema").GetString()=="intent-graph/1" &&
                row.GetProperty("mode").GetString()==mode && N(row,"event")==++ordinals[i] &&
                N(row,"frame")>=frame,"graph event owner");
            frame=N(row,"frame");
            var d=row.GetProperty("data");
            string kind=row.GetProperty("kind").GetString();
            if(kind=="enter")
            {
                Check(side<0 && N(row,"call")==++turns[i],"graph turn start");
                side=i; turnFrame=frame; origin=N(d,"origin"); seq=N(d,"rankSeq");
                Check(N(d,"rankCall")==ranks[i]+1 && seq>0,"graph turn counters");
                served=via=observed=false; proposed=0; domain=null; digest=null;
            }
            if(side>=0)
                Check(i==side && N(row,"frame")==turnFrame &&
                    (row.GetProperty("call").ValueKind==JsonValueKind.Null ||
                     N(row,"call")==turns[i]),"graph turn owner");
            if(kind is "observation" or "proposal" or "rank_bind" or "return")
                Check(side==i && N(row,"call")==turns[i],"graph orphan");
            if(kind=="observation")
            {
                Check(!observed && !served && N(d,"origin")==origin,"observation order");
                observed=true;
                domain=Legal(d);
            }
            if(kind=="proposal")
            {
                Check(observed && domain.SequenceEqual(Legal(d)) && proposed==0 && !served &&
                    d.GetProperty("source").GetString()=="graph","graph proposal order");
                proposed=ordinals[i]; previous=Prior(row);
                via=d.GetProperty("viaRank").GetBoolean();
                Check(!via || mode=="active","shadow binding");
                if(via)
                {
                    pick=N(d,"index");
                    Check(domain.Length<=64 && domain.Distinct().Count()==domain.Length &&
                        domain.All(h=>h>0 && h!=origin) &&
                        (domain.Length==0 ? pick==-1 : (uint)pick<domain.Length),"graph proposal index");
                    target=pick<0 ? 0 : domain[pick];
                    Check((target==0 ? d.GetProperty("goal").ValueKind==JsonValueKind.Null :
                          N(d,"goal")==target && d.GetProperty("mask")[pick].GetBoolean()),"graph proposal target");
                }
                else if(mode=="active") Check(d.GetProperty("index").ValueKind==JsonValueKind.Null,"keep index");
            }
            if(kind=="rank_bind")
            {
                Check(mode=="active" && via && !served && digest==null && Prior(row)==previous &&
                    d.GetProperty("source").GetString()=="graph" && d.GetProperty("viaRank").GetBoolean() &&
                    N(d,"proposal")==proposed && N(d,"origin")==origin && N(d,"rankSeq")==seq &&
                    N(d,"rankCall")==ranks[i]+1 && N(d,"index")==pick && N(d,"target")==target &&
                    Legal(d).SequenceEqual(domain),"unmatched graph binding");
                digest=d.GetProperty("binding").GetString();
                Check(digest?.Length==64,"missing graph digest");
            }
            if(kind=="return")
            {
                Check(observed==(proposed!=0) && served==d.GetProperty("ranked").GetBoolean() &&
                    (observed ? N(d,"proposal")==proposed : !served && d.GetProperty("goal").ValueKind==JsonValueKind.Null) &&
                    (mode!="active" || (served==via && (proposed!=0 || !served))) &&
                    (!via || (d.GetProperty("binding").GetString()==digest &&
                        (target==0 ? d.GetProperty("goal").ValueKind==JsonValueKind.Null :
                                        N(d,"goal")==target))),"unconsumed graph turn");
                side=-1;
            }
            sink(line);
        }

        internal int Consume(int i,int number,int tick,int from,int call,int[] legal,string binding)
        {
            Check(!closed && thread==Environment.CurrentManagedThreadId && side==i && !served && observed &&
                  proposed>0 && domain.SequenceEqual(legal) &&
                  seq==number && turnFrame==tick && origin==from && ++ranks[i]==call &&
                  (mode=="active" ? via && digest==binding
                                  : !via && digest==null),"graph Evaluate binding");
            served=true;
            return pick;
        }

        internal void Close(int count)
        {
            var actual=roster().Take(2).ToArray();
            Check(!closed && side==-1 && ranks.Sum()==count && actual.Length==2 && actual.All(id=>id>0) &&
                  actual[0]!=actual[1] && (actors==null || actual.SequenceEqual(actors)),"graph host drain");
            closed=true;
        }
    }
