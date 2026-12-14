using System;
using System.Text.Json;
static class Fixtures {
    static void Check(bool ok) { if(!ok) throw new Exception("fixture"); }
    static void Reject(Action f) {
        try {f();} catch(FormatException) {return;} catch(System.Collections.Generic.KeyNotFoundException) {return;}
        throw new Exception("accepted negative");
    }
    static void Main(string[] args) {
        var policy=new Policy(System.IO.File.ReadAllBytes(args[0]));
        var port=new Port(policy,"a");
        var legal=new[]{2,3};
        var r=new double[]{1,1,1,0.5,1,0.4};
        var s=new double[]{1,1,1,1,0,0.2};
        string Wire(int call,int seq,int frame,int[] ids,string seat="h0")=>
            JsonSerializer.Serialize(new {context=new {game="a",seat,seq,call,frame,origin=1,legal=ids},
                packet=new {version="route-descriptor/1",rows=Array.ConvertAll(ids,id=>new {id,values=id==2?r:s})}});
        Check(Port.First(new double[]{5,5,1})==0 && Port.First(Array.Empty<double>())==-1);
        Reject(()=>port.Ask("{}", "h0",1,2,1,legal));
        Reject(()=>port.Ask(Wire(2,1,2,legal),"h0",1,2,1,legal));
        Reject(()=>port.Ask(Wire(1,1,2,legal),"h1",1,2,1,legal));
        Reject(()=>port.Ask(Wire(1,1,2,legal),"h0",1,2,1,new[]{3,2}));
        var (ticket,index)=port.Ask(Wire(1,1,2,legal),"h0",1,2,1,legal);
        Check(index==1);
        Reject(()=>port.Consume(ticket with {seat="h1"},index,2));
        Reject(()=>port.Consume(ticket,index,3));
        Reject(()=>port.Consume(ticket,2,2));
        Reject(()=>port.Consume(ticket,-1,2));
        Check(port.Consume(ticket,index,2)==1);
        Reject(()=>port.Consume(ticket,index,2));
        var empty=Array.Empty<int>();
        var (e,j)=port.Ask(Wire(2,2,3,empty),"h0",2,3,1,empty);
        Check(port.Consume(e,j,3)==-1);
        var (one,k)=port.Ask(Wire(3,2,4,new[]{3}),"h0",2,4,1,new[]{3});
        Check(port.Consume(one,k,4)==0);
        Reject(()=>policy.Select(new[]{Array.Empty<double>()}));
        Reject(()=>policy.Select(new[]{new[]{double.NaN,1,1,1,1,1}}));
        Reject(()=>new Policy("{\"schema\":\"ordered-six/1\",\"weights\":[1,2]}"u8.ToArray()));
        var rand=new Random(109);
        for(int m=0;m<200;m++) {
            var rows=new double[m%35][];
            var same=new double[rows.Length];
            for(int i=0;i<rows.Length;i++) {
                var v=rows[i]=new double[]{rand.NextDouble(),1,1,1d/rand.Next(1,7),rand.NextDouble(),.2};
                same[i]=v[0]+4*v[3]+v[4]+.5*v[5];
            }
            Check(policy.Select(rows)==Port.First(same));
        }
        Console.WriteLine("OK 200 linear equivalence, ties, empty, variable width, scope, order, late, replay, invalid inputs");
    }
}
