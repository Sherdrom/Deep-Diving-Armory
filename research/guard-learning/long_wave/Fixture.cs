using System;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

// BCL-only. Compiled separately with the three projected policy/barrier units.
internal static class Resident {
    internal static void Check(bool ok,string why) { if(!ok)throw new Exception(why); }
    internal static string Hash(byte[] raw)=>Residual.Hash(raw);
    static void Main() {
        using var input=JsonDocument.Parse("{\"packet\":{\"rows\":[{\"values\":[0,1,0,1,0,0.2]},{\"values\":[1,0,0,0.5,1,0.6]}]}}");
        for(int i=0;i<4;i++) {
            using var doc=JsonDocument.Parse(File.ReadAllBytes($"packet{i}.json"));
            string game=doc.RootElement.GetProperty("game").GetString();
            var policy=new HotPolicy(game,i);
            policy.Choose(input.RootElement,i,new {},(k,data)=>
                Console.WriteLine(JsonSerializer.SerializeToElement(data).GetProperty("sample").GetRawText()));
            string marker=$"pair{i}.ready",answer=$"pair{i}.open";
            var reply=Task.Run(()=>{
                while(!File.Exists(marker)) System.Threading.Thread.Sleep(2);
                string stamp=Hash(Encoding.UTF8.GetBytes($"{Environment.ProcessId}:BCL-only:{game}"));
                Check(stamp==File.ReadAllText(marker),"wrong stamp");
                File.WriteAllText("answer",JsonSerializer.Serialize(stamp));
                File.Move("answer",answer);
            });
            PairGate.Join(game,i);
            reply.GetAwaiter().GetResult();
        }
    }
}
