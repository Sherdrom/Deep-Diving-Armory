using System.Globalization;
using DDA.EnemyAI;

CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
if (args.Length > 0)
{
    if (args.Length != 2) { throw new ArgumentException("Usage: GuardPolicy.Tests [tier samples.csv]"); }
    var replay = new GuardPolicy(int.Parse(args[0]));
    int count = 0;
    foreach (string row in File.ReadLines(args[1]))
    {
        string[] f = row.Split(',');
        if (f.Length != 11 || f[0] != "DDA1") { throw new InvalidDataException($"Invalid sample at line {count + 1}"); }
        var input = new GuardObservation(double.Parse(f[1]), int.Parse(f[2]), Enum.Parse<CueKind>(f[3]),
            double.Parse(f[4]), bool.Parse(f[5]), bool.Parse(f[6]), bool.Parse(f[7]), bool.Parse(f[8]), double.Parse(f[9]));
        Equal(Enum.Parse<GuardAction>(f[10]), replay.Decide(input), $"replay line {count + 1}");
        count++;
    }
    if (count == 0) { throw new InvalidDataException("Empty recording"); }
    Console.WriteLine($"Replayed {count} decisions, zero mismatches.");
    return;
}

static GuardObservation See(double time, int contact = 1) =>
    new(time, contact, CueKind.LastSeen, 0, true, false, false, false, 0);
static GuardObservation Lost(double time, bool same = false) =>
    new(time, 0, CueKind.LastSeen, 0, false, false, false, same, 0);
static void Equal(GuardAction expected, GuardAction actual, string scenario)
{
    if (expected != actual) { throw new Exception($"{scenario}: expected {expected}, got {actual}"); }
}

foreach (int tier in Enumerable.Range(3, 7))
{
    double notice = tier < 6 ? 0.32 : 0.23;
    double reaction = tier < 6 ? 0.85 : tier < 8 ? 0.72 : 0.61;
    double alertShot = tier < 6 ? 0.45 : tier < 8 ? 0.34 : 0.26;
    var p = new GuardPolicy(tier);
    for (int frame = 0; frame < 90; frame++)
    {
        double t = frame / 60d;
        Equal(t < notice ? GuardAction.Notice : t < reaction ? GuardAction.Aim : GuardAction.Engage,
            p.Decide(See(t)), $"N{tier} first contact frame {frame}");
    }
    Equal(GuardAction.Investigate, p.Decide(Lost(1.51)), "lost sight immediately");
    Equal(GuardAction.Aim, p.Decide(See(1.55)), "alerted quick peek skips Notice into Aim without instant fire");
    Equal(GuardAction.Engage, p.Decide(See(1.55 + alertShot - 0.05)), "quick peek preserves limited preparation");
    Equal(GuardAction.Aim, p.Decide(See(1.97, 2)), "target switch stays gun-up in Aim with positive fire delay");
    Equal(GuardAction.Engage, p.Decide(See(1.97 + alertShot + 0.01, 2)), "target switch engages after pre-aim delay");
    Equal(GuardAction.Investigate, p.Decide(Lost(2.5)), "different exit");
    Equal(GuardAction.Guard, p.Decide(Lost(8.5) with { Cue = CueKind.None }), "quiet gap clears alert");
    Equal(GuardAction.Notice, p.Decide(See(8.6, 2)), "long quiet gap returns to cold Notice");

    var alerted = new GuardPolicy(tier);
    Equal(GuardAction.Listen, alerted.Decide(Lost(1.0) with { Cue = CueKind.Footstep }), $"N{tier} hears footstep");
    Equal(GuardAction.Aim, alerted.Decide(See(2.0)), $"N{tier} alerted sighting skips Notice into Aim");
    Equal(GuardAction.Aim, alerted.Decide(See(2.0 + alertShot - 0.02)), $"N{tier} alerted sighting still waits before firing");
    Equal(GuardAction.Engage, alerted.Decide(See(2.0 + alertShot + 0.01)), $"N{tier} alerted sighting engages after pre-aim");

    foreach (CueKind cue in new[] { CueKind.Footstep, CueKind.Thermal, CueKind.Gunshot, CueKind.Report })
    {
        var heard = Lost(10) with { Cue = cue };
        Equal(GuardAction.Listen, p.Decide(heard), $"N{tier} orient to {cue}");
        var repeated = heard with { Time = 10.5, CueDuration = 0.5 };
        Equal(GuardAction.Investigate, p.Decide(repeated), "continuous cues allow search");
        Equal(GuardAction.Search, p.Decide(repeated with { AtCue = true }), "look around at clue");
        Equal(tier >= 6 ? GuardAction.Hold : GuardAction.Investigate,
            p.Decide(repeated with { AnotherGuardResponding = true }), "visible partner approaches clue");
        Equal(GuardAction.Return, p.Decide(repeated with { Time = 18, CueAge = 8, AwayFromPost = true }), "give up stale cue");
    }
    p = new GuardPolicy(tier);
    p.Decide(See(0));
    Equal(GuardAction.Investigate, p.Decide(Lost(1)), "first lure");
    p.Decide(See(2));
    Equal(tier >= 8 ? GuardAction.Hold : GuardAction.Investigate, p.Decide(Lost(2.5, true)), "repeated lure");
    Equal(GuardAction.Investigate, p.Decide(Lost(3.5)), "new sound away from recurring doorway");
    p.Decide(See(18));
    Equal(GuardAction.Investigate, p.Decide(Lost(19, true)), "old doorway history expires");
}
var recording = new GuardRecording(10, 8);
for (int frame = 0; frame < GuardRecording.Limit + 3; frame++)
{
    recording.Add(See(frame / 60d), GuardAction.Aim);
}
if (recording.Samples.Count != GuardRecording.Limit || recording.Samples[0].Input.Time != 0)
{
    throw new Exception("A full recording must preserve the beginning of the episode");
}
Console.WriteLine("N3–N9 passed reaction, reacquisition, hearing, thermal, radio, coordination, repeated lure and expiry scenarios.");

