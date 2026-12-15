#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using static DDA.Research.Intent.Wire;

namespace DDA.Research.Intent;

// All four values are opaque. The stream decoder tags strings and integers differently.
internal readonly record struct Owner(string Game,string Seat,string Actor,string Life);
internal sealed record Signal(int Goal,double Age,bool Confirmed,bool Covered);

internal sealed class PersonalRecall
{
    internal const double Horizon=4, Epsilon=1e-5;
    private readonly Owner owner;
    private readonly record struct Entry(double When,bool Covered);
    private Dictionary<int,Entry> committed=new();
    private sealed record Pending(Preview View,double Now,Dictionary<int,Entry> Book);
    private Pending? pending;
    private double last;
    private bool closed;

    internal sealed class Preview
    {
        private readonly int[] ids;
        private readonly double[][] rows;
        internal Preview(int[] ids,double[][] rows)
        {
            this.ids=(int[])ids.Clone();
            this.rows=rows;
        }
        internal int[] Nodes => (int[])ids.Clone();
        internal double[][] Rows => rows.Select(row=>(double[])row.Clone()).ToArray();
    }

    internal PersonalRecall(Owner id)
    {
        Require(!string.IsNullOrEmpty(id.Game) && !string.IsNullOrEmpty(id.Seat) &&
                !string.IsNullOrEmpty(id.Actor) && !string.IsNullOrEmpty(id.Life),"owner");
        owner=id;
    }

    private void Check(Owner id) => Require(!closed && id==owner,"wrong or closed life");
    private static bool Age(double v) => double.IsFinite(v) && v>=0;

    // Here and Goal are room IDs. No ID passes through a numeric feature column.
    internal Preview Read(Owner id,double now,int[] ids,int here,double?[] visits,Signal? signal)
    {
        Check(id);
        Require(Age(now) && now>=last,"clock");
        Require(ids.Length==visits.Length && ids.Contains(here) &&
                ids.All(i=>i>0) && ids.Distinct().Count()==ids.Length,"rooms");
        Require(visits.All(v=>!v.HasValue || Age(v.Value)),"visit");
        Require(signal==null || (signal.Goal>0 && Age(signal.Age)),"signal");
        var book=new Dictionary<int,Entry>();
        var rows=new double[ids.Length][];
        for (int i=0;i<ids.Length;i++)
        {
            int room=ids[i];
            double? visit=visits[i];
            bool Valid(double age) => room!=here && age>=0 && age<Horizon &&
                (!visit.HasValue || visit.Value>age+Epsilon);
            rows[i]=new double[2];
            bool current=signal!=null && signal.Goal==room;
            bool keep=committed.TryGetValue(room,out var prior) && Valid(now-prior.When);
            if (keep)
            {
                book[room]=prior;
                // A fresh, even unconfirmed, report already has its own G1 channel.
                if (!current || signal!.Age>=Horizon)
                {
                    double r=1-(now-prior.When)/Horizon;
                    rows[i][0]=r;
                    if (prior.Covered) rows[i][1]=r;
                }
            }
            if (current && signal!.Confirmed && Valid(signal.Age))
            {
                double when=now-signal.Age;
                if (!keep || when>prior.When+Epsilon) book[room]=new(when,signal.Covered);
            }
        }
        var view=new Preview(ids,rows);
        pending=new(view,now,book);
        return view;
    }

    private Pending Take(Owner id,Preview ticket)
    {
        Check(id);
        var transaction=pending;
        Require(transaction!=null && ReferenceEquals(transaction.View,ticket),"stale preview");
        pending=null;
        return transaction!;
    }

    internal void Commit(Owner id,Preview ticket)
    {
        var change=Take(id,ticket);
        committed=change.Book;
        last=change.Now;
    }
    internal void Discard(Owner id,Preview ticket) => Take(id,ticket);

    internal void Release(Owner id)
    {
        Check(id);
        committed.Clear();
        pending=null;
        closed=true;
    }
}

internal sealed class RecallProjection
{
    internal const string Pin="f0f2230c4ffe9fcbf96063cf0ffbb09a560bbe155300b692a95dd6ec87b66b9f";
    private readonly double[][] weights;

