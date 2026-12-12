using System.Text.Json;
using DDA.EnemyAI;

internal static partial class RouteTraining
{
    // Exact expectation for the solo generator. A branch is an observation history,
    // shared by every marker trajectory that has not yet been discovered.
    private sealed class SoloBound
    {
        private readonly record struct Value(double Hand, double Best, double Fixed);
        private readonly BlindPlan? plan;
        private readonly bool compile;
        private const int End = ArrivalForecast.Horizon+1;
        private readonly int[][] links;
        private readonly int[,] distance;
        private readonly int[] last;
        private readonly (Move move,double weight)[] moves;
        private readonly double[][] mobile, stationary, cumulative;
        private readonly Value[][] future;
        private double[][] nearbyMoving = [], nearbyFixed = [];
        private double credit;
        private readonly int n;

        internal SoloBound(int[][] graph, Move[] clock, BlindPlan? plan=null, bool compile=false)
        {
            links = graph;
            this.plan = plan;
            this.compile = compile;
            if (graph.Length>256 || graph.Any(g => g.Length>7))
                throw new InvalidDataException("History codes need at most 256 rooms and 7 exits.");
            distance = PatrolRoute.Distances(graph);
            n = links.Length;
            last = new int[n];
            moves = clock.GroupBy(m => m).Select(g => (g.Key,(double)g.Count()/clock.Length)).ToArray();
            mobile = Enumerable.Range(0,End).Select(_ => new double[n]).ToArray();
            stationary = Enumerable.Range(0,End).Select(_ => new double[n]).ToArray();
            cumulative = Enumerable.Range(0,End).Select(_ => new double[End+1]).ToArray();
            future = Enumerable.Range(0,End).Select(_ => new Value[n*End]).ToArray();
        }

        internal (double hand,double best,double actual) Solve(int start, double adjacent = 0, double contactCredit = 0)
        {
            if (!(adjacent>=0 && adjacent<=1)) throw new ArgumentOutOfRangeException(nameof(adjacent));
            var pool = Reachable(links,start);
            int near = pool.Count(i => distance[start,i] is >= 1 and <= 4);
            Array.Clear(stationary[0]);
            Array.Clear(mobile[0]);
            foreach (int i in pool)
            {
                double local = distance[start,i] is >= 1 and <= 4 ? .75/near : 0;
                mobile[0][i] = (1-adjacent)*.5*(.25/pool.Length + local);
                stationary[0][i] = mobile[0][i] + (distance[start,i]==1 ? adjacent/links[start].Length : 0);
            }
            if (!(contactCredit>=0 && contactCredit<=1)) throw new ArgumentOutOfRangeException(nameof(contactCredit));
            credit = contactCredit;
            if (credit>0)
            {
                if (nearbyMoving.Length==0)
                {
                    nearbyMoving = Enumerable.Range(0,End).Select(_ => new double[n]).ToArray();
                    nearbyFixed = Enumerable.Range(0,End).Select(_ => new double[n]).ToArray();
                }
                mobile[0].CopyTo(nearbyMoving[0],0);
                stationary[0].CopyTo(nearbyFixed[0],0);
            }
            var value = Enter(start,0,BlindPlan.Start(start));
            return (value.Hand,value.Best,value.Fixed);
        }

        // Independent survivor distributions. Repeated neighboring visits must
        // not earn another credit. The strict distribution still requires entry.
        private double Hit(int t,int here)
        {
            double exact = stationary[t][here]+mobile[t][here];
            if (credit==0) return exact;
            double near = nearbyFixed[t][here]+nearbyMoving[t][here];
            foreach (int k in links[here]) near += nearbyFixed[t][k]+nearbyMoving[t][k];
            return (1-credit)*exact + credit*near;
        }

        private void Propagate(int u,int here,double[][] moving,double[][] fixedMass,bool neighbors)
        {
            fixedMass[u].CopyTo(fixedMass[u+1],0);
            fixedMass[u+1][here] = 0;
            if (neighbors) foreach (int k in links[here]) fixedMass[u+1][k] = 0;
            var nextMass = moving[u+1];
            Array.Clear(nextMass);
            for (int i=0; i<n; i++)
            {
                double p = moving[u][i];
                if (i==here || p==0 || neighbors && distance[here,i]==1) continue;
                nextMass[i] += .7*p;
                double spread = .3*p/links[i].Length;
                foreach (int next in links[i]) nextMass[next] += spread;
            }
        }