// A known float32 network chooses hold unless distance to the clue exceeds half the input range.
byte[] bytes = new byte[63 * sizeof(float)];
void Weight(int i, float value) =>
    System.Buffers.Binary.BinaryPrimitives.WriteSingleLittleEndian(bytes.AsSpan(i * sizeof(float)), value);
Weight(0, -0.5f); Weight(1, 1); Weight(43, 1); Weight(56, -1);
string model = Convert.ToBase64String(bytes);
foreach (float distance in new[] { 100f, 300f })
{
    var trial = GuardTrial.Create("net", model) ?? throw new Exception("Model load failed");
    GuardAction Decide(GuardObservation o, GuardAction rule) => trial.Decide(o, rule, 1, distance, 0, 0, 0);
    Equal(GuardAction.Guard, Decide(Lost(0), GuardAction.Guard), "unseen target");
    Equal(GuardAction.Notice, Decide(See(1), GuardAction.Notice), "visible targets use native reaction time");
    var chosen = distance < 200 ? GuardAction.Hold : GuardAction.Investigate;
    Equal(chosen, Decide(Lost(2), GuardAction.Investigate), "packed network inference");
    Equal(GuardAction.Listen, Decide(Lost(3) with { Cue = CueKind.Report }, GuardAction.Listen), "new evidence ends intervention");
    Equal(GuardAction.Search, Decide(Lost(4), GuardAction.Search), "expired experiment cannot resume");
    Equal(GuardAction.Notice, Decide(See(5), GuardAction.Notice), "reacquisition never grants an instant attack");
    if (!trial.Describe().Contains("reacquired=3")) { throw new Exception("Missing reacquisition time"); }
}
var baseline = GuardTrial.Create("rule", null)!;
baseline.Decide(See(0), GuardAction.Notice, 1, 0, 0, 0, 0);
Equal(GuardAction.Return, baseline.Decide(Lost(1), GuardAction.Return, 1, 0, 0, 0, 0), "experimental rule baseline");
Weight(0, float.NaN);
if (GuardTrial.Create("net", Convert.ToBase64String(bytes)) != null || GuardTrial.Create("net", "bad") != null ||
    GuardTrial.Create("hold", model) != null) { throw new Exception("Invalid model accepted"); }
