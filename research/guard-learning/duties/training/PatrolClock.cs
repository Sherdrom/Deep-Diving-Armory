using System.Text.Json;
using DDA.EnemyAI;

internal static partial class RouteTraining
{
    private readonly record struct Move(int steps, string outcome);
    private static readonly Move[] Instant = [new(1, "arrive")];

    private static int FirstLeg(int[] neighbors, int[,] distance, int here, int goal)
    {
        foreach (int neighbor in neighbors)
            if (neighbor == goal || distance[neighbor,goal] > 0 && distance[neighbor,goal] < distance[here,goal])
                return neighbor;
        throw new InvalidDataException("Unreachable patrol destination");
    }

    private static int OtherExit(int[] neighbors, int planned, double draw)
    {
        if (neighbors.Length < 2) return -1;
        int index = (int)(draw * (neighbors.Length-1));
        return neighbors[index < Array.IndexOf(neighbors, planned) ? index : index+1];
    }

    private static void CheckMovement()
    {
        int[][] links = [[1,2],[0],[0]];
        var map = new Layout(links, PatrolRoute.Distances(links));
        int Arrival(int goal, Move move) =>
            TimedSearch(new Case(map,0,[goal,goal,goal],false,false,0,false,41), [move],false,null);
        if (Arrival(1,new(2,"arrive")) != 2 || Arrival(1,new(1,"stay")) != 3 ||
            Arrival(2,new(1,"divert")) != 1 || OtherExit([0],0,.5) != -1 ||
            OtherExit([1,2,3],2,0) != 1 || OtherExit([1,2,3],2,.999) != 3)
            throw new InvalidDataException("Movement changed the expected arrival time or exit.");
        var planner = new ItineraryPatrol(new(links),map.Distance,0,1,[0,0,0,0,0,0,8]);
        planner.Visit(0,0);
        int initial = planner.Plan(0,0)[0];
        planner.Visit(0,1);
        if (planner.Plan(0,1)[0] == initial)
            throw new InvalidDataException("A blocked patrol with an equivalent exit did not try it.");
    }

