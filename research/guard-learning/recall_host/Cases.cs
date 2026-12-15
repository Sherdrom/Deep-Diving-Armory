#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

namespace DDA.Research.Intent;

internal static class Cases
{
    private static readonly List<string> passes=new();
    private static void Check(bool ok,string name)
    {
        if (!ok) throw new InvalidOperationException(name);
        passes.Add(name);
    }
    private static void Reject(Action f,string name)
    {
        try { f(); }
        catch (FormatException) { passes.Add(name); return; }
        throw new InvalidOperationException(name);
    }
    private static bool Zero(double[][] rows)=>rows.All(r=>r.All(v=>v==0));
    private static bool Same(double a,double b)=>BitConverter.DoubleToInt64Bits(a)==BitConverter.DoubleToInt64Bits(b);
    private static bool Same(double[] a,double[] b)=>a.Length==b.Length && a.Zip(b,Same).All(v=>v);

    private static void Memory()
    {
        Owner key=new("g","h0","31","1");
        var m=new PersonalRecall(key);
        int[] ids={101,202,303};
        double?[] visits={0,null,null};
        PersonalRecall.Preview Read(double t,Signal? s=null)=>m.Read(key,t,ids,101,visits,s);
        void Send(double t,Signal? s=null)=>m.Commit(key,Read(t,s));
        var evidence=new Signal(202,.25,true,true);
        var a=Read(2,evidence);
        Check(Zero(a.Rows),"nothing written in preview");
        var b=Read(2);
        Check(Zero(b.Rows),"superseded report invisible");
        Reject(()=>m.Commit(key,a),"stale preview");
        m.Discard(key,b);
        Reject(()=>m.Commit(key,b),"discarded ticket");
        var sent=Read(2,evidence);
        m.Commit(key,sent);
        Reject(()=>m.Commit(key,sent),"double commit");
        var current=Read(2.75);
        Check(current.Rows[1].SequenceEqual(new[]{.75,.75}),"covered and source time");
        current.Rows[1][0]=0;
        current.Nodes[1]=5;
        Check(current.Rows[1][0]==.75 && current.Nodes[1]==202,"by-value preview");
        var clone=new PersonalRecall(key);
        Reject(()=>clone.Commit(key,current),"other session ticket");
        foreach (var other in new[]{key with {Seat="h1"},key with {Actor="33"},
                                    key with {Game="g2"},key with {Life="2"}})
        {
            Reject(()=>m.Read(other,3,ids,101,visits,null),"scope read "+other);
            Reject(()=>m.Commit(other,current),"scope commit "+other);
            Check(Zero(new PersonalRecall(other).Read(other,3,ids,101,visits,null).Rows),"new owner empty "+other);
        }
        Check(Zero(Read(3,new(202,.1,false,false)).Rows),"current suppresses preview");
        Send(3,new(202,1.25,true,false));
        Send(3,new(202,2,true,false));
        Check(Read(3.75).Rows[1].SequenceEqual(new[]{.5,.5}),"same or older never renews");
        var perm=m.Read(key,3.75,new[]{303,101,202},101,new double?[]{null,0,null},null);
        Check(perm.Rows[2][0]==.5 && perm.Rows[1][0]==0,"reordered by id");
        m.Discard(key,perm);
        Check(Zero(Read(5.75).Rows),"exact expiry");
        Check(Read(5.749).Rows[1][0]>0,"discarded expiry has no effect");
        Send(4,new(202,.25,true,false));
        Check(Read(4.75).Rows[1].SequenceEqual(new[]{.75,0d}),"newer report replaces covered");
        visits[1]=1.00002;
        Check(Read(4.75).Rows[1][0]==.75,"visit before report");
        visits[1]=1.000005;
        Send(4.75);
        visits[1]=null;
        Check(Zero(Read(5).Rows),"visit epsilon clears");
        Send(5,evidence);
        m.Commit(key,m.Read(key,5,new[]{101,303},101,new double?[]{0,null},null));
        Check(Zero(Read(5.1).Rows),"removed id cannot reappear");
        Send(5.2,new(303,.1,false,true));
        Send(5.3,new(101,.1,true,true));
        Send(5.4,new(999,.1,true,false));
        Send(5.5,new(202,4,true,false));
        Check(Zero(Read(5.5).Rows),"weak current missing or expired not stored");
        Send(6,evidence);
        var entered=m.Read(key,6.25,ids,202,new double?[]{.25,0,null},null);
        m.Commit(key,entered);
        Check(Zero(Read(6.5).Rows),"entering clears");
        Reject(()=>Read(6),"rollback");
        Reject(()=>Read(double.NaN),"nan clock");
        Reject(()=>Read(7,new(202,-1,true,true)),"negative age");
        Reject(()=>Read(7,new(202,double.PositiveInfinity,true,true)),"infinite age");
        Reject(()=>m.Read(key,7,ids,101,new double?[]{null,-1,null},null),"negative visit");
        Reject(()=>m.Read(key,7,new[]{101,202,202},101,visits,null),"duplicate id");
        var last=Read(8,evidence);
        m.Release(key);
        Reject(()=>m.Commit(key,last),"retired ticket");
        Reject(()=>Read(9),"closed life");
        Reject(()=>m.Release(key),"double release");
    }

