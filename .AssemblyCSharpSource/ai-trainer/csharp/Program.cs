if (args.Length != 1)
    throw new ArgumentException("Expected the models directory");
byte[] weights = File.ReadAllBytes(Path.Combine(args[0], "g1_model.json"));
using var contract = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(args[0], "g3_contract.json")));
var pins = contract.RootElement;
var graph = new GraphModel(weights, pins.GetProperty("graphModel").GetString());
var modules = new ModuleModel(File.ReadAllBytes(Path.Combine(args[0], "g2_model.json")),
    pins.GetProperty("modulesModel").GetString());
double[] hidden = new double[GraphModel.Width];
while (Console.ReadLine() is string line)
{
    using var input = JsonDocument.Parse(line);
    var row = input.RootElement;
    T Read<T>(string key) => row.GetProperty(key).Deserialize<T>();
    if (row.TryGetProperty("sampling", out var sample))
    {
        Console.WriteLine(JsonSerializer.Serialize(SamplingVectors.Vector(sample)));
        continue;
    }
    if (Read<bool>("reset")) Array.Clear(hidden);
    var y = graph.Forward(Read<double[][]>("x"), Read<int[][]>("links"), Read<double[]>("scene"),
        Read<double[]>("extra"), hidden);
    hidden = y.Hidden;
    var local = Read<double[]>("local");
    var heads = Enumerable.Range(0, 4).Select(i => modules.Score(i, y.Fused, y.G[0], local));
    Console.WriteLine(JsonSerializer.Serialize(new {scores=y.Scores, after=hidden, value=y.Value,
        fused=y.Fused, nodes=y.G, heads}));
}
