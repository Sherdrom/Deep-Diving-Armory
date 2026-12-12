using System.Text.Json;

internal static partial class RouteTraining
{
    // Referee only. Hold both blind patrols, the start and the marker class fixed.
    // The combined patrol gives P(either finds the same marker), even for a moving one.
    private readonly record struct MarkerDelta(double Gain,double Loss,int Actual);

    private static MarkerDelta Delta(MarkerReferee judge,Case trial,bool mobile,int[] first,int[] second)
    {
        int actors=trial.Duo ? 2 : 1;
        if (first.Length!=trial.Token.Length*actors || first.Length!=second.Length ||
            !mobile && trial.Token.Any(t=>t!=trial.Token[0]))
            throw new InvalidDataException("Wrong patrol length or marker class");
        if (first.AsSpan().SequenceEqual(second)) return default;
        var combined=new int[2*first.Length];
        bool a=false,b=false;
        for (int i=0;i<first.Length;i++)
        {
            combined[2*i]=first[i];
            combined[2*i+1]=second[i];
            a |= first[i]==trial.Token[i/actors];
            b |= second[i]==trial.Token[i/actors];
        }
        double p=judge.Score(first,actors,trial.Broad,mobile);
        double q=judge.Score(second,actors,trial.Broad,mobile);
        double u=judge.Score(combined,2*actors,trial.Broad,mobile);
        if (u+1e-12<Math.Max(p,q) || u>Math.Min(1,p+q)+1e-12)
            throw new InvalidDataException("Impossible paired marker probability");
        return new(Math.Max(0,u-q),Math.Max(0,u-p),(a?1:0)-(b?1:0));
    }

    private sealed record Margin(int n,int different,int threshold,double mean,double variance,
                                 int gain,int loss,double tie,double pass);

    private static Margin MarkerMargin(MarkerDelta[] cases,int threshold)
    {
        int n=cases.Length;
        if (threshold<1 || threshold>n) throw new InvalidDataException("Wrong paired threshold");
        var mass=new double[2*n+1];
        var next=new double[mass.Length];
        mass[n]=1;
        double mean=0,variance=0;
        int different=0;
        foreach (var (gain,loss,_) in cases)
        {
            if (gain+loss==0) continue;
            double idle=Math.Max(0,1-gain-loss);
            mean+=gain-loss;
            variance+=gain+loss-(gain-loss)*(gain-loss);
            int lo=n-different,hi=n+different;
            Array.Clear(next,lo-1,hi-lo+3);
            for (int k=lo;k<=hi;k++)
            {
                next[k-1]+=mass[k]*loss;
                next[k]+=mass[k]*idle;
                next[k+1]+=mass[k]*gain;
            }
            different++;
            (mass,next)=(next,mass);
        }
        double first=0,second=0;
        for (int k=0;k<mass.Length;k++)
        {
            first+=(k-n)*mass[k];
            second+=Math.Pow(k-n-mean,2)*mass[k];
        }
        if (Math.Abs(mass.Sum()-1)>1e-10 || Math.Abs(first-mean)>1e-8 || Math.Abs(second-variance)>1e-7)
            throw new InvalidDataException("Marker distribution failed moment checks");
        return new(n,different,threshold,mean,variance,cases.Count(v=>v.Actual==1),
            cases.Count(v=>v.Actual==-1),mass[n],mass.Skip(n+threshold).Sum());
    }

    private sealed class OpeningMargins
    {
        private readonly List<MarkerDelta> hand=[],released=[],next=[],prior=[],reply=[];

        internal void Add(MarkerReferee judge,Case trial,int index,List<int[]> traces)
        {
            if (traces.Count!=6 || trial.Broad!=(index/8%4==0) || trial.Duo!=(index/2%2==0)
                || trial.Radio!=(index%5!=0))
                throw new InvalidDataException("Opening arm or generator allocation changed");
            MarkerDelta Compare(int j) => Delta(judge,trial,index%2==0,traces[2],traces[j]);
            if (!trial.Duo) { hand.Add(Compare(0)); released.Add(Compare(1)); }
            else if (trial.Radio)
            {
                next.Add(Compare(3));
                prior.Add(Compare(5));
                reply.Add(Delta(judge,trial,index%2==0,traces[3],traces[5]));
            }
        }

        internal static string Summary(string profile,OpeningMargins[] maps)
        {
            // Enumerating these two draws gives -1, 0, 1, 2 with masses 2, 3, 2, 1 over 8.
            var toy=MarkerMargin([new(.25,.5,-1),new(.5,0,1)],1);
            if (toy.pass!=.375 || toy.tie!=.375 || toy.mean!=.25 || toy.variance!=.9375)
                throw new InvalidDataException("Incorrect count or sign in paired marker distribution");
            var soloHand=MarkerMargin(maps.SelectMany(m=>m.hand).ToArray(),185);
            var soloReleased=MarkerMargin(maps.SelectMany(m=>m.released).ToArray(),185);
            var plan=MarkerMargin(maps.SelectMany(m=>m.next).ToArray(),1);
            var vsPrior=MarkerMargin(maps.SelectMany(m=>m.prior).ToArray(),1);
            var headReply=MarkerMargin(maps.SelectMany(m=>m.reply).ToArray(),1);
            if (Math.Abs(vsPrior.mean-plan.mean-headReply.mean)>1e-8)
                throw new InvalidDataException("Opening and suffix contributions do not sum");
            return JsonSerializer.Serialize(new {profile,soloHand,soloReleased,plan,vsPrior,headReply});
        }
    }
}
