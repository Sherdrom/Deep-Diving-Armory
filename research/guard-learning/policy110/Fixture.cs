using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;

// One policy per process. A bad request poisons the session.
static class Fixture
{
    static int Main(string[] args)
    {
        try {
            var model=new Residual(File.ReadAllBytes(args[0]),args[1]);
            var parent=File.ReadAllBytes(args[2]);
            var sessions=new Dictionary<string,DecisionPort>();
            string line;
            while((line=Console.ReadLine())!=null) {
                using var doc=JsonDocument.Parse(line);
                var r=doc.RootElement;
                Residual.Fields(r,"game","wire","seat","seq","frame","origin","legal","mask","counter");
                string game=r.GetProperty("game").GetString();
                if(!sessions.TryGetValue(game,out var port)) sessions.Add(game,port=new DecisionPort(model,parent,game));
                var result=port.Choose(r.GetProperty("wire").GetString(),r.GetProperty("seat").GetString(),
                    r.GetProperty("seq").GetInt32(),r.GetProperty("frame").GetInt32(),r.GetProperty("origin").GetInt32(),
                    r.GetProperty("legal").Deserialize<int[]>(),r.GetProperty("mask").Deserialize<bool[]>(),
                    r.GetProperty("counter").Deserialize<long?>());
                Console.WriteLine(JsonSerializer.Serialize(result));
            }
            return 0;
        } catch(Exception e) {
            Console.Error.WriteLine(e.GetType().Name+": "+e.Message.Split('\n')[0]);
            return 2;
        }
    }
}