    internal RecallProjection(byte[] bytes,string digest)
    {
        Require(digest==Pin && bytes.Length==1578 && bytes[^1]==10 &&
            Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==digest,"recall SHA");
        using var doc=JsonDocument.Parse(bytes);
        var root=doc.RootElement;
        Fields(root,"schema","origin","parent","modules","columns","projection");
        Require(root.GetProperty("schema").GetString()=="patrol-recall/1" &&
                root.GetProperty("origin").GetString()=="synthetic-recall/1" &&
                root.GetProperty("parent").GetString()==ModuleModel.Parent &&
                root.GetProperty("modules").GetString()==ModuleModel.Pin &&
                root.GetProperty("columns").EnumerateArray().Select(v=>v.GetString())
                    .SequenceEqual(new[]{"remaining","remainingWhenCovered"}),"recall contract");
        weights=root.GetProperty("projection").EnumerateArray().Select(r=>Vector(r,2)).ToArray();
        Require(weights.Length==32 && weights.All(r=>r.All(v=>Math.Abs(v)<=32)),"recall shape or range");
    }

    // Arithmetic control only. No alternative model bytes can be installed.
    private RecallProjection() => weights=Enumerable.Range(0,32).Select(_=>new double[2]).ToArray();
    internal static RecallProjection ZeroControl() => new();

    internal double[][] Project(double[][] rows,bool enabled)
    {
        var output=new double[rows.Length][];
        for (int i=0;i<rows.Length;i++)
        {
            var m=rows[i];
            Require(m.Length==2 && m[0] is >=0 and <=1 && (m[1]==0 || m[1]==m[0]),"recall columns");
            var a=output[i]=new double[32];
            if (enabled)
                for (int j=0;j<a.Length;j++)
                    a[j]=weights[j][0]*m[0]+weights[j][1]*m[1];
        }
        return output;
    }
}

// This object has no write channel to the book, masks, graph, tasks or model weights.
internal static class ReadGate
{
    internal sealed record View(bool[] Readable,double[][] Used);
    internal static View Filter(string mode,double[][] rows,double[][] x,int[][] links,
        double[] scene,int here,int? keep,int[]? legal,bool[]? mask)
    {
        int n=x.Length;
        Require(mode is "off" or "guarded" or "raw","read mode");
        Require(n>0 && rows.Length==n && links.Length==n && (uint)here<n &&
            scene.Length==16 && x.All(v=>v.Length==14) &&
            links.All(edges=>edges.All(k=>(uint)k<n)) &&
            (!keep.HasValue || (uint)keep.Value<n),"read shape");
        Require(scene[0]==(keep.HasValue ? 1 : 0) && scene[8] is 0 or 1 &&
            scene[10] is 0 or 1 && x.All(v=>v[10] is 0 or 1 && v[5] is 0 or 1 &&
                v[4] is >=0 and <=1 && v[6] is >=0 and <=1) &&
            x.Count(v=>v[10]==1)==scene[10],"scene flags");
        Require(rows.All(v=>v.Length==2 && v[0] is >=0 and <=1 && (v[1]==0 || v[1]==v[0])),"preview rows");
        for (int i=0;i<n;i++)
            Require(x[i][8]==(i==here ? 1 : 0) && x[i][9]==(i==keep ? 1 : 0),"scene identity");
        if (legal==null || mask==null)
            return new(new bool[n],rows.Select(_=>new double[2]).ToArray());
        var allowed=new bool[n];
        Require(legal.Length<=64 && legal.Length==mask.Length &&
                legal.All(i=>(uint)i<n) && legal.Distinct().Count()==legal.Length,"domain");
        for (int j=0;j<legal.Length;j++)
        {
            int i=legal[j];
            allowed[i]=mask[j] && i!=keep;
        }
        var read=new bool[n];
        if (mode=="raw") Array.Fill(read,true);
        if (mode=="guarded" && !keep.HasValue && scene[8]==0 && scene[10]==0 &&
            allowed.Count(v=>v)>=2)
        {
            // Use G1's observed inverseHops, not a second navigation query.
            for (int j=0;j<n;j++)
                read[j]=allowed[j] && j!=here && x[j][6]>=1d/6 && !(x[j][5]==1 && x[j][4]<1);
        }
        return new(read,rows.Select((v,i)=>read[i] ? (double[])v.Clone() : new double[2]).ToArray());
    }
}