Console.WriteLine("Post-contact experiment passed model, observation, reaction and release checks.");

byte[] squadWire = new byte[69 * sizeof(float)];
void SquadWeight(int i, float v) =>
    System.Buffers.Binary.BinaryPrimitives.WriteSingleLittleEndian(squadWire.AsSpan(i * sizeof(float)), v);
SquadWeight(0, -0.5f);
SquadWeight(7, 1); // First hidden neuron reads the legitimate radio-report input.
SquadWeight(48 + 1, 1);
SquadWeight(48 + 14, -1);
string squadPacked = Convert.ToBase64String(squadWire);
var squadTable = DutyObservation.Policy(GuardNetwork.Load(squadPacked, 7)!);
var plainClue = new DutyObservation(false, true, false, true, false, false);
var radioClue = plainClue with { SquadReport = true };
if (squadTable[plainClue.Key] != DutyAction.Anchor || squadTable[radioClue.Key] != DutyAction.Follow ||
    (radioClue with { Fresh = false }).Key != (plainClue with { Fresh = false }).Key ||
    squadTable.Length != 128 || GuardTrial.Create("net", squadPacked) != null)
    throw new Exception("Mission observation schema or original trial compatibility changed.");
Console.WriteLine("Mission radio input, stale evidence and model schema checks passed.");

var arrivalBytes = new byte[75 * sizeof(float)];
var arrivalNet = GuardNetwork.Load(Convert.ToBase64String(arrivalBytes), 8);
var enRoute = plainClue with { AtPost = false };
var arrived = enRoute with { AtClueRoom = true };
if (arrivalNet == null || DutyObservation.Policy(arrivalNet).Length != 256 ||
    arrived.Key != (enRoute.Key | 128) ||
    (arrived with { Fresh = false }).Key != (enRoute with { Fresh = false }).Key ||
    GuardTrial.Create("net", Convert.ToBase64String(arrivalBytes)) != null)
    throw new Exception("Arrival observation leaked stale information or changed the original schema.");

int[][] rooms = [[1, 2], [0], [0], []];
var routes = PatrolRoute.Distances(rooms);
if (routes[1, 2] != 2 || routes[0, 3] != 0) throw new Exception("Incorrect patrol connectivity");
var memory = new PatrolRoute(rooms.Length);
float[] claimOnly = [0, 0, 1, 0, 0, 0];
int firstRoom = memory.Choose(0, rooms, routes, 2, 19, claimOnly);
memory.Receive(0, firstRoom, 2);
if (memory.Choose(0, rooms, routes, 3, 19, claimOnly) == firstRoom ||
    memory.Choose(0, rooms, routes, 7, 19, claimOnly) != firstRoom ||
    memory.Choose(3, rooms, routes, 3, 19, claimOnly) != -1)
    throw new Exception("Patrol reservations must expire and must respect disconnected rooms");
Console.WriteLine("Patrol reachability, reservations and expiry passed.");

NeuralTests.Run();

double[] retry = [0, 30, 0, 0];
double[] scores = [0, 9, 9, 20];
bool[] legal = [false, false, true, false];
if (PatrolRoute.Select(scores, legal, retry, 1, 1) != 2 ||
    PatrolRoute.Select(scores, legal, retry, 1, 30) != 1 ||
    PatrolRoute.Select(scores, legal, [0, 35, 32, 0], 1, 1) != 2 ||
    PatrolRoute.Select(scores, legal, [0, 30, 32, 0], 1, 1) != 1 ||
    PatrolRoute.Select(scores, [false, false, false, false], retry, -1, 1) != -1)
    throw new Exception("Blocked route cooldown, oldest retry, keep ties or legality failed.");
