using System;
using System.IO;
using System.Text;
using File = System.IO.File;
using Path = System.IO.Path;

static partial class Probe
{
    const string IntentSlot = "dda.patrol.intent.resume/1";
    const string PointSlot = "dda.patrol.spatial_move/1";

    static void VerifyIntentDetached()
    {
        var app = AppDomain.CurrentDomain;
        Need(app.GetData(IntentSlot)==null && app.GetData(PointSlot)==null &&
             Field(bridge,"intent")==null,"retained decision state");
    }

    static void IntentGame(int index, Resident port, Action<TextWriter> play)
    {
        VerifyIntentDetached();
        const string mode="resume";
        string pointMode=game.EndsWith("-"+Trust.ActiveLane+"-"+index+"-L",StringComparison.Ordinal)
            ? "active" : "shadow";
        string name="intent"+index+".jsonl", pointName="spatial"+index+".jsonl";
        string file=Path.Combine(Output,name), pointFile=Path.Combine(Output,pointName);
        var app=AppDomain.CurrentDomain;
        var data=Convert.FromBase64String(Trust.IntentWeights);
        var weights=Convert.FromBase64String(Trust.PointWeights);
        Need(Trust.Role=="L" && Resident.Hash(data)==Trust.IntentDigest &&
             Resident.Hash(weights)==Trust.PointDigest,"decision weights");
        int rows=0, pointRows=0;
        using (var stream=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None))
        using (var trace=new FileStream(pointFile,FileMode.CreateNew,FileAccess.Write,FileShare.None))
        using (var sink=new StreamWriter(stream,new UTF8Encoding(false)){NewLine="\n"})
        using (var points=new StreamWriter(trace,new UTF8Encoding(false)){NewLine="\n"})
        {
            void WriteLine(TextWriter writer, string text)
            {
                Need(!string.IsNullOrEmpty(text) && !text.Contains('\n') && !text.Contains('\r'),"decision row");
                writer.WriteLine(text);
            }
            Action<string> accept=x=>{WriteLine(sink,x); rows++;};
            Action<string> record=x=>{WriteLine(points,x); pointRows++;};
            try
            {
                app.SetData(IntentSlot,Tuple.Create(data,Trust.IntentDigest,mode,accept));
                app.SetData(PointSlot,Tuple.Create(weights,Trust.PointDigest,pointMode,record));
                ObserveRound(index,port,play);
                Need(app.GetData(IntentSlot)==null && app.GetData(PointSlot)==null &&
                     Field(bridge,"intent")!=null,"inactive decision head");
                sink.Flush();
                points.Flush();
                stream.Flush(true);
                trace.Flush(true);
            }
            finally
            {
                app.SetData(IntentSlot,null);
                app.SetData(PointSlot,null);
            }
        }
        Emit("intent_seal",new {index,episode=game,name,mode,rows,sha=Hash(file),
             policy=Trust.IntentDigest,job=Trust.Job[index],
             spatial=new {name=pointName,mode=pointMode,rows=pointRows,sha=Hash(pointFile),policy=Trust.PointDigest}});
    }
}