    // All policies see the same kth move duration for the same actor. The clock,
    // hidden token and other actor's unreported state never enter a decision.
    private static int TimedSearch(Case c, Move[] clock, bool local, float[]? weights,
        int? reportLength = null, bool delayedReceiver = true, CoverageSetup? coverage = null,
        (int room, int[]? plan, int preview)[]? trace = null, int[]? positions = null, Departure? departure = null,
        int[]? firstExits = null, ChoiceLog? audit = null, int reveal = -1,
        (int tick,int receiver)? showAt = null, (int tick,int speaker)? holdExit = null)
    {
        int count = c.Duo ? 2 : 1;
        var (links, distance) = c.Map;
        int[] room = [c.Start, c.Partner ?? c.Start], goal = [-1,-1], next = [-1,-1], finish = [0,0];
        bool staggered = c.FirstTick != 0 || c.PartnerTick != 0;
        if (staggered && (!c.Duo || c.FirstTick < 0 || c.PartnerTick < 0 ||
            c.FirstTick%15 != 0 || c.PartnerTick%15 != 0 || trace != null || departure != null ||
            firstExits != null || coverage?.Recheck == true))
            throw new InvalidDataException("Unsupported staggered opening");
        int Start(int i) => i == 0 ? c.FirstTick : c.PartnerTick;
        bool Observing(int i, int tick) => tick >= Start(i) && (tick-Start(i))%120 == 0;
        var random = new[] { new Random(c.TravelSeed), new Random(c.TravelSeed ^ 0x3355) };
        var alternatives = new Random?[count];
        var diverted = new bool[count];
        var visited = new int[count, links.Length];
        var route = new PatrolRoute[count];
        var plans = new ItineraryPatrol[count];
        var sectors = coverage == null ? null : new CoveragePatrol[count];
        int[][] intent = [[], []];
        int[]? delivered=null;
        bool holding=false;
        for (int i = 0; i < count; i++)
        {
            if (sectors != null)
                sectors[i] = new(links, ItinerariesByGraph.GetValue(links, graph => new ItineraryMap(graph)),
                    distance, room[i], unchecked(c.Salt + i*1009), coverage!);
            else if (reportLength.HasValue)
                plans[i] = new(ItinerariesByGraph.GetValue(links, graph => new ItineraryMap(graph)),
                    distance, room[i], unchecked(c.Salt + i*1009), weights!);
            else if (weights != null) route[i] = new(links.Length);
        }
        // The judge samples on the original grid. An officer's decisions and
        // travel draws run every 120 ticks from that officer's first request.
        for (int tick = 0; tick <= (c.Token.Length-1)*120; tick += staggered ? 15 : 120)
        {
            int step = tick/120;
            bool sample = tick%120 == 0;
            if (!sample && !Observing(0,tick) && !Observing(1,tick)) continue;
            // A decision between two samples cannot finish a 120-tick leg by the next one.
            int planStep = coverage?.WaitHistory == true || coverage?.Deadline == true ? (tick+119)/120 : step;
            // Resolve both moves before deciding who is in the same room.
            for (int i = 0; i < count; i++)
            {
                if (tick > 0 && tick == finish[i])
                {
                    if (next[i] >= 0) room[i] = next[i];
                    if (next[i] < 0 || room[i] == goal[i] || diverted[i]) goal[i] = -1;
                }
                if (sample && positions != null) positions[count*step+i] = room[i];
                if (sample && room[i] == c.Token[step]) return step;
            }
            for (int i = 0; i < count; i++)
            {
                if (staggered && !Observing(i,tick)) continue;
                int here = room[i], other = 1-i;
                visited[i,here] = step + 1;
                route[i]?.Visit(here, step*2);
                plans[i]?.Visit(here, step);
                if (sectors != null)
                {
                    // Only this actor's initial room is known before its first
                    // decision. No request or message is made while waiting.
                    if (coverage!.WaitHistory && tick == Start(i))
                        for (int past=0; past<planStep; past++) sectors[i].Visit(here,past);
                    sectors[i].Visit(here,planStep);
                }
                bool deciding = tick >= finish[i];
                int preview = (trace != null || audit?.Preview != null) && deciding && sectors != null
                    ? sectors[i].Plan(here,planStep,previewNextOnly:true)[0] : -1;
                audit?.Preview?.Add(preview);
                if (deciding)
                {
                    if (holdExit?.speaker==i) holding=holdExit.Value.tick==tick;
                    if (sectors != null || plans[i] != null)
                    {
                        if (sectors!=null && planStep<ArrivalForecast.Horizon && audit?.CompareOrders!=null
                            && sectors[i].HasCurrentPlan(planStep))
                            audit.CompareOrders(sectors[i],here,planStep);
                        int[]? single=showAt==(tick,i)
                            ? delivered ?? throw new InvalidDataException("No report at the requested decision")
                            : null;
                        intent[i] = sectors != null ? sectors[i].Plan(here,planStep,
                            conflictOnce:audit?.Intervene(tick,i)==true,singleReport:single) : plans[i].Plan(here,step);
                        goal[i] = intent[i][0];
                    }
                    else if (route[i] != null)
                    {
                        if (goal[i] < 0)
                            goal[i] = route[i].Choose(here, links, distance, step*2, unchecked(c.Salt+i*1009), weights!);
                    }
                    else if (step == 0 && firstExits != null)
                    {
                        goal[i] = firstExits[i];
                        if (!links[here].Contains(goal[i])) throw new InvalidDataException("Invalid first exit");
                    }
                    else
                    {
                        goal[i] = links[here][0];
                        foreach (int neighbor in links[here])
                            if (visited[i,neighbor] < visited[i,goal[i]]) goal[i] = neighbor;
                    }
                }
                // A speaker knows its own announcement even when nobody heard it.
                sectors?[i].Reader?.Sent(here,intent[i][0],planStep);
                audit?.Estimates?.Add(sectors?[i].Reader?.Estimate);
                audit?.Observe(tick,i,here,deciding,intent[i]);
                if (trace != null)
                    trace[2*step+i] = (here, deciding ? intent[i] : null, preview);
                if (!c.Duo || (!c.Radio && !(local && room[other] == here))) continue;
                if (delayedReceiver && (tick < Start(other) || tick == Start(other) && i == 0)) continue;
                route[other]?.Receive(here, goal[i], step*2);
                if (reportLength > 0)
                {
                    audit?.Delivered();
                    int length=reportLength.Value;
                    if (reveal==step*2+i)
                    {
                        if (staggered || sectors==null || length!=1 || intent[i].Length!=ItineraryMap.Steps)
                            throw new InvalidDataException("Expected a one-stop synchronous comparison");
                        length=ItineraryMap.Steps;
                    }
                    if (tick>0 && coverage?.Opening is {LaterPlan: 0}) length=Math.Min(length,1);
                    if (sectors != null)
                    {
                        // Only the delivered copy loses the destination. Keep the real
                        // room and drop repeats through the same leg, even after a miss.
                        if (holding && holdExit?.speaker==i)
                        {
                            if (coverage?.Opening==null || length!=1 || showAt?.receiver==other)
                                throw new InvalidDataException("Expected one outgoing head on the tested leg");
                            length=0;
                            audit?.PositionOnly?.Add(audit.Rows.Count-1);
                        }
                        // Referee intervention: only the latest successful delivery can
                        // be unmasked, at one specified decision. Never alter the inbox.
                        if (showAt?.receiver==other) delivered=intent[i];
                        // Physically hide the suffix in the opening comparisons as well.
                        var message=coverage?.Opening!=null && length<intent[i].Length ? intent[i][..length] : intent[i];
                        sectors[other].Receive(here, message, length, planStep);
                    }
                    else plans[other].Receive(here, intent[i], reportLength.Value, step);
                }
            }
            // A reply to the first announcement can still change the initial
            // choice, but never a travel draw. Do not send a second reply.
            if (tick==0 && sectors!=null && coverage!.Recheck)
            {
                for (int i=0; i<count; i++)
                {
                    if (!sectors[i].SameOpening(room[i],goal[i])) continue;
                    var revised = sectors[i].Reconsider(room[i],goal[i]);
                    if (departure!=null)
                    {
                        departure.Received++;
                        if (intent[i].AsSpan().SequenceEqual(intent[1-i])) departure.Identical++;
                        departure.Original = goal[i];
                        departure.Exit = revised[0];
                        if (revised[0]!=goal[i]) departure.Changed++;
                    }
                    goal[i] = revised[0];
                    intent[i] = revised;
                    if (trace!=null)
                        trace[i] = (room[i],revised,sectors[i].Plan(room[i],0,previewNextOnly:true)[0]);
                }
            }
            for (int i=0; i<count; i++)
            {
                if (tick<finish[i] || staggered && !Observing(i,tick)) continue;
                int here = room[i];
                var move = clock[random[i].Next(clock.Length)];
                if (step==0 && departure!=null && move.outcome=="arrive" && move.steps<c.Token.Length)
                    departure.Arrivals |= 1<<i;
                finish[i] = tick + 120*move.steps;
                diverted[i] = move.outcome == "divert";
                next[i] = -1;
                if (move.outcome != "stay")
                {
                    next[i] = FirstLeg(links[here], distance, here, goal[i]);
                    if (diverted[i])
                    {
                        // Draw even at a dead end. The next paired diversion must stay aligned.
                        var choose = alternatives[i] ??= new Random(c.TravelSeed ^ (0x5a03 + i));
                        next[i] = OtherExit(links[here], next[i], choose.NextDouble());
                    }
                }
            }
        }
        if (departure!=null && sectors!=null && sectors.Any(actor=>actor.Retried)) departure.Retries++;
        return c.Token.Length;
    }

