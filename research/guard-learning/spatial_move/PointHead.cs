// Projected after IntentGate.cs. This head never calls the room chooser or consumes a route draw.
internal sealed class PointHead
{
    internal const int Limit = 64;
    internal const double Radius = 70;
    internal const int FinishFrames = 120;
    private readonly double[] w;

    internal PointHead(byte[] bytes, string pin)
    {
        Wire.Require(Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==pin,"point pin");
        using var document = JsonDocument.Parse(bytes);
        var m = document.RootElement;
        Wire.Fields(m,"schema","name","inputs","memory","width","limit","reduction","hidden","origin","weights");
        Wire.Require(m.GetProperty("schema").GetString()=="spatial-move/1" &&
            m.GetProperty("name").GetString()=="spatial_move" && m.GetProperty("width").GetInt32()==8 &&
            m.GetProperty("limit").GetInt32()==Limit && m.GetProperty("reduction").GetString()=="first-maximum" &&
            m.GetProperty("hidden").GetString()=="tanh" && m.GetProperty("memory").GetString()=="intent.h/16" &&
            m.GetProperty("origin").GetString()=="synthetic-geometry/1" &&
            m.GetProperty("inputs").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(
                new[]{"localX","localY","absX","absY","travel","links","hops","clearance"}),"point version");
        w = Wire.Vector(m.GetProperty("weights"),208);
        Wire.Require(w.All(x=>Math.Abs(x)<=32),"point weights");
    }

    internal static double[] Features(double x, double y, double width, double height, double ax, double ay, int links, int hops)
    {
        Wire.Require(width>0 && height>0 && Math.Abs(x)*2<=width && Math.Abs(y)*2<=height &&
            double.IsFinite(ax) && double.IsFinite(ay) && links>0 && hops>=0,"point geometry");
        double u = 2*x/width, v = 2*y/height;
        return new[] {u,v,Math.Abs(u),Math.Abs(v), Math.Min(1,Math.Sqrt((ax-x)*(ax-x)+(ay-y)*(ay-y))/1500),
                      Math.Min(1,links/4d), Math.Min(1,hops/24d), 1-Math.Max(Math.Abs(u),Math.Abs(v))};
    }

    internal (int chosen, double[] scores) Choose(double[][] rows, double[] memory)
    {
        Wire.Require(rows.Length<=Limit && memory.Length==16 && memory.All(x=>Math.Abs(x)<=1),"point domain");
        double[] scores = new double[rows.Length];
        int chosen = -1;
        for (int i=0; i<rows.Length; i++)
        {
            var row = rows[i];
            Wire.Require(row.Length==8 && row.All(x=>Math.Abs(x)<=1),"point feature");
            for (int j=0; j<8; j++)
            {
                double a = w[192+j];
                for (int k=0; k<8; k++) a += w[j*24+k]*row[k];
                for (int k=0; k<16; k++) a += w[j*24+8+k]*memory[k];
                scores[i] += w[200+j]*Math.Tanh(a);
            }
            if (chosen<0 || scores[i]>scores[chosen]) chosen=i;
        }
        return (chosen,scores);
    }
}
