// Appended to the isolated Intent unit. Pure BCL inference, no access to an actor or global clock.
internal sealed class GraphModel
{
    internal const int Width = 64;
    private const string Extra = "vitality vitalityKnown oxygen oxygenKnown legalCount anyFreshClaim ammoRatio isSniper isHeavy isGrenadier isMedic isAssault waterSafe";
    private const string Nodes = "ownAge ownKnown peerAge peerKnown claimAge claimKnown inverseHops degree here goal clue width height distance water fire breach combatHeat";
    private const string Scene = "ongoing timeLeft elapsed gap progressKnown progress pathKnown blocked final interval clueKnown clueAge duration confirmed covered issued";

    private sealed class Layer
    {
        private readonly double[][] weights;
        internal Layer(JsonElement layers, string name, int inputs, int outputs)
        {
            var matrix = layers.GetProperty(name);
            Wire.Require(matrix.GetArrayLength()==outputs, "graph layer "+name);
            weights = matrix.EnumerateArray().Select(row=>Wire.Vector(row,inputs+1)).ToArray();
            Wire.Require(weights.All(row=>row.All(x=>Math.Abs(x)<=32)), "graph parameters");
        }

        internal double[] Run(double[] x, bool linear=false, bool sigmoid=false)
        {
            Wire.Require(x.Length+1==weights[0].Length,"graph width");
            var y = new double[weights.Length];
            for (int i=0;i<weights.Length;i++)
            {
                var row = weights[i];
                double s = row[^1];
                for (int k=0;k<x.Length;k++) s += row[k]*x[k];
                y[i] = linear ? s : sigmoid ? 1/(1+Math.Exp(-s)) : Math.Tanh(s);
            }
            return y;
        }
    }

    private readonly Layer encoder1,encoder2,graphContext,neighbor1,neighbor2,update,reset,proposal,
                           fusion,actor,score,critic,value;
    internal GraphModel(byte[] bytes,string pin)
    {
        Wire.Require(bytes.Length is >0 and <=4194304 && bytes[^1]==10 &&
            Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==pin,"graph SHA");
        using var doc = JsonDocument.Parse(bytes);
        var root = doc.RootElement;
        Wire.Fields(root,"schema","nodes","scene","origin","extra","layers");
        Wire.Require(root.GetProperty("schema").GetString()=="patrol-graph/4" &&
            root.GetProperty("origin").GetString()=="synthetic-navigation/4" &&
            root.GetProperty("nodes").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(Nodes.Split(' ')) &&
            root.GetProperty("scene").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(Scene.Split(' ')) &&
            root.GetProperty("extra").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(Extra.Split(' ')),
            "graph ABI");
        var p = root.GetProperty("layers");
        Wire.Fields(p,"encoder1","encoder2","graphContext","neighbor1","neighbor2","update","reset",
                    "proposal","fusion","actor","score","critic","value");
        encoder1 = new(p,"encoder1",83,128);
        encoder2 = new(p,"encoder2",128,64);
        graphContext = new(p,"graphContext",64,16);
        neighbor1 = new(p,"neighbor1",68,32);
        neighbor2 = new(p,"neighbor2",64,32);
        update = new(p,"update",128,64);
        reset = new(p,"reset",128,64);
        proposal = new(p,"proposal",128,64);
        fusion = new(p,"fusion",160,64);
        actor = new(p,"actor",116,32);
        score = new(p,"score",32,1);
        critic = new(p,"critic",64,32);
        value = new(p,"value",32,1);
    }

    private static double[] Join(params double[][] xs)
    {
        var result = new double[xs.Sum(x=>x.Length)];
        int offset = 0;
        foreach (var x in xs) { x.CopyTo(result,offset); offset += x.Length; }
        return result;
    }

    private static double[] Mean(double[][] x, int[] ids)
    {
        var mean = new double[x[0].Length];
        foreach (int i in ids)
            for (int j=0;j<mean.Length;j++) mean[j]+=x[i][j]/ids.Length;
        return mean;
    }

    private static double[][] Aggregate(Layer layer,double[][] x,int[][] links)
    {
        var output = new double[x.Length][];
        for (int i=0;i<x.Length;i++) output[i] = layer.Run(Join(x[i],Mean(x,links[i])));
        return output;
    }

    internal sealed record Output(double[] Scores, double[] Hidden, double Value, double[] Fused, double[][] G);

    internal Output Forward(double[][] x,int[][] links,double[] scene,double[] extra,double[] previous)
    {
        int n = x.Length;
        Wire.Require(n>0 && links.Length==n &&
            links.All(row=>row.All(id=>(uint)id<n) && row.Length==row.Distinct().Count()) &&
            x.All(row=>row.Length==18 && row.All(v=>v is >=0 and <=1)) &&
            x.All(row=>row[8] is 0 or 1 && row[9] is 0 or 1) &&
            extra.Length==13 && extra.All(v=>v is >=0 and <=1) &&
            scene.Length==16 && scene.All(v=>Math.Abs(v)<=1) &&
            previous.Length==Width && previous.All(v=>Math.Abs(v)<=1),"graph input");
        int[] region = Enumerable.Range(0,n).Where(i=>x[i][6]>0 || x[i][8]>0).ToArray();
        int here = Enumerable.Range(0,n).Single(i=>x[i][8]==1);
        int goal = Enumerable.Range(0,n).Where(i=>x[i][9]==1).DefaultIfEmpty(-1).Single();
        double[] Pool(double[][] a) => Join(a[here],Mean(a,region),goal<0 ? new double[a[0].Length] : a[goal]);
        var enc = encoder2.Run(encoder1.Run(Join(scene,Pool(x),extra)));
        var context = graphContext.Run(enc);
        var nodes = x.Select(row=>Join(row,context)).ToArray();
        var g = Aggregate(neighbor2,Aggregate(neighbor1,nodes,links),links);

        // The recurrence and the message passing share the encoder, never one another.
        var both = Join(enc,previous);
        var z = update.Run(both,sigmoid:true);
        var r = reset.Run(both,sigmoid:true);
        for (int j=0;j<Width;j++) r[j]*=previous[j];
        var h = proposal.Run(Join(enc,r));
        for (int j=0;j<Width;j++) h[j]=previous[j]+z[j]*(h[j]-previous[j]);
        var fused = fusion.Run(Join(h,Pool(g)));
        var scores = new double[n];
        for (int i=0;i<n;i++)
        {
            double[] flags = {x[i][9],x[i][10]*(1-x[i][9])};
            scores[i]=score.Run(actor.Run(Join(fused,g[i],x[i],flags)),linear:true)[0];
        }
        double v = value.Run(critic.Run(fused),linear:true)[0];
        return new Output(scores,h,v,fused,g);
    }
}
