global using System.Security.Cryptography;
global using System.Text.Json;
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