        private Value Enter(int here, int t, ulong key)
        {
            double hit = Hit(t,here);
            if (t == End-1) return new(hit,hit,hit);
            var exits = links[here];
            int hand = exits[0];
            foreach (int next in exits) if (last[next]<last[hand]) hand = next;
            int prior = last[here];
            last[here] = t+1;

            // Every failed attempt in this room yields the same censored belief
            // as remaining here for that many observations. Share those suffixes.
            var gain = cumulative[t];
            var child = future[t];
            gain[t] = 0;
            for (int u=t; u<End; u++)
            {
                gain[u+1] = credit==0 ? gain[u]+stationary[u][here]+mobile[u][here] : gain[u]+Hit(u,here);
                if (u+1 == End) break;
                Propagate(u,here,mobile,stationary,false);
                if (credit>0) Propagate(u,here,nearbyMoving,nearbyFixed,true);
                for (int k=0; k<exits.Length; k++)
                {
                    ulong arrival = (key << (3*(u+1-t))) | (uint)(k+1);
                    child[(u+1)*n+exits[k]] = Enter(exits[k],u+1,arrival);
                }
            }
            last[here] = prior;
            // Maximise AFTER integrating over the unknown outcome of this action.
            // A failed or dead-end diversion leads to a new choice at the same room.
            for (int u=End-1; u>=t; u--)
            {
                ulong observed = key << (3*(u-t));
                int selected = exits.Length>1 && plan != null && !compile && u<End-1
                    ? plan.Exit(observed) : exits[0];
                double benchmark = 0, best = -1, actual = 0;
                int winner = -1;
                foreach (int planned in exits)
                {
                    double h = 0, b = 0, x = 0;
                    foreach (var (move,weight) in moves)
                    {
                        int finish = Math.Min(u+move.steps,End);
                        double wait = gain[finish]-gain[u];
                        double a = wait, v = wait, f = wait;
                        if (finish < End)
                        {
                            int offset = finish*n;
                            if (move.outcome == "divert" && exits.Length>1)
                            {
                                foreach (int other in exits)
                                {
                                    if (other == planned) continue;
                                    var branch = child[offset+other];
                                    a += branch.Hand/(exits.Length-1);
                                    v += branch.Best/(exits.Length-1);
                                    f += branch.Fixed/(exits.Length-1);
                                }
                            }
                            else
                            {
                                var branch = child[offset+(move.outcome=="arrive" ? planned : here)];
                                a += branch.Hand;
                                v += branch.Best;
                                f += branch.Fixed;
                            }
                        }
                        h += weight*a;
                        b += weight*v;
                        x += weight*f;
                    }
                    if (planned == hand) benchmark = h;
                    if (planned == selected) actual = x;
                    if (b > best) { best = b; winner = planned; }
                }
                if (compile && exits.Length>1 && u<End-1) plan!.Add(observed,winner);
                child[u*n+here] = new(benchmark,best,actual);
            }
            return child[t*n+here];
        }
    }

    private static BlindPlan CompilePlan(int[][] graph, Dictionary<string,Move[]> profiles, bool includeLeaves=false,
                                         double adjacent=0, double contactCredit=0, IEnumerable<int>? starts=null)
    {
        // A new sample from an equal mixture at each attempt. No profile label
        // or future travel draw is available when consulting the table.
        var regular = profiles["regular"];
        var slow = profiles["slow"];
        var mixed = regular.SelectMany(m => Enumerable.Repeat(m,slow.Length))
            .Concat(slow.SelectMany(m => Enumerable.Repeat(m,regular.Length))).ToArray();
        var plan = new BlindPlan();
        var solver = new SoloBound(graph,mixed,plan,compile:true);
        foreach (int i in starts ?? Enumerable.Range(0,graph.Length))
            if (graph[i].Length>=(includeLeaves ? 1 : 2)) solver.Solve(i,adjacent,contactCredit);
        return plan;
    }

    private static void CoverageBound(Dictionary<string,int[][]> maps, Dictionary<string,Move[]> profiles)
    {
        // Two rooms, movement only at the ninth interval. A moving marker can
        // return to the initial room at any tick. A last-tick arrival misses
        // exactly the moving survivors who switch rooms on that tick.
        int[][] line = [[1],[0]];
        foreach (var (move,expected) in new (Move,double)[] {
            (new(9,"arrive"),1-.5*Math.Pow(.7,8)*.3),
            (new(1,"arrive"),1-.5*Math.Pow(.3,9)),
            (new(1,"stay"),.5*(1-Math.Pow(.7,9))),
            (new(2,"divert"),.5*(1-Math.Pow(.7,9))) })
        {
            var (h,b,_) = new SoloBound(line,[move]).Solve(0);
            if (Math.Abs(h-expected)>1e-11 || Math.Abs(b-expected)>1e-11)
                throw new InvalidDataException("Censoring or waiting changed the two-room expectation.");
        }
        // Independent finite-tree enumeration of all completed histories (rational probabilities).
        int[][] fork = [[1,2,3],[0,4],[0],[0],[1]];
        Move[] probe = [new(2,"arrive"),new(3,"arrive"),new(2,"divert"),new(3,"stay")];
        var probePlan = new BlindPlan();
        new SoloBound(fork,probe,probePlan,compile:true).Solve(0);
        var (baseline,optimal,policy) = new SoloBound(fork,probe,probePlan).Solve(0);
        if (Math.Abs(baseline-1181116662789d/2048000000000)>1e-11 ||
            Math.Abs(optimal-9507153594461d/16384000000000)>1e-11 || Math.Abs(optimal-policy)>1e-11)
            throw new InvalidDataException("History policy differs from the enumerated fork.");
        var plans = maps.AsParallel().WithDegreeOfParallelism(4)
            .Select(p => (p.Key,plan:CompilePlan(p.Value,profiles))).ToDictionary(p => p.Key,p => p.plan);
        foreach (string profile in new[] { "regular","slow" })
        {
            var data = maps.AsParallel().AsOrdered().WithDegreeOfParallelism(4).Select(pair =>
            {
                var (name,graph) = pair;
                var solver = new SoloBound(graph,profiles[profile],plans[name]);
                var starts = Enumerable.Range(0,graph.Length).Where(i => graph[i].Length>=2).Select(i =>
                {
                    var (hand,best,actual) = solver.Solve(i);
                    if (!(hand>=0 && best>=hand-1e-12 && actual>=0 && actual<=best+1e-12 && best<=1+1e-12))
                        throw new InvalidDataException("Invalid solo bound.");
                    return new {start=i,hand,best,actual};
                }).ToArray();
                return new {profile,name,starts};
            }).ToArray();
            foreach (var row in data) Console.WriteLine(JsonSerializer.Serialize(row));
        }
    }
}
