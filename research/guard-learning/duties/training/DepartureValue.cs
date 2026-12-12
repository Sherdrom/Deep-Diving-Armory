using System.Text.Json;

internal static partial class RouteTraining
{
    private sealed class ReplyCell
    {
        public int[] Joint { get; }=new int[8];
        public double[] Expected { get; }=new double[3];

        internal void Record(params Observation[] runs)
        {
            int mask=0;
            for (int i=0;i<runs.Length;i++)
            {
                if (runs[i].When<NoMarker.Length) mask|=1<<i;
                Expected[i]+=runs[i].Probability;
            }
            Joint[mask]++;
        }
    }

    private static void ExplainDeparture(Dictionary<string,int[][]> maps,Dictionary<string,Move[]> profiles,
        CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        if (schedule.Variant!=3) throw new InvalidDataException("Only the selected departure is paired");
        int[][] loop=[[1,2,4],[0,3],[0,3],[1,2],[0]];
        if (CoveragePatrol.Beyond(loop,0,1)!=3 || CoveragePatrol.Beyond(loop,0,4)!=1)
            throw new InvalidDataException("Incorrect treatment of loops or return to origin");
        var jobs=maps.ToArray();
        var output=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph)=jobs[i];
            var prior=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var reply=Shared(prior,3);
            var cases=Cases(new() { [name]=graph },2170301,2048,mixRanges:true)
                .Where(c=>c.Duo && c.Radio).ToArray();
            var rows=output[i]=new();
            foreach (string profile in Speeds)
            {
                var cells=new SortedDictionary<(int space,int move),ReplyCell>();
                foreach (var c in cases)
                {
                    var judge=new MarkerReferee(c.Map,c.Start);
                    Departure a=new(), b=new(), d=new();
                    var baseline=Measure(c,judge,profiles[profile],true,prior,departure:a);
                    var full=Measure(c,judge,profiles[profile],true,reply,departure:b);
                    var head=Measure(c,judge,profiles[profile],true,reply,1,departure:d);
                    if (a.Received!=0 || b.Changed!=1 || d.Changed!=1 || b.Original!=d.Original
                        || a.Arrivals!=b.Arrivals || a.Arrivals!=d.Arrivals)
                        throw new InvalidDataException("Unpaired departure");
                    int size=CoveragePatrol.Beyond(graph,c.Start,b.Exit)-CoveragePatrol.Beyond(graph,c.Start,b.Original);
                    var k=(Math.Sign(size),b.Arrivals);
                    if (!cells.TryGetValue(k,out var cell)) cells[k]=cell=new();
                    cell.Record(baseline,full,head);
                }
                foreach (var (k,cell) in cells)
                    rows.Add(JsonSerializer.Serialize(new {name,profile,k.space,k.move,
                        joint=cell.Joint,expected=cell.Expected}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