Span<double> visits = stackalloc double[6];
memory.Visit(1, 6);
memory.WriteVisits(1, 7, visits);
if (visits[1] != 0) throw new Exception("A failed attempt must not count as an arrival.");
memory.Arrive(1, 7);
memory.WriteVisits(1, 7, visits);
if (visits[0] != 0 || visits[1] != 1) throw new Exception("Missing physical visit.");
Console.WriteLine("Neural rerouting, expiry, keep ties and physical visits passed.");

if (GuardCombatPolicy.AdjustGrenadePriority(800, 180, false, false, false, false, false) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, true, false, true, false) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, true, true, false) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, true, false) < 950 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, false, true) < 950 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 1100, false, false, false, true, false) >= 800 ||
    GuardCombatPolicy.AdjustGrenadePriority(400, 200, true, true, false, false, false) != 400 ||
    GuardCombatPolicy.AllowLethalGrenadeFire(199) || !GuardCombatPolicy.AllowLethalGrenadeFire(200))
    throw new Exception("Grenade throw window / anti-self-blast checks failed.");
if (GuardCombatPolicy.AdjustFirearmPriority(100, false, true) >= 20 ||
    GuardCombatPolicy.AdjustFirearmPriority(100, false, false) != 100 ||
    GuardCombatPolicy.AdjustFirearmPriority(100, true, true) != 100)
    throw new Exception("Sidearm swap priority checks failed.");
var cover = new GuardCombatCover();
if (!cover.Update(1.0, true, 1f, false, true) || !cover.Active)
    throw new Exception("Dry reload must enter tactical cover.");
if (cover.Update(4.1, true, 1f, false, true) || cover.Active)
    throw new Exception("Reload cover must cap continuous duration.");
if (cover.Update(5.0, true, 1f, false, true))
    throw new Exception("Reload cover must respect cooldown.");
if (!cover.Update(10.0, false, 0.40f, false, true) || !cover.Active)
    throw new Exception("Low HP must trigger short cover duck.");
if (!cover.Update(11.5, false, 0.40f, false, true))
    throw new Exception("Low HP cover must hold within 2s window.");
if (cover.Update(12.1, false, 0.40f, false, true) || cover.Active)
    throw new Exception("Low HP cover must end after 2s and enter cooldown.");
if (cover.Update(15.0, false, 0.30f, true, true))
    throw new Exception("Low HP cover must not retrigger during 9s cooldown.");
if (!cover.Update(19.1, false, 0.80f, true, true))
    throw new Exception("Heavy bleed must trigger cover once cooldown expires.");
if (cover.Update(19.2, false, 0.80f, true, false) || cover.Active)
    throw new Exception("Missing cover route must clear cover immediately.");

if (!GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, 500, 100, 10) ||
    GuardCombatPolicy.ShouldCrouchForDoubleStack(100, 10, 500, 200, 0) ||
    !GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, -100, 320, 0) ||
    GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, 500, 100, 80) ||
    GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, 500, 180, 0))
    throw new Exception("Double-stack front crouch geometry checks failed.");
if (GuardCombatPolicy.ShouldEvadeSensoryHazard(true, false, 1200) != (true, true) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(false, true, 0) != (true, false) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(false, true, 1200) != (false, false) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(false, false, 0) != (false, false))
    throw new Exception("Flash/smoke optic-aware sensory evasion checks failed.");
if (GuardCombatPolicy.ComputeHitTurnDir(200, 50, 1) != -1 ||
    GuardCombatPolicy.ComputeHitTurnDir(200, 350, -1) != 1 ||
    GuardCombatPolicy.ComputeHitTurnDir(200, 202, 1) != -1)
    throw new Exception("Hit-turn direction checks failed.");
Console.WriteLine("CQB combat tactics (grenade window, sidearm swap, reload/low-HP cover, double-stack, sensory, hit-turn) passed.");
