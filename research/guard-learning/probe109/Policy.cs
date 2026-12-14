using System;
using System.Linq;
using System.Text.Json;

// A data-only file. No user code, host objects, identity, history or audit channels.
sealed class Policy
{
    private readonly double[] weights;
    public Policy(byte[] bytes)
    {
        using var doc=JsonDocument.Parse(bytes);
        var p=doc.RootElement;
        if (p.EnumerateObject().Count()!=2 || p.GetProperty("schema").GetString()!="ordered-six/1")
            throw new FormatException("policy schema");
        weights=p.GetProperty("weights").EnumerateArray().Select(v=>v.GetDouble()).ToArray();
        if (weights.Length!=6 || weights.Any(x=>!double.IsFinite(x)||Math.Abs(x)>1000))
            throw new FormatException("weights");
    }

    public int Select(double[][] rows)
    {
        double best=double.NegativeInfinity;
        int index=-1;
        for(int i=0;i<rows.Length;i++) {
            var r=rows[i];
            if(r.Length!=6 || !r.All(v=>double.IsFinite(v)&&v>=0&&v<=1) ||
                !Enumerable.Range(1,6).Any(n=>r[3]==1d/n) || !Enumerable.Range(1,5).Any(n=>r[5]==n/5d))
                throw new FormatException("six columns");
            double score=0;
            for(int j=0;j<6;j++) score+=weights[j]*r[j];
            if(score>best) {best=score; index=i;}
        }
        return index;
    }
}

// Synchronous one-use binding. The caller owns the clock and seat, never the policy.
sealed class Port(Policy policy, string game)
{
    public record Ticket(string game,string seat,int seq,int call,int frame,string binding);
    private readonly int[] calls=new int[2], minSeq={1,1};
    private int lastFrame;
    private Ticket pending;
    private int size;
    public static int First(double[] scores) {
        if(!scores.All(double.IsFinite)) throw new FormatException("nonfinite N");
        return scores.Length==0 ? -1 : Array.IndexOf(scores,scores.Max());
    }
    public (Ticket ticket,int index) Ask(string wire,string seat,int seq,int tick,int origin,int[] legal)
    {
        using var doc=JsonDocument.Parse(wire);
        var root=doc.RootElement;
        var c=root.GetProperty("context");
        var p=root.GetProperty("packet");
        var rows=p.GetProperty("rows").EnumerateArray().ToArray();
        int side=seat=="h0"?0:seat=="h1"?1:-1;
        if(pending!=null || side<0 || root.EnumerateObject().Count()!=2 ||
            c.GetProperty("game").GetString()!=game || c.GetProperty("seat").GetString()!=seat ||
            c.GetProperty("frame").GetInt32()!=tick || tick<lastFrame || tick<1 ||
            c.GetProperty("seq").GetInt32()!=seq || seq<minSeq[side] ||
            c.GetProperty("call").GetInt32()!=calls[side]+1 ||
            origin<=0 || c.GetProperty("origin").GetInt32()!=origin ||
            !c.GetProperty("legal").EnumerateArray().Select(v=>v.GetInt32()).SequenceEqual(legal) ||
            !legal.All(i=>i>0 && i!=origin) || legal.Distinct().Count()!=legal.Length ||
            p.EnumerateObject().Count()!=2 || p.GetProperty("version").GetString()!="route-descriptor/1" ||
            !rows.Select(r=>r.GetProperty("id").GetInt32()).SequenceEqual(legal) ||
            rows.Any(r=>r.EnumerateObject().Count()!=2)) throw new FormatException("route binding");
        var values=rows.Select(r=>r.GetProperty("values").EnumerateArray().Select(v=>v.GetDouble()).ToArray()).ToArray();
        var binding=Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(wire))).ToLowerInvariant();
        pending=new Ticket(game,seat,seq,++calls[side],tick,binding);
        size=legal.Length; lastFrame=tick; minSeq[side]=seq+(size==0?0:1);
        return (pending,policy.Select(values));
    }
    public int Consume(Ticket ticket,int index,int tick)
    {
        if(pending==null || pending!=ticket || tick!=pending.frame ||
            (size==0 ? index!=-1 : (uint)index>=size)) throw new FormatException("response binding");
        pending=null;
        return index;
    }
}
