// Standalone ABI driver for the unchanged GraphModel.cs inference class.
// Wire provides shape/JSON checks only. It never computes a network output.
using System;
using System.Linq;
using System.IO;
using System.Text.Json;

internal static class Wire
{
    internal static void Require(bool ok,string message) {
        if(!ok) throw new ArgumentException(message);
    }
    internal static void Fields(JsonElement obj,params string[] names) {
        Require(obj.EnumerateObject().Select(p=>p.Name).OrderBy(s=>s)
                .SequenceEqual(names.OrderBy(s=>s)),"fields");
    }
    internal static double[] Vector(JsonElement elem,int length) {
        double[] vector=elem.Deserialize<double[]>();
        Require(vector.Length==length && vector.All(double.IsFinite),"row");
        return vector;
    }
}

internal static class Vectors
{
    static void Main(string[] args)
    {
        var model=new GraphModel(File.ReadAllBytes(args[0]),args[1]);
        using var input=JsonDocument.Parse(Console.In.ReadToEnd());
        foreach(var row in input.RootElement.EnumerateArray()) {
            T Read<T>(string k)=>row.GetProperty(k).Deserialize<T>();
            var y=model.Forward(Read<double[][]>("x"),Read<int[][]>("links"),
                    Read<double[]>("scene"),Read<double[]>("extra"),Read<double[]>("old"));
            Console.WriteLine(JsonSerializer.Serialize(new {
                scores=y.Scores,after=y.Hidden,value=y.Value,fused=y.Fused,nodes=y.G
            }));
        }
    }
}
