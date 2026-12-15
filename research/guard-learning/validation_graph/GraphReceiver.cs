// Verification-side selector. No game or model implementation lives here.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal sealed class GraphReceiver
{
    internal const string Slot = "dda.patrol.intent_graph/1";
    internal readonly string Mode;
    readonly string game;
    readonly int[] actors;
    readonly Action<string> record;
    readonly int[] ordinal = new int[2], ranks = new int[2], lastCall = new int[2];
    readonly JsonElement[] proposals = new JsonElement[2], binds = new JsonElement[2];
    readonly object config;
    bool closed, failed;
    static AppDomain App => AppDomain.CurrentDomain;
    internal static string Digest(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    static void Need(bool pass,string name) { if (!pass) throw new InvalidOperationException(name); }
    static int Side(string s) => s=="h0" ? 0 : s=="h1" ? 1 : throw new InvalidOperationException("seat");
    static int Int(JsonElement x,string k) => x.GetProperty(k).GetInt32();
    static string Str(JsonElement x,string k) => x.GetProperty(k).GetString();
    static int[] Legal(JsonElement x) => x.GetProperty("legal").EnumerateArray().Select(y=>y.GetInt32()).ToArray();
    static bool Set(JsonElement x) => x.ValueKind==JsonValueKind.Object;
    static void Unique(JsonElement e)
    {
        if (e.ValueKind==JsonValueKind.Object) {
            var keys=new HashSet<string>();
            foreach(var p in e.EnumerateObject()) { Need(keys.Add(p.Name),"duplicate"); Unique(p.Value); }
        } else if (e.ValueKind==JsonValueKind.Array)
            foreach(var item in e.EnumerateArray()) Unique(item);
    }

    // The roster must come from the host, independently of the sender.
    internal GraphReceiver(string game,int[] roster,string mode,byte[] bytes,string pin,Action<string> sink)
    {
        Need(App.GetData(Slot)==null && roster.Length==2 && roster.All(i=>i>0) &&
             roster[0]!=roster[1] && game.Length>0,"startup");
        this.game=game; actors=(int[])roster.Clone(); Mode=mode; record=sink;
        if(mode=="off") { Need(bytes==null && pin==null,"off weights"); return; }
        Need(mode=="active" || mode=="shadow","mode");
        Need(bytes!=null && Digest(bytes)==pin && record!=null,"pin");
        config=Tuple.Create((byte[])bytes.Clone(),pin,mode,(Action<string>)Accept);
        App.SetData(Slot,config);
    }

    void Open()
    {
        Need(!closed && !failed && App.GetData(Slot)==null,"not live");
    }

    void Accept(string line)
    {
        try {
            Open();
            Need(line.Length>0 && !line.Contains('\n') && !line.Contains('\r'),"line");
            using var doc=JsonDocument.Parse(line);
            var e=doc.RootElement;
            Unique(e);
            int i=Side(Str(e,"seat"));
            Need(Str(e,"schema")=="intent-graph/1" && Str(e,"game")==game &&
                 Str(e,"mode")==Mode && Int(e,"actor")==actors[i],"owner");
            Need(Int(e,"event")==++ordinal[i] && Int(e,"frame")>=0,"ordinal");
            var d=e.GetProperty("data");
            string kind=Str(e,"kind");
            if(kind=="rank_bind") {
                Need(Mode=="active" && Set(proposals[i]) && !Set(binds[i]),"unexpected bind");
                var p=proposals[i];
                foreach(string k in new[]{"call","frame","taskId","seq"})
                    Need(e.GetProperty(k).GetRawText()==p.GetProperty(k).GetRawText(),"proposal identity");
                var pd=p.GetProperty("data");
                Need(Int(d,"proposal")==Int(p,"event") && d.GetProperty("viaRank").GetBoolean() &&
                     Str(d,"source")=="graph" && Legal(pd).SequenceEqual(Legal(d)) &&
                     Int(pd,"index")==Int(d,"index") && Int(d,"target")==
                        (pd.GetProperty("goal").ValueKind==JsonValueKind.Null ? 0 : Int(pd,"goal")),"proposal reference");
                binds[i]=e.Clone();
            } else if(kind=="proposal") {
                Need(!Set(proposals[i]) && Int(e,"call")>lastCall[i],"pending proposal");
                lastCall[i]=Int(e,"call");
                bool keep=Str(d,"choice")=="keep", via=d.GetProperty("viaRank").GetBoolean();
                Need(Str(d,"source")=="graph" && via==(Mode=="active" && !keep),"authority");
                if(keep) Need(d.GetProperty("index").ValueKind==JsonValueKind.Null,"keep index");
                if(via) {
                    int index=Int(d,"index");
                    int[] a=Legal(d);
                    Need(a.Length==0 ? index==-1 && Str(d,"choice")=="empty" &&
                         d.GetProperty("goal").ValueKind==JsonValueKind.Null :
                         (uint)index<a.Length && a[index]==Int(d,"goal") &&
                         (Str(d,"choice")=="patrol" || Str(d,"choice")=="investigate") &&
                         d.GetProperty("mask").GetArrayLength()==a.Length &&
                         d.GetProperty("mask")[index].GetBoolean(),"selection");
                    proposals[i]=e.Clone();
                }
            } else if(kind=="commit" || kind=="empty" || kind=="keep") {
                Need(!Set(proposals[i]),"unserved proposal");
            }
            record(line);
        } catch { failed=true; throw; }
    }

    // Called after the original Resident has checked native maximum, identity and ordered domain.
    // A null result delegates unchanged to the parent. Active never calls HotPolicy.Choose.
    internal int? Take(string wire,string seat,int seq,int frame,int origin,int[] legal)
    {
        try {
            Open();
            int i=Side(seat);
            int rank=++ranks[i];
            if(Mode!="active") return null;
            Need(Set(binds[i]),"missing bind");
            var b=binds[i]; var d=b.GetProperty("data");
            Need(Int(b,"frame")==frame && Int(d,"origin")==origin && Int(d,"rankSeq")==seq &&
                 Int(d,"rankCall")==rank && Legal(d).SequenceEqual(legal) &&
                 Str(d,"binding")==Digest(Encoding.UTF8.GetBytes(wire)),"rank identity");
            using var doc=JsonDocument.Parse(wire);
            Unique(doc.RootElement);
            var packet=doc.RootElement.GetProperty("packet");
            var rows=packet.GetProperty("rows");
            Need(Str(packet,"version")=="route-descriptor/1" && legal.Length<=64 &&
                 legal.Distinct().Count()==legal.Length && legal.All(x=>x>0) &&
                 rows.GetArrayLength()==legal.Length,"domain");
            for(int j=0;j<legal.Length;j++) {
                var v=rows[j].GetProperty("values");
                Need(Int(rows[j],"id")==legal[j] && v.GetArrayLength()==6 &&
                    v.EnumerateArray().All(x=>double.IsFinite(x.GetDouble())),"wire rows");
            }
            binds[i]=proposals[i]=default;
            return Int(d,"index");
        } catch { failed=true; throw; }
    }

    internal void Finish(int[] observed)
    {
        try {
            Open();
            Need(ranks.SequenceEqual(observed) && !proposals.Any(Set) && !binds.Any(Set),"not drained");
        } finally { Close(); }
    }

    internal void Close()
    {
        if (closed) return;
        closed=true;
        if(config!=null && ReferenceEquals(App.GetData(Slot),config)) App.SetData(Slot,null);
    }
}