    private static void Gate()
    {
        double[][] x=Enumerable.Range(0,9).Select(i=>new double[14]).ToArray();
        int[][] links=Enumerable.Range(0,9).Select(i=>i<7 ? new[]{i+1}:Array.Empty<int>()).ToArray();
        x[0][8]=1;
        for(int i=1;i<8;i++) x[i][6]=1d/i;
        var rows=x.Select(_=>new[]{.75,0.0}).ToArray();
        int[] legal={7,6,8,1,3};
        bool[] mask={true,true,true,true,false};
        var scene=new double[16];
        ReadGate.View Read(string mode="guarded",int? keep=null)=>
            ReadGate.Filter(mode,rows,x,links,scene,0,keep,legal,mask);
        Check(Read().Readable.SequenceEqual(new[]{false,true,false,false,false,false,true,false,false}),
              "six hops, here, missing, masked, order, disconnected");
        Check(Zero(Read("off").Used) && Read("raw").Used[3][0]==.75,"raw isolated");
        Check(Zero(ReadGate.Filter("guarded",rows,x,links,scene,0,null,null,null).Used),"missing mask");
        Check(Zero(ReadGate.Filter("guarded",rows,x,links,scene,0,null,legal,null).Used),"partial domain closed");
        Reject(()=>ReadGate.Filter("guarded",rows,x,links,scene,0,null,legal,new[]{true}),"short mask");
        x[1][5]=.5;
        Reject(()=>Read(),"claim flag must be binary");
        x[1][5]=0;
        x[6][5]=1; x[6][4]=.99;
        Check(!Read().Readable[6] && Read().Readable[1],"fresh claim only its row");
        x[6][4]=1;
        Check(Read().Readable[6],"expired claim");
        scene[8]=1;
        Check(Zero(Read().Used),"final");
        scene[8]=0;
        scene[10]=1;
        Reject(()=>Read(),"missing cue marker");
        x[1][10]=1;
        Check(Zero(Read().Used),"fresh clue anywhere");
        scene[10]=x[1][10]=0;
        scene[0]=1;
        Reject(()=>Read(),"missing keep");
        x[1][9]=1;
        Check(Zero(Read("guarded",1).Used),"legal keep");
        x[1][9]=scene[0]=0;
        Check(Zero(ReadGate.Filter("guarded",rows,x,links,scene,0,null,new[]{1,2},new[]{true,false}).Used),
              "forced new");
        Check(rows[3][0]==.75 && legal[0]==7 && mask[0] && !mask[4],"pure read");
    }

    internal static void Run(byte[] g1,byte[] g2,byte[] d)
    {
        Memory();
        Gate();
        var model=new RecallProjection(d,RecallProjection.Pin);
        var parent=new GraphModel(g1,ModuleModel.Parent);
        var graph=new RecallGraph(g1,ModuleModel.Parent);
        var heads=new ModuleModel(g2,ModuleModel.Pin);
        Reject(()=>new RecallProjection(d,ModuleModel.Pin),"wrong delta pin");
        byte[] changed=(byte[])d.Clone(); changed[17]^=1;
        Reject(()=>new RecallProjection(changed,RecallProjection.Pin),"changed bytes");
        Reject(()=>model.Project(new[]{new[]{.5,.25}},true),"invalid covered value");
        double[][] x={new double[14],new double[14],new double[14]};
        x[0][8]=1;
        x[1][6]=x[2][6]=1;
        int[][] links={new[]{1,2},new[]{0},new[]{0}};
        double[] scene=new double[16],extra=new double[6],h=new double[64],local=new double[8];
        h[1]=.39;
        var expected=parent.Forward(x,links,scene,extra,h);
        double[][] rows={new double[2],new[]{.625,0d},new[]{.2,.2}};
        void Equal(string k,double[][] addition)
        {
            var y=graph.Forward(x,links,scene,extra,h,addition);
            Check(Same(expected.Scores,y.Scores) && Same(expected.Value,y.Value) && Same(expected.Fused,y.Fused)
               && Same(expected.Hidden,y.Hidden) && expected.G.Zip(y.G,Same).All(v=>v),k+" parent bits");
            Check(Enumerable.Range(0,4).All(j=>Same(heads.Score(j,expected.Fused,expected.G[1],local),
                  heads.Score(j,y.Fused,y.G[1],local))),k+" G2 bits");
            Check(Selector.Pick(y,new[]{2,1},new[]{true,true},null)==2 &&
                  Selector.Pick(y,new[]{1,2},new[]{true,true},2)==2 &&
                  Selector.Pick(y,Array.Empty<int>(),Array.Empty<bool>(),null)==null,k+" tie and empty");
        }
        Equal("disabled",model.Project(rows,false));
        Equal("no record",model.Project(x.Select(_=>new double[2]).ToArray(),true));
        Equal("zero weights",RecallProjection.ZeroControl().Project(rows,true));
        var changedGraph=graph.Forward(x,links,scene,extra,h,model.Project(rows,true));
        Check(Same(expected.Hidden,changedGraph.Hidden) && !Same(expected.G[1],changedGraph.G[1]),
              "GRU unchanged with active projection");
        Console.WriteLine(JsonSerializer.Serialize(new {checks=passes.Count,passes}));
    }
}
