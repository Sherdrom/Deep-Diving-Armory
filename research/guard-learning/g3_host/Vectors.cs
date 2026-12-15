#if !GRAPH_BCL || SERVER || CLIENT
#error Synthetic vector harness only
#endif
using System;
using System.Text.Json;
using DDA.EnemyAI;

static partial class Hand
{
    static object Vector(JsonElement d)
    {
        T Get<T>(string key)=>d.GetProperty(key).Deserialize<T>()!;
        var sampler=new G3Policy();
        string tag=Get<string>("tag"),seat=Get<string>("seat");
        string game=$"vector-{tag[0]}-{tag.Substring(1)}-L";
        int? keep=Get<int?>("keep");
        int[] legal=Get<int[]>("legal");
        var sig=d.GetProperty("signal");
        bool cue=sig.ValueKind!=JsonValueKind.Null;
        int? signal=cue?sig.GetProperty("goal").GetInt32():null;
        // Reach a prior draw/used cue by public calls only, never set the sampler's fields.
        if(Get<bool>("cueUsed"))
            sampler.Select(game,seat,31,1,2,1,0,2,true,false,new[]{2},new[]{true},new[]{0d},out _,out _);
        for(int i=Get<bool>("cueUsed")?2:1;i<Get<int>("nextDraw");i++)
            sampler.Select(game,seat,31,null,null,null,null,null,false,false,
                new[]{7,8},new[]{true,true},new[]{0d,0d},out _,out _);
        try
        {
            object g3=sampler.Select(game,seat,31,1,2,keep,Get<double?>("keepScore"),signal,
                cue&&sig.GetProperty("confirmed").GetBoolean(),cue&&sig.GetProperty("covered").GetBoolean(),
                legal,Get<bool[]>("mask"),Get<double[]>("scores"),out bool hold,out int pick);
            int? goal=hold ? keep : pick<0 ? null : legal[pick];
            return new {goal,index=hold ? (int?)null : pick,
                        choice=hold?"keep":pick<0?"empty":goal==signal?"investigate":"patrol",g3};
        }
        catch(InvalidOperationException ex){return new {reject=ex.Message};}
    }

    static void Vectors()
    {
        while(Console.ReadLine() is string line)
        {
            using var json=JsonDocument.Parse(line);
            Console.WriteLine(JsonSerializer.Serialize(Vector(json.RootElement)));
        }
    }
}
