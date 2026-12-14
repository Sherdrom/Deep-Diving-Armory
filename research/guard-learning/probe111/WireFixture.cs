using System;
using System.IO;
using System.Text.Json;

static class WireFixture
{
    static void Main()
    {
        byte[] policy=File.ReadAllBytes("policy.json");
        byte[] state=File.ReadAllBytes("state.json");
        byte[] old=File.ReadAllBytes("original.json");
        Session111 session=null;
        string line;
        while ((line=Console.ReadLine())!=null) {
            using var doc=JsonDocument.Parse(line);
            var q=doc.RootElement;
            if(q.GetProperty("reset").GetBoolean())
                session=new Session111(policy,state,old,q.GetProperty("game").GetString());
            var r=session.Choose(q.GetProperty("wire").GetString(),q.GetProperty("seat").GetString(),
                q.GetProperty("seq").GetInt32(),q.GetProperty("frame").GetInt32(),q.GetProperty("origin").GetInt32(),
                q.GetProperty("legal").Deserialize<int[]>());
            Console.WriteLine(JsonSerializer.Serialize(r));
        }
    }
}
