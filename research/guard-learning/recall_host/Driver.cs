#nullable enable
using System;
using System.Linq;
using System.IO;
using System.Collections.Generic;
using System.Text.Json;
using static DDA.Research.Intent.Wire;

namespace DDA.Research.Intent;

internal sealed class Driver
{
    private readonly RecallGraph graph;
    private readonly ModuleModel heads;
    private readonly RecallProjection projection;
    private readonly Dictionary<Owner,PersonalRecall> books=new();
    private readonly Dictionary<Owner,double[]> previous=new();
    private readonly HashSet<Owner> closed=new();

    private Driver(byte[] parent,byte[] modules,byte[] delta,string pin)
    {
        graph=new(parent,ModuleModel.Parent);
        heads=new(modules,ModuleModel.Pin);
        projection=new(delta,pin);
    }

    private static Owner Key(JsonElement scope)
    {
        string Part(JsonElement v)
        {
            if (v.ValueKind==JsonValueKind.Number) return "i"+v.GetInt64();
            string? s=v.GetString();
            Require(!string.IsNullOrEmpty(s),"scope member");
            return "s"+s;
        }
        Require(scope.GetArrayLength()==4,"scope");
        return new(Part(scope[0]),Part(scope[1]),Part(scope[2]),Part(scope[3]));
    }

    private static Signal? ReadSignal(JsonElement raw)
    {
        if (raw.ValueKind==JsonValueKind.Null) return null;
        Fields(raw,"goal","age","confirmed","covered");
        return new(raw.GetProperty("goal").GetInt32(),raw.GetProperty("age").GetDouble(),
                   raw.GetProperty("confirmed").GetBoolean(),raw.GetProperty("covered").GetBoolean());
    }

    private object[] Probes(JsonElement probes,RecallGraph.Output result)
    {
        return probes.EnumerateArray().Select(p=>{
            Fields(p,"node","local");
            int node=p.GetProperty("node").GetInt32();
            var local=p.GetProperty("local");
            Require((uint)node<result.G.Length && local.GetArrayLength()==4,"probe");
            double Head(int k)=>heads.Score(k,result.Fused,result.G[node],Vector(local[k],8));
            return (object)new {node,space=Head(0),cooperation=Head(1),state=Head(2),interaction=Head(3)};
        }).ToArray();
    }

    private string Process(JsonElement row)
    {
        JsonElement Get(string k)=>row.GetProperty(k);
        T Read<T>(string k)=>Get(k).Deserialize<T>()!;
        var scope=Get("scope");
        Owner id=Key(scope);
        Require(!closed.Contains(id),"released scope");
        books.TryGetValue(id,out var book);
        if (row.TryGetProperty("op",out var op))
        {
            Fields(row,"op","scope");
            Require(op.GetString()=="release" && book!=null,"release");
            book!.Release(id);
            books.Remove(id);
            previous.Remove(id);
            closed.Add(id);
            return JsonSerializer.Serialize(new {scope,released=true});
        }
        string mode="guarded";
        bool commit=true;
        var names=new List<string>{"scope","now","ids","at","own","signal","x","links","scene",
                                   "extra","old","legal","mask","keep","probes"};
        if (row.TryGetProperty("mode",out var m)) { names.Add("mode"); mode=m.GetString()!; }
        else if (row.TryGetProperty("enabled",out var on)) { names.Add("enabled"); mode=on.GetBoolean() ? "guarded":"off"; }
        if (row.TryGetProperty("commit",out var c)) { names.Add("commit"); commit=c.GetBoolean(); }
        Fields(row,names.ToArray());
        var ids=Read<int[]>("ids");
        var at=Read<int>("at");
        var own=Read<double?[]>("own");
        var signal=ReadSignal(Get("signal"));
        var x=Read<double[][]>("x");
        var scene=Read<double[]>("scene");
        var links=Read<int[][]>("links");
        var extra=Read<double[]>("extra");
        var legal=Read<int[]?>("legal");
        var mask=Read<bool[]?>("mask");
        int? keep=Read<int?>("keep");
        bool hasDomain=legal!=null && mask!=null;
        commit &= hasDomain;
        Require((uint)at<ids.Length && x.Length==ids.Length && own.Length==ids.Length &&
                x.All(r=>r.Length==14) && scene.Length==16 && extra.Length==6,"observation");
        Require(scene[10]==(signal==null ? 0 : 1) &&
                scene[13]==(signal?.Confirmed==true ? 1 : 0) &&
                scene[14]==(signal?.Covered==true ? 1 : 0) &&
                scene[11]==Math.Min(1,(signal?.Age??0)/4),"signal flags");
        for (int i=0;i<ids.Length;i++)
            Require(x[i][10]==(ids[i]==signal?.Goal ? 1 : 0) &&
                    x[i][1]==(own[i].HasValue ? 1 : 0) &&
                    x[i][0]==Math.Min(1,(own[i]??24)/24),"signal or visit mismatch");
        double[] old=Read<double[]?>("old") ?? previous.GetValueOrDefault(id) ?? new double[64];
        if (book==null) books.Add(id,book=new(id));
        var ticket=book.Read(id,Read<double>("now"),ids,ids[at],own,signal);
        string response;
        RecallGraph.Output y;
        try
        {
            var rows=ticket.Rows;
            var view=ReadGate.Filter(mode,rows,x,links,scene,at,keep,legal,mask);
            var addition=projection.Project(view.Used,true);
            y=graph.Forward(x,links,scene,extra,old,addition);
            int? choice=hasDomain ? Selector.Pick(y,legal!,mask!,keep) : null;
            var modules=Probes(Get("probes"),y);
            response=JsonSerializer.Serialize(new {scope,mode,commit,hasDomain,ids,rows,readable=view.Readable,
                used=view.Used,encoded=y.Encoded,u=y.U,addition,first=y.First,nodes=y.G,
                after=y.Hidden,fused=y.Fused,scores=y.Scores,value=y.Value,choice,modules});
        }
        catch { book.Discard(id,ticket); throw; }
        // Only a fully returned, valid decision may advance either personal state.
        if (commit)
        {
            book.Commit(id,ticket);
            previous[id]=y.Hidden;
        }
        else book.Discard(id,ticket);
        return response;
    }

    internal static int Main(string[] args)
    {
        int line=0;
        try
        {
            Require(args.Length==4 || (args.Length==5 && args[4]=="--self-test"),
                    "Recall.dll G1 G2 DELTA SHA [--self-test]");
            var g1=File.ReadAllBytes(args[0]);
            var g2=File.ReadAllBytes(args[1]);
            var d=File.ReadAllBytes(args[2]);
            var driver=new Driver(g1,g2,d,args[3]);
            if (args.Length==5) { Cases.Run(g1,g2,d); return 0; }
            string? input;
            while ((input=Console.ReadLine())!=null)
            {
                line++;
                using var doc=JsonDocument.Parse(input);
                Console.WriteLine(driver.Process(doc.RootElement));
            }
            return 0;
        }
        catch(Exception ex)
        {
            Console.Error.WriteLine($"input {line}: {ex.GetType().Name} {ex.Message}");
            return 1;
        }
    }
}
