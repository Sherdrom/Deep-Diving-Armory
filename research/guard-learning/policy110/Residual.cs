using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

// Compiled alongside unmodified probe109/Policy.cs. No engine references.
sealed class Residual
{
    const string Parent = "3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754";
    public readonly string Digest;
    readonly double[] linear, theta;

    public static string Hash(byte[] bytes) =>
        Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();

    public static void Check(bool ok, string why)
    {
        if (!ok) throw new FormatException(why);
    }

    public static void Fields(JsonElement obj, params string[] keys)
    {
        var remaining = new HashSet<string>(keys);
        foreach (var x in obj.EnumerateObject()) Check(remaining.Remove(x.Name), "unexpected or duplicate key");
        Check(remaining.Count == 0, "missing key");
    }

    public static double Draw(string domain, long counter)
    {
        Check(counter >= 0, "counter");
        string s = domain + "/110/" + counter.ToString(CultureInfo.InvariantCulture);
        return (Convert.ToInt64(Hash(Encoding.UTF8.GetBytes(s))[..13],16)+0.5) / (1L<<52);
    }

    public Residual(byte[] bytes, string expected)
    {
        Digest = Hash(bytes);
        Check(bytes.Length <= 4096 && Digest == expected, "policy digest");
        using var doc = JsonDocument.Parse(bytes);
        var p = doc.RootElement;
        Fields(p, "schema", "base", "theta", "step", "parent");
        Check(p.GetProperty("schema").GetString()=="ordered-six-residual/1", "model schema");
        int step = p.GetProperty("step").GetInt32();
        string parent = p.GetProperty("parent").GetString();
        Check(step >= 0 && parent.Length==64 && parent.All(c=>"0123456789abcdef".Contains(c))
              && (step==0)==(parent==Parent), "lineage");
        double[] Numbers(string name) => p.GetProperty(name).EnumerateArray().Select(x=>x.GetDouble()).ToArray();
        linear = Numbers("base");
        theta = Numbers("theta");
        Check(linear.SequenceEqual(new double[]{1,0,0,4,1,0.5}), "base");
        Check(theta.Length==64 && theta.All(v=>double.IsFinite(v) && Math.Abs(v)<=4), "weights");
        if (step==0)
        {
            for (int k=0;k<56;k++) {
                int h=k/7, j=k%7;
                double u=Draw("hidden",k)-0.5;
                double target=j==6 ? -0.3+0.4*u : (h==j?1:0)+(h<6?0.4:1.2)*u;
                Check(theta[k]==target, "initial hidden");
            }
            Check(theta.Skip(56).All(x=>x==0), "initial output");
        }
    }

    double Score(double[] row)
    {
        double baseline=0, residual=0;
        for(int i=0;i<6;i++) baseline+=linear[i]*row[i];
        for(int j=0;j<8;j++) {
            double z=0;
            for(int i=0;i<6;i++) z+=theta[7*j+i]*row[i];
            residual+=theta[56+j]*Math.Tanh(z+theta[7*j+6]);
        }
        return baseline+residual;
    }

    public record Evaluation(double[] scores, double[] probabilities, int greedy, int index, double probability);

    public Evaluation Evaluate(double[][] rows, bool[] mask, double? draw)
    {
        Check(rows.Length==mask.Length && rows.Length<=64 && (rows.Length==0 || mask.Any(b=>b)), "mask");
        Check(draw==null || draw>=0 && draw<1, "draw");
        foreach(var x in rows) Check(x.Length==6 && x.All(v=>v>=0 && v<=1) &&
              Enumerable.Range(1,6).Any(n=>x[3]==1d/n) && Enumerable.Range(1,5).Any(n=>x[5]==n/5d), "descriptor");
        double[] scores=rows.Select(Score).ToArray(), p=new double[rows.Length];
        int best=-1;
        for(int i=0;i<p.Length;i++) if(mask[i] && (best<0 || scores[i]>scores[best])) best=i;
        if(best<0) return new(scores,p,-1,-1,0);
        double total=0;
        for(int i=0;i<p.Length;i++) if(mask[i]) total+=(p[i]=Math.Exp(scores[i]-scores[best]));
        for(int i=0;i<p.Length;i++) p[i]/=total;
        if(!draw.HasValue) return new(scores,p,best,best,1);
        double cumulative=0;
        int chosen=Array.FindLastIndex(mask,b=>b);
        for(int i=0;i<p.Length;i++) {
            cumulative+=p[i];
            if(mask[i] && draw.Value<cumulative) { chosen=i; break; }
        }
        return new(scores,p,best,chosen,p[chosen]);
    }
}

// Use one adapter per game. Only the ordered values and mask reach the network.
// The legacy Port independently validates seat, chronology, IDs, legal order and ticket.
sealed class DecisionPort
{
    readonly Port port;
    readonly Policy original;
    readonly Residual model;

    public DecisionPort(Residual head, byte[] parent, string game)
    {
        Residual.Check(Residual.Hash(parent)=="3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754", "legacy digest");
        model=head;
        original=new Policy(parent);
        port=new Port(original,game);
    }

    public record Receipt(Port.Ticket ticket,string policy,string maskHash,long? counter,double? draw,
        int legacy,int index,int target,double probability,Residual.Evaluation evaluation);

    public Receipt Choose(string wire,string seat,int seq,int frame,int origin,int[] legal,bool[] mask,long? counter)
    {
        using var doc=JsonDocument.Parse(wire);
        var root=doc.RootElement;
        Residual.Fields(root,"context","packet");
        Residual.Fields(root.GetProperty("context"),"game","opening","geometry","frame","seat","seq","call","origin","legal");
        var packet=root.GetProperty("packet");
        Residual.Fields(packet,"version","rows");
        var (ticket,old)=port.Ask(wire,seat,seq,frame,origin,legal);
        double[][] rows=packet.GetProperty("rows").EnumerateArray().Select(r=>{
            Residual.Fields(r,"id","values");
            return r.GetProperty("values").EnumerateArray().Select(x=>x.GetDouble()).ToArray();
        }).ToArray();
        double? draw=counter.HasValue ? Residual.Draw("sample",counter.Value) : null;
        var e=model.Evaluate(rows,mask,draw);
        int[] kept=Enumerable.Range(0,rows.Length).Where(i=>mask[i]).ToArray();
        int legacy=original.Select(kept.Select(i=>rows[i]).ToArray());
        if(legacy>=0) legacy=kept[legacy];
        if(kept.Length==rows.Length) Residual.Check(old==legacy,"legacy port");
        int index=port.Consume(ticket,e.index,frame);
        Residual.Check(index<0 || mask[index],"disabled");
        return new(ticket,model.Digest,Residual.Hash(JsonSerializer.SerializeToUtf8Bytes(mask)),
            counter,draw,legacy,index,index<0?0:legal[index],e.probability,e);
    }
}
