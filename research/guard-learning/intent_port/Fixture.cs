// BCL-only probes. Never part of the projected assembly.
#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using DDA.Research.Intent;

namespace DDA.EnemyAI;

internal static class FixtureObserver
{
    static void Check(bool ok)
    {
        if (!ok) throw new Exception("observer fixture failed");
    }
    internal static void Reject(Action action)
    {
        try { action(); }
        catch (FormatException) { return; }
        catch (InvalidOperationException) { return; }
        throw new Exception("accepted invalid sequence");
    }

    static void Test(IntentModel model)
    {
        var first = new Turn("one","h0",4,1,10);
        var m = new IntentMemory(model,"one");
        var p = m.Enter(first);
        Check(p.x.All(x=>x==0) && p.Probability("move") is >= 0 and <= 1);
        var h = (double[])p.h.Clone();
        p.h[0] = 1234567;
        p.x[1] = 456;
        p.logits.Clear();
        Reject(()=>m.Enter(first));
        Reject(()=>m.Complete(first with {Seat="h1"},true,30,1,null));
        Reject(()=>m.Complete(first with {Origin=40},false,20,0,null));
        Reject(()=>m.Complete(first,true,20,65,null));
        Reject(m.Close);
        var values = new[]{.2,.5,.8,.25,1,.4};
        m.Complete(first,true,20,4,values);
        values[0] = 1;
        Reject(()=>m.Complete(first,true,20,4,values));
        var second = new Turn("one","h0",5,2,10);
        var q = m.Enter(second);
        Check(q.x[10] == .2 && q.h.SequenceEqual(model.Forward(q.x,h).hidden));
        m.Complete(second,false,null,0,null);
        m.Death("one","h0",6);
        Reject(()=>m.Enter(second with {Frame=7,Call=3}));
        Reject(()=>m.Enter(first with {Game="other",Seat="h1"}));
        var peer = first with {Frame=7,Seat="h1"};
        Check(m.Enter(peer).x.All(x=>x==0));
        m.Complete(peer,true,null,0,null);
        m.Close();
        Reject(()=>m.Enter(first));
        var next = new IntentMemory(model,"two");
        Check(next.Enter(first with {Game="two"}).h.SequenceEqual(h));
        next.Complete(first with {Game="two"},false,null,0,null);
        next.Close();
    }

    static void Mask(string file,RouteIntent expected)
    {
        byte[] bytes = File.ReadAllBytes(file);
        var model = new IntentModel(bytes,Resident.Hash(bytes));
        var s = new IntentMemory(model,"mask");
        var t = new Turn("mask","h0",7,1,1);
        s.Enter(t);
        Check(s.Choose(t,true,true,false,true)==RouteIntent.Legacy);
        s.Complete(t,true,20,1,new double[]{0,1,0,1,.8,.4});
        var next = t with {Call=2,Frame=8};
        var output = s.Enter(next);
        output.logits["renew"] = expected==RouteIntent.Renew ? -3 : 3;
        output.x[3] = 1;
        Check(s.Choose(next,true,true,false)==RouteIntent.Legacy);
        for (int bits=0; bits<8; bits++)
            Check(s.Choose(next,(bits&1)!=0,(bits&2)!=0,(bits&4)!=0,true)
                  ==(bits==3 ? expected : RouteIntent.Legacy));
        Check(s.Choose(next with {Seat="h1"},true,true,false,true)==RouteIntent.Legacy);
        s.Complete(next,false,20,0,null);
        Check(s.Choose(next,true,true,false,true)==RouteIntent.Legacy);
        var arrived = next with {Call=3,Origin=20};
        s.Enter(arrived);
        Check(s.Choose(arrived,true,true,false,true)==RouteIntent.Legacy);
        s.Complete(arrived,true,0,0,null);
        // A zero-valued sentinel from an empty rank isn't a current assignment.
        var empty = arrived with {Call=4, Frame=9};
        s.Enter(empty);
        Check(s.Choose(empty,true,true,false,true)==RouteIntent.Legacy);
        s.Complete(empty,false,null,0,null);
        s.Close();
    }

    static int produced;
    internal static void Install(string root,int index)
    {
        var path = Environment.GetEnvironmentVariable("INTENT_FIXTURE");
        if (path == null) return;
        var bytes = File.ReadAllBytes(path);
        var pin = Environment.GetEnvironmentVariable("INTENT_SHA")!;
        if (index == 0)
        {
            Test(new IntentModel(bytes,pin));
            Mask(path+".negative",RouteIntent.Keep);
            Mask(path+".zero",RouteIntent.Renew);
            Mask(path+".positive",RouteIntent.Renew);
            Mask(path+".absent",RouteIntent.Legacy);
        }
        Action<string> emit = prediction=>{
            var enters = File.ReadLines(Path.Combine(root,"runtime.jsonl"))
                .Count(l=>l.Contains("\"channel\":\"enter\""));
            Check(enters == produced++);
            File.AppendAllText(Path.Combine(root,"shadow.jsonl"),prediction+"\n");
        };
        AppDomain.CurrentDomain.SetData(PatrolBridge.IntentKey,Tuple.Create(bytes,pin,emit));
    }

    internal static void Detached()
    {
        Check(AppDomain.CurrentDomain.GetData(PatrolBridge.IntentKey)==null &&
              typeof(PatrolBridge).GetField("shadow",BindingFlags.Static|BindingFlags.NonPublic)!.GetValue(null)==null);
    }
}
