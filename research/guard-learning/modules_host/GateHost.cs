// Host-only extension. The sole answer to Evaluate comes from Resident.GraphSession.
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using File = System.IO.File;
using Path = System.IO.Path;

static partial class Probe
{
    const string ResumeKey="dda.patrol.intent.resume/1", PointKey="dda.patrol.spatial_move/1",
                 GraphKey="dda.patrol.intent_graph/1", ModuleKey="dda.patrol.intent_modules/1";

    sealed class Tape : IDisposable
    {
        readonly FileStream stream;
        readonly StreamWriter writer;
        readonly string path;
        readonly int owner=Environment.CurrentManagedThreadId;
        internal readonly string Name;
        internal int Rows { get; private set; }
        internal Tape(string kind,int index) {
            Name=kind+index+".jsonl";
            path=Path.Combine(Output,Name);
            stream=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None);
            writer=new StreamWriter(stream,new UTF8Encoding(false,true)){NewLine="\n"};
        }
        internal void Push(string text) {
            Need(owner==Environment.CurrentManagedThreadId && !string.IsNullOrEmpty(text) &&
                 !text.Contains('\n') && !text.Contains('\r'),"invalid sidecar write");
            writer.WriteLine(text);
            Rows=checked(Rows+1);
        }
        internal string Seal() {
            writer.Flush();
            stream.Flush(true);
            writer.Dispose();
            using var file=File.OpenRead(path);
            return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(file)).ToLowerInvariant();
        }
        public void Dispose()=>writer.Dispose();
    }

    static void IntentGame(int index,Resident port,Action<TextWriter> play,Action stop)
    {
        var app=AppDomain.CurrentDomain;
        string[] slots={ResumeKey,PointKey,GraphKey,ModuleKey};
        bool Empty()=>slots.All(s=>app.GetData(s)==null);
        Need(Empty() && Field(bridge,"intent")==null && lifeIds==null &&
             Trust.Role=="L" && Trust.Source=="graph" && Trust.Cap==2 && index is 0 or 1,
             "stale decision state");
        bool a=game.EndsWith("-a-"+index+"-L",StringComparison.Ordinal);
        Need(a || game.EndsWith("-b-"+index+"-L",StringComparison.Ordinal),"unknown graph worker");
        string mode=(a==(index==0))?"shadow":"active";
        byte[] Check(string b64,string sha) {
            byte[] data=Convert.FromBase64String(b64);
            Need(Resident.Hash(data)==sha,"unbound weights");
            return data;
        }
        using var intent=new Tape("intent",index);
        using var spatial=new Tape("spatial",index);
        using var graph=new Tape("graph",index);
        using var modules=new Tape("modules",index);
        using var joint=new Tape("joint",index);
        int[] Actors() {
            Need(lifeIds is { Length:3 } && lifeIds.Distinct().Count()==3,"no roster");
            return lifeIds;
        }
        Action<string> send=port.BindGraph(Actors,Trust.GraphMode,line=>{graph.Push(line);joint.Push(line);});
        void Receive(string line) {
            using var doc=JsonDocument.Parse(line);
            var r=doc.RootElement;
            int i=r.GetProperty("seat").GetString() switch { "h0"=>0,"h1"=>1,_=>-1 };
            Need(i>=0 && r.GetProperty("actor").GetInt32()==Actors()[i] &&
                 r.GetProperty("game").GetString()==game && r.GetProperty("mode").GetString()==mode &&
                 r.GetProperty("ordinal").GetInt32()==modules.Rows+1 &&
                 r.GetProperty("schema").GetString()=="intent-modules/1","module callback");
            modules.Push(line);
            joint.Push(line);
        }
        try {
            app.SetData(ResumeKey,Tuple.Create(Check(Trust.IntentWeights,Trust.IntentDigest),
                Trust.IntentDigest,"resume",(Action<string>)intent.Push));
            app.SetData(PointKey,Tuple.Create(Check(Trust.PointWeights,Trust.PointDigest),
                Trust.PointDigest,"active",(Action<string>)spatial.Push));
            app.SetData(GraphKey,Tuple.Create(Check(Trust.GraphWeights,Trust.GraphDigest),
                Trust.GraphDigest,Trust.GraphMode,send));
            app.SetData(ModuleKey,Tuple.Create(Check(Trust.ModuleWeights,Trust.ModuleDigest),
                Trust.ModuleDigest,new[]{mode,mode,mode,mode},(Action<string>)Receive));
            ObserveRound(index,port,play);
            Need(Empty() && Field(bridge,"intent")!=null,"missing controller");
            // The original actionend, OnDeath removal and Resident.Detach still run here.
            stop();
            Need(Empty() && Field(bridge,"intent")==null && joint.Rows==graph.Rows+modules.Rows,
                 "undrained controller");
        }
        finally { foreach(var s in slots) app.SetData(s,null); }
        object Seal(Tape t,string role,string policy)=>new {name=t.Name,mode=role,rows=t.Rows,sha=t.Seal(),policy};
        Emit("intent_seal",new {index,episode=game,job=Trust.Job[index],detached=true,
             actors=Actors().Take(2).ToArray(),parentDraws=0,
             intent=Seal(intent,"resume",Trust.IntentDigest),spatial=Seal(spatial,"active",Trust.PointDigest),
             graph=Seal(graph,"active",Trust.GraphDigest),modules=Seal(modules,mode,Trust.ModuleDigest),
             joint=Seal(joint,"ordered",null)});
    }
}
