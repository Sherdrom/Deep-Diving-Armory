using System;
using System.Linq;
using System.Text;
using System.Text.Json;
using static Residual;

// Evaluation-only injection point for ChoiceBridge.Rank. Never consume a training draw.
static class EvalDraw
{
    private static string? prefix;
    internal static void Start(string pair)
    {
        Check(prefix==null,"one evaluation stream");
        prefix="pair-eval/1/120/"+pair+"/";
    }
    internal static double Unit(long counter)
    {
        Check(prefix!=null && counter>=0,"evaluation draw");
        string text=prefix+counter.ToString(System.Globalization.CultureInfo.InvariantCulture);
        return (Convert.ToInt64(Hash(Encoding.UTF8.GetBytes(text))[..13],16)+0.5)/(1L<<52);
    }
}

sealed class PairPort
{
    readonly string game;
    readonly DecisionPort? learner;
    readonly Action<string,object> emit;
    readonly int[] calls=new int[2];
    public int Count {get; private set;}
    public long Cursor {get; private set;}
    public PairPort(string game,string pair,Residual? model,byte[]? original,Action<string,object> emit)
    {
        this.game=game;
        this.emit=emit;
        if(model!=null) {
            EvalDraw.Start(pair);
            learner=new DecisionPort(model,original!,game);
        } else Check(original==null,"N has no policy files");
        var app=AppDomain.CurrentDomain;
        Check(app.GetData("probe.evaluate")==null,"duplicate session");
        app.SetData("eval120.learned",learner!=null);
        app.SetData("probe.evaluate",(Func<string,string,int,int,int,int,int[],double[],int>)Evaluate);
    }

    int Evaluate(string wire,string seat,int seq,int frame,int origin,int original,int[] legal,double[] scores)
    {
        int side=seat=="h0"?0:seat=="h1"?1:-1;
        Check(side>=0 && legal.Length==scores.Length,"rank");
        int n=Port.First(scores);
        Check(original==(n<0?0:legal[n]),"native maximum");
        using var doc=JsonDocument.Parse(wire);
        var c=doc.RootElement.GetProperty("context");
        var ticket=new Port.Ticket(game,seat,seq,++calls[side],frame,Hash(Encoding.UTF8.GetBytes(wire)));
        Check(c.GetProperty("game").GetString()==game && c.GetProperty("seat").GetString()==seat &&
            c.GetProperty("seq").GetInt32()==seq && c.GetProperty("call").GetInt32()==ticket.call &&
            c.GetProperty("frame").GetInt32()==frame && c.GetProperty("origin").GetInt32()==origin &&
            c.GetProperty("legal").EnumerateArray().Select(x=>x.GetInt32()).SequenceEqual(legal),"request");
        var mask=Enumerable.Repeat(true,legal.Length).ToArray();
        DecisionPort.Receipt? sample=null;
        if(learner!=null) {
            sample=learner.Choose(wire,seat,seq,frame,origin,legal,mask,Cursor);
            Check(sample.ticket==ticket && sample.counter==Cursor,"behavior binding");
            Cursor++;
        }
        int index=sample?.index ?? n;
        string source=learner==null?"native-route-v6":"sampled-residual";
        emit("proposal",new {ticket,mask,sample});
        emit("choice",new {ticket,source,n=++Count,nIndex=n,original,index,target=index<0?0:legal[index]});
        return index;
    }
}
