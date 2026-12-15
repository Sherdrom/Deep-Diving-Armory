// One instance belongs to one Mind. No engine, sampler service or persistent counter.
internal sealed class G3Policy
{
    internal const string Contract = "1b44721aadfff27581a8af87360ff60f06be220e404f2b4b69a34ee8dbc698a1";
    private readonly System.Collections.Generic.HashSet<(int,int)> cued = new();
    private (string game,string seat,int actor)? owner;
    private int draws;

    private static double Uniform(string tag,string seat,int n)
    {
        string key=FormattableString.Invariant($"dda-g3-first/1|{tag}|{seat}|{n}");
        var bytes=System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.ASCII.GetBytes(key));
        ulong bits=System.Buffers.Binary.BinaryPrimitives.ReadUInt64BigEndian(bytes)>>12;
        return (bits+0.5)/4503599627370496.0;
    }

    internal object Select(string game,string seat,int actor,int? task,int? seq,int? keep,double? keepScore,
        int? signal,bool confirmed,bool covered,int[] legal,bool[] mask,double[] scores,
        out bool hold,out int index)
    {
        string tag=game.Length<7 ? "" : game.Substring(game.Length-6) switch {
            "-a-0-L"=>"a0","-a-1-L"=>"a1","-b-0-L"=>"b0","-b-1-L"=>"b1",_=>""};
        if (tag=="" || seat is not ("h0" or "h1") || actor<=0 ||
            owner.HasValue && owner.Value!=(game,seat,actor) || legal.Length>64 ||
            legal.Length!=mask.Length || legal.Length!=scores.Length ||
            keep.HasValue!=keepScore.HasValue || keep.HasValue &&
            (!task.HasValue || !seq.HasValue || !double.IsFinite(keepScore!.Value)))
            throw new InvalidOperationException("G3 identity/domain");
        // Arm -1 is the current task. It precedes the original legal array in both orders.
        hold=keep.HasValue;
        index=-1;
        double best=keepScore??double.NegativeInfinity;
        int patrol=0,investigate=0;
        var rooms=new System.Collections.Generic.HashSet<int>();
        for (int i=0;i<legal.Length;i++)
        {
            if (!rooms.Add(legal[i]) || !double.IsFinite(scores[i]) || (mask[i] && keep==legal[i]))
                throw new InvalidOperationException("G3 invalid candidate");
            if (!mask[i]) continue;
            if (legal[i]==signal) investigate++; else patrol++;
            if (scores[i]>best) { best=scores[i]; index=i; hold=false; }
        }
        int count=patrol+investigate+(keep.HasValue?1:0);
        if (count==0 && legal.Length!=0)
            throw new InvalidOperationException("nonempty_domain_without_choice");
        owner=(game,seat,actor);
        string reason=count==0 ? "empty" : count==1 ? "forced" : !keep.HasValue ? "open" :
            confirmed && !covered && signal!=keep && investigate==1 && cued.Add((task!.Value,seq!.Value))
            ? "cue" : "greedy";
        int? draw=null;
        double? u=null;
        double? pKeep=keep.HasValue ? 0d : null;
        var p=new double[legal.Length];
        if (reason is "open" or "cue")
        {
            draw=checked(++draws);
            u=Uniform(tag,seat,draw.Value);
            double top=keepScore??double.NegativeInfinity;
            for (int i=0;i<p.Length;i++) if (mask[i])
            {
                p[i]=scores[i]-Math.Log(legal[i]==signal ? investigate : patrol);
                top=Math.Max(top,p[i]);
            }
            if (keepScore.HasValue) pKeep=Math.Exp(keepScore.Value-top);
            double sum=pKeep??0;
            for (int i=0;i<p.Length;i++) if (mask[i]) sum+=p[i]=Math.Exp(p[i]-top);
            pKeep/=sum;
            double cdf=pKeep??0;
            hold=cdf>u.Value;
            index=-1;
            bool found=hold;
            for (int i=0;i<p.Length;i++) if (mask[i])
            {
                p[i]/=sum;
                if (found) continue;
                index=i;
                cdf+=p[i];
                found=cdf>u.Value;
            }
        }
        else if (hold) pKeep=1;
        else if (index>=0) p[index]=1;
        double? chosenProb=hold ? pKeep : index<0 ? null : p[index];
        if (count!=0 && !(chosenProb>0 && chosenProb<=1))
            throw new InvalidOperationException("G3 invalid probability");
        return new {schema="intent-behavior/1",contract=Contract,tag,reason,draw,u,pKeep,p,chosenProb,
                    logProb=chosenProb.HasValue ? Math.Log(chosenProb.Value) : (double?)null};
    }
}
