// Projected into the isolated DDA.Research.Intent unit. The head has no actor or history API.
internal sealed class ModuleModel
{
    internal const string Pin="4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd";
    internal const string Parent="2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688";
    internal static readonly string[] Names={"space","cooperation","state","interaction"};
    private static readonly string[] Columns={
        "localX localY absX absY travel links hops clearance",
        "ownAge peerAge peerKnown claimAge claimKnown inverseHops confirmed covered",
        "vitality vitalityKnown oxygen oxygenKnown distance inverseHops blocked confirmed",
        "vitality vitalityKnown oxygen oxygenKnown dx absDy up progress"
    };

    private sealed record Head(double[][] Hidden,double[] Score);
    private readonly Head[] heads=new Head[4];

    internal ModuleModel(byte[] bytes,string sha)
    {
        Wire.Require(sha==Pin && bytes.Length==141134 && bytes[^1]==10 &&
            Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==sha,"module SHA");
        using var document=JsonDocument.Parse(bytes);
        var root=document.RootElement;
        Wire.Fields(root,"schema","origin","parent","heads");
        Wire.Require(root.GetProperty("schema").GetString()=="patrol-modules/1" &&
            root.GetProperty("origin").GetString()=="synthetic-modules/1" &&
            root.GetProperty("parent").GetString()==Parent,"module parent");
        var named=root.GetProperty("heads");
        Wire.Fields(named,Names);
        for (int i=0;i<heads.Length;i++)
        {
            var h=named.GetProperty(Names[i]);
            Wire.Fields(h,"features","hidden","score");
            Wire.Require(h.GetProperty("features").EnumerateArray().Select(v=>v.GetString())
                .SequenceEqual(Columns[i].Split(' ')),"module columns");
            var hidden=h.GetProperty("hidden");
            var score=h.GetProperty("score");
            Wire.Require(hidden.GetArrayLength()==16 && score.GetArrayLength()==1,"module shape");
            heads[i]=new(hidden.EnumerateArray().Select(v=>Wire.Vector(v,105)).ToArray(),Wire.Vector(score[0],17));
        }
    }

    internal double Score(int slot,double[] f,double[] g,double[] local)
    {
        Wire.Require(f.Length==64 && g.Length==32 && local.Length==8 &&
            local.All(v=>Math.Abs(v)<=1),"module input");
        var head=heads[slot];
        double result=head.Score[16];
        for (int i=0;i<16;i++)
        {
            var row=head.Hidden[i];
            double v=row[104];
            for (int j=0;j<64;j++) v+=row[j]*f[j];
            for (int j=0;j<32;j++) v+=row[64+j]*g[j];
            for (int j=0;j<8;j++) v+=row[96+j]*local[j];
            result+=head.Score[i]*Math.Tanh(v);
        }
        Wire.Require(double.IsFinite(result),"module score");
        return result;
    }
}