    internal static void ClockExperiment(string command, Dictionary<string,Dictionary<string,int[][]>> maps,
        string path, string samples)
    {
        bool recovery = command.StartsWith("recovery-", StringComparison.Ordinal);
        Move[] clock;
        if (recovery)
        {
            CheckMovement();
            var profiles = JsonSerializer.Deserialize<Dictionary<string,Move[]>>(File.ReadAllText(samples));
            if (profiles == null || !profiles.TryGetValue("regular",out var regular) || !profiles.TryGetValue("slow",out var slow)
                || new[] { regular,slow }.Any(p => p is not { Length: > 0 } ||
                    p.Any(m => m.steps is < 1 or > 12 || m.outcome is not ("arrive" or "stay" or "divert"))))
                throw new InvalidDataException("Expected regular and slow observed moves.");
            if (command == "recovery-train") { FitPlans(maps,path,regular,slow); return; }
            clock = command == "recovery-stress" ? slow : regular;
        }
        else
        {
            var durations = JsonSerializer.Deserialize<int[]>(File.ReadAllText(samples));
            if (durations is not { Length: > 0 } || durations.Any(n => n == 0 || n < -12 || n > 12))
                throw new InvalidDataException("Expected nonzero signed two-second durations up to 24s.");
            clock = durations.Select(n => new Move(Math.Abs(n), n > 0 ? "arrive" : "stay")).ToArray();
        }
        if (command == "clock-train") { FitPlans(maps,path,clock); return; }
        var weights = JsonSerializer.Deserialize<float[]>(File.ReadAllText(path));
        if (weights == null || !(weights.Length == 6 || recovery && weights.Length == 7) || !weights.All(float.IsFinite))
            throw new InvalidDataException("Expected six itinerary weights and an optional recovery weight.");
        using var res = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
        var shipped = JsonSerializer.Deserialize<float[]>(res)!;
        var checks = maps["replication"].Concat(maps["audit"].Where(p => p.Key is "Dugong" or "deep_contract_room"));
        foreach (var (name, graph) in checks)
        {
            var cases = Cases(new() { [name] = graph }, recovery ? 1862801 : 1823701, 2048, mixRanges:true);
            foreach (var c in cases)
            {
                // The one-step limit with radio only and no startup loss must reproduce the old simulation.
                if (TimedSearch(c,Instant,false,null,delayedReceiver:false) != Find(c,null)
                    || TimedSearch(c,Instant,false,shipped,delayedReceiver:false) != Find(c,shipped)
                    || TimedSearch(c,Instant,false,weights,4,false) != FindWithPlans(c,weights,4))
                    throw new InvalidDataException("One-step baseline drift");
            }
            foreach (var group in cases.GroupBy(c => (c.Duo,c.Radio)))
            foreach (bool local in new[] { true, false })
            {
                if (!local && (!group.Key.Duo || group.Key.Radio)) continue;
                var counts = new int[32];
                foreach (var c in group)
                {
                    var full = TimedSearch(c,clock,local,weights,4);
                    var one = TimedSearch(c,clock,local,weights,1);
                    var mute = TimedSearch(c,clock,local,weights,0);
                    if ((!c.Duo || (!c.Radio && !local)) && (full != one || full != mute))
                        throw new InvalidDataException("An unsent report affected a patrol.");
                    int end = c.Token.Length;
                    counts[(TimedSearch(c,clock,local,null) < end ? 1 : 0)
                        | (TimedSearch(c,clock,local,shipped) < end ? 2 : 0)
                        | (full < end ? 4 : 0) | (one < end ? 8 : 0) | (mute < end ? 16 : 0)]++;
                }
                Console.WriteLine(JsonSerializer.Serialize(new {name,duo=group.Key.Duo,radio=group.Key.Radio,local,counts}));
            }
        }
    }
}
