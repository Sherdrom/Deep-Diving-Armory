using System.Globalization;
using System.Runtime.Loader;
using DDA.EnemyAI;
using CombatWeapon = DDA.EnemyAI.GuardCombatPolicy.CombatWeapon;
using RangeMove = DDA.EnemyAI.GuardCombatPolicy.RangeMove;

CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
// Run on the game's .NET 8 in a separate process per target with the game and VCE directories.
// PluginLoader enumerates the entire assembly before it can initialize any plugin.
if (args is ["--load-plugin", var dll, .. var dependencies])
{
    var context = new AssemblyLoadContext("GuardPolicy.Plugin");
    context.Resolving += (loader, name) =>
    {
        foreach (var dir in dependencies)
        {
            var path = Path.GetFullPath(Path.Combine(dir, name.Name + ".dll"));
            if (File.Exists(path)) return loader.LoadFromAssemblyPath(path);
        }
        return null;
    };
    var plugin = context.LoadFromAssemblyPath(Path.GetFullPath(dll));
    var types = plugin.GetTypes();
    var entry = types.Single(t => t.GetInterface("Barotrauma.Plugins.IBarotraumaPlugin") != null);
    _ = Activator.CreateInstance(entry);
    Console.WriteLine($"{dll}: {types.Length} types loaded, {entry.FullName} created on {System.Runtime.InteropServices.RuntimeInformation.FrameworkDescription}.");
    return;
}
if (args.Length > 0)
{
    if (args.Length != 2) { throw new ArgumentException("Usage: GuardPolicy.Tests [tier samples.csv]"); }
    var replay = new GuardPolicy(int.Parse(args[0]));
    int count = 0;
    foreach (string row in File.ReadLines(args[1]))
    {
        string[] f = row.Split(',');
        if (f.Length is not (11 or 12) || f[0] != "DDA1") { throw new InvalidDataException($"Invalid sample at line {count + 1}"); }
        var input = new GuardObservation(double.Parse(f[1]), int.Parse(f[2]), Enum.Parse<CueKind>(f[3]),
            double.Parse(f[4]), bool.Parse(f[5]), bool.Parse(f[6]), bool.Parse(f[7]), bool.Parse(f[8]), double.Parse(f[9]));
        Equal(Enum.Parse<GuardAction>(f[10]), replay.Decide(input, f.Length == 12 ? double.Parse(f[11]) : 0),
            $"replay line {count + 1}");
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

    // Old recordings may explicitly request the former solo delay.
    var legacy = new GuardPolicy(tier);
    Equal(GuardAction.Notice, legacy.Decide(See(0), 0.12), "Recorded bonus keeps cold Notice");
    Equal(GuardAction.Engage, legacy.Decide(See(reaction + 0.001), 0.12), "Recorded bonus leaves cold reaction unchanged");
    Equal(GuardAction.Aim, legacy.Decide(See(2, 2), 0.12), "Recorded target switch starts aimed");
    Equal(GuardAction.Aim, legacy.Decide(See(2 + alertShot + 0.119, 2), 0.12), "Recorded alert waits the extra 120 ms");
    Equal(GuardAction.Engage, legacy.Decide(See(2 + alertShot + 0.121, 2), 0.12), "Recorded alert opens fire after bonus");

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
    recording.Add(See(frame / 60d), GuardAction.Aim, frame == 1 ? 0.12 : 0);
}
if (recording.Samples.Count != GuardRecording.Limit || recording.Samples[0].Input.Time != 0)
{
    throw new Exception("A full recording must preserve the beginning of the episode");
}
Require(recording.Samples[0].ToCsv().EndsWith(",Aim") && recording.Samples[1].ToCsv().EndsWith(",Aim,0.12"),
    "Record the optional solo delay while retaining old rows");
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
    GuardCombatPolicy.AdjustGrenadePriority(800, 1100, false, false, false, true, false) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(400, 200, true, true, false, false, false) != 400 ||
    // Loaded gun tactical gates: no self-stun throws in open 1v1, under fire, or by snipers.
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, false, false, hasLoadedFirearm: true) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, true, false, hasLoadedFirearm: true, underFire: true) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, true, false, hasLoadedFirearm: true, role: GuardTacticalRole.Sniper) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, true, false, hasLoadedFirearm: true) < 950 ||
    GuardCombatPolicy.AdjustGrenadePriority(800, 420, false, false, false, false, false, hasLoadedFirearm: true, role: GuardTacticalRole.Grenadier) != 800 ||
    GuardCombatPolicy.AdjustGrenadePriority(2000, 420, true, false, false, false, false, hasLoadedFirearm: true) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(2000, 420, true, false, false, true, false, hasLoadedFirearm: true, role: GuardTacticalRole.Sniper, takingCoverOrLowHp: true) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(2000, 420, true, false, false, true, false, hasLoadedFirearm: true, underFire: true, takingCoverOrLowHp: true) != 0 ||
    GuardCombatPolicy.AdjustGrenadePriority(2000, 420, true, false, false, false, false, hasLoadedFirearm: true, takingCoverOrLowHp: true) != 2000 ||
    GuardCombatPolicy.AdjustGrenadePriority(2000, 420, true, false, false, true, false, hasLoadedFirearm: true, hasThermal: true) != 2000 ||
    !GuardCombatPolicy.SmokeReady(20, 8) || GuardCombatPolicy.SmokeReady(19.9, 8) ||
    !GuardCombatPolicy.ShouldStandUpFromCrouch(true) ||
    GuardCombatPolicy.ShouldStandUpFromCrouch(false) ||
    // Wall-piercing physics (deep_high_penetration tag + hitscan + 1..3 layers cap) & neural wallbang gating.
    GuardCombatPolicy.CanWallPierce(true, false, 2, 0, 1) ||
    GuardCombatPolicy.CanWallPierce(true, true, 1, 0, 1) ||
    GuardCombatPolicy.CanWallPierce(false, true, 2, 0, 1) ||
    GuardCombatPolicy.CanWallPierce(true, true, 2, 1, 1) ||
    !GuardCombatPolicy.CanWallPierce(true, true, 2, 0, 1) ||
    GuardCombatPolicy.CanWallPierce(true, true, 2, 0, 2) ||
    !GuardCombatPolicy.CanWallPierce(true, true, 3, 0, 2) ||
    GuardCombatPolicy.CanWallPierce(true, true, 3, 0, 3) ||
    !GuardCombatPolicy.CanWallPierce(true, true, 10, 0, 3) ||
    GuardCombatPolicy.CanWallPierce(true, true, 10, 0, 4) ||
    !GuardCombatPolicy.ShouldNeuralWallbang(GuardCombatAction.Suppress) ||
    GuardCombatPolicy.ShouldNeuralWallbang(GuardCombatAction.ShootRetreatCover) ||
    GuardCombatPolicy.AllowLethalGrenadeFire(199) || !GuardCombatPolicy.AllowLethalGrenadeFire(200))
    throw new Exception("Grenade throw window / anti-self-blast / fair crouch checks failed.");
if (GuardCombatPolicy.AdjustFirearmPriority(100, false, true) >= 20 ||
    GuardCombatPolicy.AdjustFirearmPriority(100, false, false) != 100 ||
    GuardCombatPolicy.AdjustFirearmPriority(100, true, true) != 100)
    throw new Exception("Sidearm swap priority checks failed.");
var tac = GuardTacticsConfig.Default;
var cover = new GuardCombatCover();
if (!cover.Update(1.0, true, 1f, false, true, tac) || !cover.Active)
    throw new Exception("Dry reload must enter tactical cover.");
double reloadEnd = 1.0 + tac.ReloadCoverDuration + 0.1;
if (cover.Update(reloadEnd, true, 1f, false, true, tac) || cover.Active)
    throw new Exception("Reload cover must cap continuous duration.");
if (cover.Update(reloadEnd + 0.9, true, 1f, false, true, tac))
    throw new Exception("Reload cover must respect cooldown.");
double lowStart = reloadEnd + 6.0;
float lowHp = tac.LowHealthRatio - 0.05f;
if (!cover.Update(lowStart, false, lowHp, false, true, tac) || !cover.Active)
    throw new Exception("Low HP must trigger short cover duck.");
if (!cover.Update(lowStart + 1.5, false, lowHp, false, true, tac))
    throw new Exception("Low HP cover must hold within 2s window.");
if (cover.Update(lowStart + 2.1, false, lowHp, false, true, tac) || cover.Active)
    throw new Exception("Low HP cover must end after 2s and enter cooldown.");
if (cover.Update(lowStart + 5.0, false, lowHp - 0.10f, true, true, tac))
    throw new Exception("Low HP cover must not retrigger during 9s cooldown.");
if (!cover.Update(lowStart + 9.1, false, 0.80f, true, true, tac))
    throw new Exception("Heavy bleed must trigger cover once cooldown expires.");
if (cover.Update(lowStart + 9.2, false, 0.80f, true, false, tac) || cover.Active)
    throw new Exception("Missing cover route must clear cover immediately.");

if (!GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, 500, 100, 10) ||
    GuardCombatPolicy.ShouldCrouchForDoubleStack(100, 10, 500, 200, 0) ||
    !GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, -100, 320, 0) ||
    GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, 500, 100, 80) ||
    GuardCombatPolicy.ShouldCrouchForDoubleStack(200, 0, 500, 180, 0))
    throw new Exception("Double-stack front crouch geometry checks failed.");
if (GuardCombatPolicy.ShouldEvadeSensoryHazard(true, false, 1200) != (true, true) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(true, true, 0) != (true, true) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(false, true, 0) != (true, false) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(false, true, 1200) != (false, false) ||
    GuardCombatPolicy.ShouldEvadeSensoryHazard(false, false, 0) != (false, false))
    throw new Exception("Flash/smoke optic-aware sensory evasion checks failed.");
if (GuardCombatPolicy.ComputeHitTurnDir(200, 50, 1) != -1 ||
    GuardCombatPolicy.ComputeHitTurnDir(200, 350, -1) != 1 ||
    GuardCombatPolicy.ComputeHitTurnDir(200, 202, 1) != -1)
    throw new Exception("Hit-turn direction checks failed.");
Require(GuardCombatPolicy.ShouldUseNightVision(true, false, false, 10, 0) &&
    GuardCombatPolicy.ShouldUseNightVision(false, true, true, 10, 0) &&
    !GuardCombatPolicy.ShouldUseNightVision(false, false, true, 10, 0) &&
    GuardCombatPolicy.ShouldUseNightVision(false, false, false, 10, 12) &&
    !GuardCombatPolicy.ShouldUseNightVision(false, false, false, 12, 12), "Night vision hysteresis & dark adjacent checks");
Require(GuardCombatPolicy.ShouldSealHazardDoor(true, 50f, 0, false) &&
    GuardCombatPolicy.ShouldSealHazardDoor(true, 0f, 1, false) &&
    GuardCombatPolicy.ShouldSealHazardDoor(true, 0f, 0, true) &&
    !GuardCombatPolicy.ShouldSealHazardDoor(false, 80f, 2, true) &&
    !GuardCombatPolicy.ShouldSealHazardDoor(true, 30f, 0, false), "Hazard containment door seal checks");
Require(GuardCombatPolicy.ShouldBloodRush(true, 1f, 0f, false) &&
    GuardCombatPolicy.ShouldBloodRush(false, tac.BloodRushHpRatio - 0.01f, 0f, false) &&
    GuardCombatPolicy.ShouldBloodRush(false, 0.8f, 20f, false) &&
    GuardCombatPolicy.ShouldBloodRush(false, 0.9f, 0f, true) &&
    !GuardCombatPolicy.ShouldBloodRush(false, 0.8f, 10f, false), "Blood-rush trigger checks");
Require(GuardCombatPolicy.CanParticipateBloodRush(false, 0.7f, 0.5f, false, false) &&
    !GuardCombatPolicy.CanParticipateBloodRush(true, 1f, 1f, false, false) &&
    !GuardCombatPolicy.CanParticipateBloodRush(false, tac.BloodRushSelfMinHp - 0.05f, 1f, false, false) &&
    !GuardCombatPolicy.CanParticipateBloodRush(false, 1f, 0.2f, false, false) &&
    !GuardCombatPolicy.CanParticipateBloodRush(false, 1f, 1f, true, false), "Blood-rush participant eligibility checks");
Require(GuardCombatPolicy.IsLastStand(2, 5, 1f) &&
    GuardCombatPolicy.IsLastStand(1, 2, 0.6f) &&
    !GuardCombatPolicy.IsLastStand(3, 5, 1f) &&
    !GuardCombatPolicy.IsLastStand(2, 2, 1f), "Last-stand regroup/hold checks");
Require(GuardCombatPolicy.CalloutAllowed(20, 15, 10, 12) &&
    !GuardCombatPolicy.CalloutAllowed(20, 16, 10, 12) &&
    !GuardCombatPolicy.CalloutAllowed(20, 15, 13, 12) &&
    !GuardCombatPolicy.CalloutAllowed(20, 15, 10, 15), "Tactical callout anti-spam cooldown checks");
Require(GuardCombatPolicy.DecisionTemperature(9) == 0.0 &&
    GuardCombatPolicy.DecisionTemperature(7) > 0.0 &&
    GuardCombatPolicy.DecisionTemperature(4) > GuardCombatPolicy.DecisionTemperature(7) &&
    GuardCombatPolicy.DecisionCadence(9) < GuardCombatPolicy.DecisionCadence(7) &&
    GuardCombatPolicy.DecisionCadence(7) < GuardCombatPolicy.DecisionCadence(4), "Tier temperature and cadence gradient");
{
    var defTac = GuardTacticsConfig.Default;
    Require(defTac.GrenadeMinSafeDist is >= 220f and <= 320f && defTac.LowHealthRatio is >= 0.30f and <= 0.60f, "Embedded tactics.json fairness bounds");
    using var ms = new MemoryStream(System.Text.Encoding.UTF8.GetBytes(
        """{"schema":"guard-tactics/1","grenadeMinSafeDist":999,"lowHealthRatio":0.01,"bloodRushHpRatio":0.99}"""));
    var clamped = GuardTacticsConfig.LoadFromStream(ms) ?? throw new Exception("tactics clamp parse failed");
    Require(clamped.GrenadeMinSafeDist == 320f && clamped.LowHealthRatio == 0.30f && clamped.BloodRushHpRatio == 0.55f,
        "GuardTacticsConfig fairness clamping");
    double[] sc = [1.0, 0.9, 0.8];
    bool[] lg = [true, true, true];
    double[] rt = [0, 0, 0];
    int greedy = PatrolRoute.Select(sc, lg, rt, -1, 10.0, 0.0, 7);
    int sampleA = PatrolRoute.Select(sc, lg, rt, -1, 10.0, 0.5, 7);
    int sampleB = PatrolRoute.Select(sc, lg, rt, -1, 10.0, 0.5, 7);
    Require(greedy == 0 && sampleA == sampleB && sampleA is >= 0 and <= 2, "Deterministic temperature sampling");
}
Console.WriteLine("CQB combat tactics (optics/NVG, hazard doors, blood-rush, last-stand, callouts, tactics.json, tier temp) passed.");

static void Require(bool ok, string scenario)
{
    if (!ok) throw new Exception(scenario);
}

static void CheckStaggeredBurst(double time, int actorId, double delay, double cooldown)
{
    double burstUntil = 0, cooldownUntil = 0;
    Require(!GuardCombatPolicy.AllowStaggeredBurst(time, ref burstUntil, ref cooldownUntil, actorId) &&
        !GuardCombatPolicy.AllowStaggeredBurst(time, ref burstUntil, ref cooldownUntil, actorId) &&
        Math.Abs(cooldownUntil - time - delay) < 1e-9, "Overflow waits on both same-frame fire checks");
    double first = cooldownUntil;
    Require(!GuardCombatPolicy.AllowStaggeredBurst(first - 0.001, ref burstUntil, ref cooldownUntil, actorId) &&
        GuardCombatPolicy.AllowStaggeredBurst(first, ref burstUntil, ref cooldownUntil, actorId) &&
        GuardCombatPolicy.AllowStaggeredBurst(first + 0.199, ref burstUntil, ref cooldownUntil, actorId) &&
        Math.Abs(burstUntil - first - 0.20) < 1e-9, "Burst has a fixed 200 ms window");
    double end = burstUntil, next = cooldownUntil;
    Require(Math.Abs(next - end - cooldown) < 1e-9 &&
        !GuardCombatPolicy.AllowStaggeredBurst(end, ref burstUntil, ref cooldownUntil, actorId) &&
        !GuardCombatPolicy.AllowStaggeredBurst(next - 0.001, ref burstUntil, ref cooldownUntil, actorId) &&
        GuardCombatPolicy.AllowStaggeredBurst(next, ref burstUntil, ref cooldownUntil, actorId) &&
        Math.Abs(burstUntil - next - 0.20) < 1e-9, "Cooldown begins after the burst, then reopens without another lead-in");
    burstUntil = cooldownUntil = 0;
    Require(!GuardCombatPolicy.AllowStaggeredBurst(next, ref burstUntil, ref cooldownUntil, actorId) &&
        Math.Abs(cooldownUntil - next - delay) < 1e-9, "Returning to overflow starts a fresh stagger");
}

static void CheckLocalPressure(GuardPolicy n6, GuardPolicy n9, double time)
{
    Require(GuardCombatPolicy.EffectiveLocalPlayers(0, false, 0) == 1 &&
        GuardCombatPolicy.EffectiveLocalPlayers(1, false, 2) == 1 &&
        GuardCombatPolicy.EffectiveLocalPlayers(1, true, 1) == 1 &&
        GuardCombatPolicy.EffectiveLocalPlayers(1, true, 2) == 2 &&
        GuardCombatPolicy.EffectiveLocalPlayers(0, true, 4) == 2 &&
        GuardCombatPolicy.EffectiveLocalPlayers(3, true, 2) == 3, "Only two living humans on a server raise the local floor");
    Require(GuardCombatPolicy.IsPressureExempt(GuardCombatPolicy.AlertScope.FullMap) &&
        !GuardCombatPolicy.IsPressureExempt(GuardCombatPolicy.AlertScope.Garrison) &&
        !GuardCombatPolicy.IsPressureExempt(GuardCombatPolicy.AlertScope.Reinforcement),
        "Full-map hunters bypass pressure limits and consume no garrison slots");
    CheckStaggeredBurst(time, 4, 0.35, 0.97);
    CheckStaggeredBurst(time, 5, 0.45, 0.65);
    CheckStaggeredBurst(time, 6, 0.55, 0.73);
    CheckStaggeredBurst(time, 7, 0.65, 0.81);
    Require(GuardCombatPolicy.DirectFireCap(false, 0) == 2 && GuardCombatPolicy.DirectFireCap(false, 1) == 2 &&
        GuardCombatPolicy.DirectFireCap(false, 2) == 4 && GuardCombatPolicy.DirectFireCap(false, 4) == 8 &&
        GuardCombatPolicy.DirectFireCap(true, 1) == int.MaxValue, "Two direct shooters per local player outside sparring");
    Require(!GuardCombatPolicy.IsLongRangeSniperAmbush(false, false, 900f * 900f) &&
        !GuardCombatPolicy.IsLongRangeSniperAmbush(true, true, 549f * 549f) &&
        GuardCombatPolicy.IsLongRangeSniperAmbush(true, true, 550f * 550f) &&
        !GuardCombatPolicy.IsLongRangeSniperAmbush(true, false, 359f * 359f) &&
        GuardCombatPolicy.IsLongRangeSniperAmbush(true, false, 360f * 360f),
        "Only distant snipers bypass the cap, with a shorter threshold across hulls");
    Require(GuardCombatPolicy.FireSlotPriorityDist(450, false) == 450 &&
        GuardCombatPolicy.FireSlotPriorityDist(450, true) == 330 &&
        GuardCombatPolicy.FireSlotPriorityDist(100, true) == 0, "Recent slot holders keep a bounded 120 px lead");
    Require(GuardCombatPolicy.HotspotCap(0) == 3 && GuardCombatPolicy.HotspotCap(1) == 3 &&
        GuardCombatPolicy.HotspotCap(2) == 4 && GuardCombatPolicy.HotspotCap(3) == 5 && GuardCombatPolicy.HotspotCap(6) == 5 &&
        !GuardCombatPolicy.HotspotCapped(2, 4, GuardCombatPolicy.HotspotCap(1)) &&
        GuardCombatPolicy.HotspotCapped(3, 4, GuardCombatPolicy.HotspotCap(1)) &&
        !GuardCombatPolicy.HotspotCapped(3, 5, GuardCombatPolicy.HotspotCap(2)), "Local hotspot capacity");
    Require(GuardCombatPolicy.BloodRushCap(0) == 2 && GuardCombatPolicy.BloodRushCap(1) == 2 &&
        GuardCombatPolicy.BloodRushCap(2) == 3 && GuardCombatPolicy.BloodRushCap(5) == 3, "Local rush capacity");
    float soloHp = GuardCombatPolicy.EffectiveBloodRushHpRatio(false, 1, 0.55f);
    Require(soloHp == 0.45f && GuardCombatPolicy.EffectiveBloodRushHpRatio(false, 1, 0.4f) == 0.4f &&
        GuardCombatPolicy.EffectiveBloodRushHpRatio(false, 2, 0.55f) == 0.55f &&
        GuardCombatPolicy.EffectiveBloodRushHpRatio(true, 1, 0.55f) == 0.55f &&
        !GuardCombatPolicy.ShouldBloodRush(false, 0.45f, 0, false, soloHp) &&
        GuardCombatPolicy.ShouldBloodRush(false, 0.449f, 0, false, soloHp) &&
        GuardCombatPolicy.ShouldBloodRush(false, 0.5f, 20, false, soloHp), "Solo HP threshold preserves bleeding triggers");
    Require(GuardCombatPolicy.DirectiveDispatchLimit(0, 3) == 1 && GuardCombatPolicy.DirectiveDispatchLimit(1, 2) == 1 &&
        GuardCombatPolicy.DirectiveDispatchLimit(2, 1) == 2 && GuardCombatPolicy.DirectiveDispatchLimit(3, 1) == 2 &&
        GuardCombatPolicy.DirectiveDispatchLimit(2, 2) == 2 && GuardCombatPolicy.DirectiveDispatchLimit(3, 2) == 2,
        "Converge and Overwatch dispatch pairs even against a solo player");

    // Reuse both controllers across passes. Wait long enough to avoid quick-peek credit.
    var cue = Lost(time) with { Cue = CueKind.Footstep };
    n6.Decide(cue);
    n9.Decide(cue);
    n6.Decide(See(time + 1));
    n9.Decide(See(time + 1));
    Equal(GuardAction.Aim, n9.Decide(See(time + 1.259)), "N9 waits for 0.26 s");
    Equal(GuardAction.Engage, n9.Decide(See(time + 1.261)), "N9 opens after 0.26 s");
    Equal(GuardAction.Aim, n6.Decide(See(time + 1.339)), "N6 waits for 0.34 s");
    Equal(GuardAction.Engage, n6.Decide(See(time + 1.341)), "N6 opens after 0.34 s");
}

static void CheckCombatRange(GuardTacticsConfig cfg)
{
    RangeMove Move(CombatWeapon weapon, float dx, float dy = 0, bool sameHull = true, float behind = 100) =>
        GuardCombatPolicy.CombatRangeMove(weapon, sameHull, dx, dy, behind, cfg, reach: 90);
    Require(Move(CombatWeapon.Gun, -149) == RangeMove.BackStep &&
        Move(CombatWeapon.Gun, 149, behind: 45) == RangeMove.Hold &&
        Move(CombatWeapon.Gun, 150) == RangeMove.Hold && Move(CombatWeapon.Gun, -650) == RangeMove.Hold &&
        Move(CombatWeapon.Gun, 651) == RangeMove.Seek && Move(CombatWeapon.Gun, 350, 80) == RangeMove.Hold &&
        Move(CombatWeapon.Gun, 350, -81) == RangeMove.Seek && Move(CombatWeapon.Gun, 120, sameHull: false) == RangeMove.Seek,
        "Rifle fallback respects walls, range, room and deck");
    Require(Move(CombatWeapon.Sniper, 219) == RangeMove.BackStep &&
        Move(CombatWeapon.Sniper, -190, behind: 0) == RangeMove.Hold &&
        Move(CombatWeapon.Sniper, 220) == RangeMove.Hold && Move(CombatWeapon.Sniper, 359, sameHull: false) == RangeMove.Seek &&
        Move(CombatWeapon.Sniper, 360, sameHull: false) == RangeMove.Hold && Move(CombatWeapon.Sniper, 1100) == RangeMove.Hold,
        "Sniper keeps an open long sight line even across rooms");
    Require(Move(CombatWeapon.Grenade, cfg.GrenadeMinSafeDist - 1) == RangeMove.BackStep &&
        Move(CombatWeapon.Grenade, 100, behind: 45) == RangeMove.Hold &&
        Move(CombatWeapon.Grenade, cfg.GrenadeMinSafeDist) == RangeMove.Hold &&
        Move(CombatWeapon.Grenade, -cfg.GrenadeMaxThrowDist) == RangeMove.Hold &&
        Move(CombatWeapon.Grenade, cfg.GrenadeMaxThrowDist + 1) == RangeMove.Seek,
        "Grenade movement uses the team's safe and maximum throw distances");
    Require(Move(CombatWeapon.Empty, -170) == RangeMove.BackStep &&
        Move(CombatWeapon.Empty, 100, behind: 40) == RangeMove.Hold &&
        Move(CombatWeapon.Empty, 900, 120, false) == RangeMove.Hold &&
        Move(CombatWeapon.Melee, 90) == RangeMove.Hold && Move(CombatWeapon.Melee, -90, 10) == RangeMove.Advance &&
        Move(CombatWeapon.Melee, 160, sameHull: false) == RangeMove.Seek && Move(CombatWeapon.Melee, 100, 91) == RangeMove.Seek,
        "No dry pursuit or knife backpedaling, use paths for a nonlocal melee approach");
    Require(GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 0, 360, 90, cfg, swimming: true) == RangeMove.Hold &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 0, -100, 90, cfg, swimming: true) == RangeMove.BackStep &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 500, 500, 90, cfg, swimming: true) == RangeMove.Seek &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Melee, true, 160, 0, 90, cfg, 90, swimming: true) == RangeMove.Seek,
        "Swim by full distance without treating depth as a deck or walking on the spot");
    Require(GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, -40, -200, 100, cfg, clearShot: true) == RangeMove.Hold &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, false, -40, -200, 100, cfg, clearShot: true) == RangeMove.Hold &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 0, -120, 100, cfg, clearShot: true) == RangeMove.Hold &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 700, -200, 100, cfg, clearShot: true) == RangeMove.Seek &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Sniper, false, -40, -200, 100, cfg, clearShot: true) == RangeMove.Hold &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Grenade, true, 0, -120, 100, cfg, clearShot: true) == RangeMove.BackStep &&
        GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Gun, 120, -200, true) &&
        !GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Gun, 120, -200, false) &&
        !GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Gun, 700, -200, true) &&
        GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Sniper, 900, -200, true) &&
        !GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Melee, 50, -50, true) &&
        !GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Empty, 100, -100, true),
        "Hold and fire across platforms and ladders when sight is clear, keep climbing when blocked or melee");
    Require(GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 0, 80, 100, cfg, clearShot: true) == RangeMove.BackStep &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 0, 81, 100, cfg, clearShot: true) == RangeMove.Hold &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Sniper, false, 0, -81, 100, cfg, clearShot: true) == RangeMove.Hold &&
        Move(CombatWeapon.Sniper, 0, -81, false) == RangeMove.BackStep &&
        Move(CombatWeapon.Empty, 0, 120, false) == RangeMove.BackStep &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Empty, true, 0, -120, 100, cfg, clearShot: true) == RangeMove.BackStep &&
        GuardCombatPolicy.CombatRangeMove(CombatWeapon.Gun, true, 0, -120, 100, cfg, swimming: true, clearShot: true) == RangeMove.BackStep,
        "Only a clear cross-deck firearm shot suppresses close-range spacing");
    Require(GuardCombatPolicy.TrackingAim(true, 0, -160, 0, -155) &&
        !GuardCombatPolicy.TrackingAim(false, -160, 0, -160, 0) &&
        !GuardCombatPolicy.TrackingAim(true, 0, 4, 0, 150) &&
        !GuardCombatPolicy.TrackingAim(true, 100, 0, -100, 0) &&
        !GuardCombatPolicy.TrackingAim(true, float.PositiveInfinity, 0, 100, 0),
        "Only real aim with a valid cursor towards the contact can carry across the input reset");
    Require(GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Gun, 0, 650, true) &&
        !GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Gun, 0, 651, true) &&
        !GuardCombatPolicy.ShouldHoldLadder(CombatWeapon.Sniper, 0, 300, true, retreating: true) &&
        GuardCombatPolicy.WaitingForFirstArm(true, 0) && !GuardCombatPolicy.WaitingForFirstArm(false, 0) &&
        !GuardCombatPolicy.WaitingForFirstArm(true, 1) && !GuardCombatPolicy.WaitingForFirstArm(true, -1),
        "Only the first deferred selection may use the inventory fallback, never a failed selection or retreat");
    Require(GuardCombatPolicy.CanAimAtWindow(true, 0, -.01f, false) &&
        !GuardCombatPolicy.CanAimAtWindow(true, 0, .011f, false) &&
        !GuardCombatPolicy.CanAimAtWindow(true, -1, 0, false) &&
        !GuardCombatPolicy.CanAimAtWindow(true, 0, 0, true) &&
        GuardCombatPolicy.CanAimAtWindow(false, 1, 0, false),
        "Ladder breach waits for a stationary climber and never interrupts retreat");
    Require(GuardCombatPolicy.CanLeaveLadder(true, true, .99f, 2) &&
        !GuardCombatPolicy.CanLeaveLadder(true, true, 1, 2) &&
        !GuardCombatPolicy.CanLeaveLadder(false, true, .1f, 2) &&
        !GuardCombatPolicy.CanLeaveLadder(true, false, -.2f, 2),
        "Dismount only above an allowed landing within the native safe drop height");
    var lane = new GuardCombatPolicy.FireLane();
    Require(!lane.Update(.5, .5f, true) && !lane.Update(.6, .1f, false) &&
        !lane.Update(1.1, .5f, true) && lane.Update(1.2, .1f, true) &&
        lane.Update(1.99, .01f, false) && !lane.Update(2, .01f, false) &&
        !lane.Update(2.5, .5f, true) && lane.Update(2.6, .1f, true),
        "Transient blocks reset, sustained blocks seek for a bounded interval and can recover again");
}

static void CheckP2()
{
    var push = GuardCombatAction.ShootPush;
    var hold = GuardCombatAction.ShootHold;
    var none = GuardCombatAction.None;
    Require(GuardCombatPolicy.ShootingMove(hold, false, 400, 0, 60) == hold &&
        GuardCombatPolicy.ShootingMove(push, true, 400, 0, 60) == push &&
        GuardCombatPolicy.ShootingMove(push, true, -400, 0, 60) == push &&
        GuardCombatPolicy.ShootingMove(push, true, 140, 0, 60) == hold &&
        GuardCombatPolicy.ShootingMove(push, true, 400, 0, 45) == hold &&
        GuardCombatPolicy.ShootingMove(push, false, 400, 0, 60) == none &&
        GuardCombatPolicy.ShootingMove(push, true, 400, 81, 60) == none &&
        GuardCombatPolicy.ShootingMove(none, true, 400, 0, 60) == none &&
        !GuardCombatPolicy.ShouldNeuralWallbang(hold) && !GuardCombatPolicy.ShouldNeuralWallbang(push),
        "Visible shooting movement must stay on deck, keep distance and never authorize blind fire");
    float travel = 0;
    Require(!GuardCombatPolicy.Footstep(ref travel, 0, true, false, true) &&
        !GuardCombatPolicy.Footstep(ref travel, 7, true, false, true) &&
        GuardCombatPolicy.Footstep(ref travel, 1, true, false, true) &&
        !GuardCombatPolicy.Footstep(ref travel, float.PositiveInfinity, true, false, true) && travel == 0 &&
        !GuardCombatPolicy.Footstep(ref travel, 40, true, true, false) &&
        GuardCombatPolicy.Footstep(ref travel, 25, true, true, false) &&
        !GuardCombatPolicy.Footstep(ref travel, 50, true, true, false) && travel == 0,
        "Footsteps need travel on the same boat and reset on a teleport");
    Require(!GuardCombatPolicy.OrdinaryGarrison("deep_separatist_leader_hard") &&
        !GuardCombatPolicy.OrdinaryGarrison("deep_co_leader") &&
        !GuardCombatPolicy.OrdinaryGarrison("deep_co_soldier_elite") &&
        GuardCombatPolicy.OrdinaryGarrison("deep_separatist_sniper_moderate") &&
        GuardCombatPolicy.IsSquadLeader("deep_grizzlies_leader_elite") &&
        GuardCombatPolicy.IsSquadLeader("deep_co_leader") &&
        !GuardCombatPolicy.IsSquadLeader("deep_grizzlies_heavy_gl_elite") &&
        GuardCombatPolicy.NeuralCombatMission("deep_destory_grizzlies_base_hard") &&
        GuardCombatPolicy.NeuralCombatMission("deep_destory_pigcatteam_nightmare_first") &&
        GuardCombatPolicy.NeuralCombatMission("deep_meet_on_the_battleground_separatists") &&
        !GuardCombatPolicy.NeuralCombatMission("deep_mine_sulfur_mineral") &&
        !GuardCombatPolicy.NeuralCombatMission(null), "Station leadership & neural combat missions");
    Require(GuardCombatPolicy.Role("deep_co_sniper",false) == GuardTacticalRole.Sniper &&
        GuardCombatPolicy.Role("deep_co_soldier",false) == GuardTacticalRole.Assault &&
        GuardCombatPolicy.Role("deep_separatist_soldier_hard",false) == GuardTacticalRole.Assault &&
        GuardCombatPolicy.Role("deep_co_soldier",true) == GuardTacticalRole.Sniper &&
        GuardCombatPolicy.Role("deep_co_striker",false) == GuardTacticalRole.Assault &&
        GuardCombatPolicy.Role("deep_separatist_dreadnaught",false) == GuardTacticalRole.Heavy &&
        GuardCombatPolicy.Role("deep_grizzlies_heavy_gl_elite",false) == GuardTacticalRole.Grenadier &&
        GuardCombatPolicy.Role("deep_co_blaster",false) == GuardTacticalRole.Grenadier &&
        GuardCombatPolicy.Role("deep_medicaldoctor_enemy",false) == GuardTacticalRole.Medic &&
        GuardCombatPolicy.Role("deep_grizzlies_political_commissar",false) == GuardTacticalRole.Medic,
        "Tactical roles and scope override");
    Require(GuardCombatPolicy.Overwatch(1,550) && GuardCombatPolicy.Overwatch(2,810) &&
        !GuardCombatPolicy.Overwatch(0,800) && !GuardCombatPolicy.Overwatch(3,900) &&
        !GuardCombatPolicy.Overwatch(1,549), "Overwatch adjacency and corridor width");
    double supWin = GuardTacticsConfig.Default.SuppressWindow;
    float healEdge = GuardTacticsConfig.Default.HealHpThreshold;
    for (int tier = 3; tier <= 9; tier++)
    {
        Require(GuardCombatPolicy.Suppress(tier,false,CueKind.LastSeen,supWin - 0.01,.59,10,30,true) == (tier >= 6),
            "Suppression tier");
        Require(GuardCombatPolicy.SpacingOffset(tier,300,369,1,true,false,0,900) == (tier >= 6 ? -140 : 0),
            "Spacing tier");
        Require(GuardCombatPolicy.ShouldHeal(tier,6,6,false,healEdge - 0.01f,0) == (tier >= 6), "Treatment tier");
        Require(GuardCombatPolicy.ClearRoom(tier,219,true,true,true,true) == (tier >= 8), "Entry tier");
        Require(GuardCombatPolicy.WaitForEntry(tier,179,true,false,1.49,false) == (tier >= 8), "Sync tier");
    }
    Require(!GuardCombatPolicy.Suppress(6,true,CueKind.LastSeen,.1,.1,20,30,true) &&
        !GuardCombatPolicy.Suppress(7,false,CueKind.Report,.1,.1,20,30,true) &&
        !GuardCombatPolicy.Suppress(8,false,CueKind.LastSeen,supWin + 0.01,.1,20,30,true) &&
        !GuardCombatPolicy.Suppress(8,false,CueKind.LastSeen,.8,.6,20,30,true) &&
        GuardCombatPolicy.Suppress(8,false,CueKind.LastSeen,2.2,1.5,20,30,true,throughSmoke:true) &&
        !GuardCombatPolicy.Suppress(8,false,CueKind.LastSeen,2.6,1.5,20,30,true,throughSmoke:true) &&
        !GuardCombatPolicy.Suppress(9,false,CueKind.LastSeen,.1,.1,9,30,true) &&
        !GuardCombatPolicy.Suppress(9,false,CueKind.LastSeen,.1,.1,0,0,true) &&
        !GuardCombatPolicy.Suppress(9,false,CueKind.LastSeen,.1,.1,20,30,false), "Suppression cutoffs, smoke blind-fire, ammo and visibility");
    Require(!GuardCombatPolicy.AggressiveDoorBreach(true,false,canAccess:true) &&
        !GuardCombatPolicy.AggressiveDoorBreach(false,false,canAccess:false) &&
        !GuardCombatPolicy.AggressiveDoorBreach(true,true,canAccess:false) &&
        GuardCombatPolicy.AggressiveDoorBreach(true,false,canAccess:false),
        "Only a fully closed, intact, inaccessible door can be breached regardless of role or pursuit");
    Require(!GuardCombatPolicy.CanBreachRouteWall(false,99,false,true) &&
        !GuardCombatPolicy.CanBreachRouteWall(true,-1,false,true) &&
        !GuardCombatPolicy.CanBreachRouteWall(true,1,false,true) &&
        !GuardCombatPolicy.CanBreachRouteWall(true,4,false,true) &&
        !GuardCombatPolicy.CanBreachRouteWall(true,99,true,true) &&
        !GuardCombatPolicy.CanBreachRouteWall(true,99,false,false) &&
        GuardCombatPolicy.CanBreachRouteWall(true,99,false,true),
        "Require a matching failed seek, disconnected rooms, no passage and a shared wall");
    Require(!GuardCombatPolicy.CanBreakSurface(100,0,30,30,false,.1f,4) &&
        !GuardCombatPolicy.CanBreakSurface(10,10,0,30,false,.1f,4) &&
        !GuardCombatPolicy.CanBreakSurface(10,10,1,30,false,.1f,-.01) &&
        !GuardCombatPolicy.CanBreakSurface(100,3,30,30,false,.1f,4) &&
        !GuardCombatPolicy.CanBreakSurface(100,.5f,60,60,true,.05f,4) &&
        !GuardCombatPolicy.CanBreakSurface(100,50,1,30,false,.1f,4) &&
        !GuardCombatPolicy.CanBreakSurface(100,50,4,30,true,.1f,4) &&
        !GuardCombatPolicy.CanBreakSurface(100,50,5,30,true,1,.99) &&
        GuardCombatPolicy.CanBreakSurface(100,50,5,30,true,1,1) &&
        GuardCombatPolicy.CanBreakSurface(50,50,4,30,true,1,0) &&
        GuardCombatPolicy.CanBreakSurface(100,50,2,30,false,1,1) &&
        GuardCombatPolicy.CanBreakSurface(3,3,1,30,false,1,0),
        "Effective damage must finish the remaining section or door with current rounds, reserve and time");
    Require(GuardCombatPolicy.BreachSeconds(8,0,.5f,0,0) == 5 - .61 &&
        GuardCombatPolicy.BreachSeconds(8,0,.5f,1,.25f) == 5 - (.61 + 1) - .25 &&
        GuardCombatPolicy.BreachSeconds(8,3,1,.5f,.25f) == .75 &&
        !GuardCombatPolicy.CanBreakSurface(70,10,8,8,false,.8f,GuardCombatPolicy.BreachSeconds(8,0,0,0,0)),
        "Aiming can absorb reload time, but bot trigger delay, charging and follow-up shots must fit");
    Require(!GuardCombatPolicy.CanWallPierce(true,true,4,2,2) &&
        !GuardCombatPolicy.CanWallPierce(true,true,4,3,3) &&
        GuardCombatPolicy.CanWallPierce(true,true,4,3,2) &&
        GuardCombatPolicy.CanWallPierce(true,true,4,-1,3) &&
        !GuardCombatPolicy.CanWallPierce(true,true,3,-1,3) &&
        !GuardCombatPolicy.CanWallPierce(true,true,3,0,0),
        "The last penetrated surface must leave another hit for the target");
    Require(GuardCombatPolicy.FreshHeatAnchor(true,1.8) && !GuardCombatPolicy.FreshHeatAnchor(true,1.81) &&
        !GuardCombatPolicy.FreshHeatAnchor(false,0) && !GuardCombatPolicy.FreshHeatAnchor(true,-.1),
        "Visual and radio anchors must be current and local to the observer's submarine");
    Require(GuardPolicy.InitialAim(8,.22) == GuardAction.Notice &&
        GuardPolicy.InitialAim(8,.23) == GuardAction.Aim &&
        GuardPolicy.InitialAim(8,.61) == GuardAction.Engage &&
        GuardPolicy.InitialAim(6,.61) == GuardAction.Aim &&
        GuardPolicy.InitialAim(6,.72) == GuardAction.Engage, "Breach aim keeps the unalerted reaction delay");
    Require(GuardCombatPolicy.AdaptiveSectorRadius(10) == 2 &&
        GuardCombatPolicy.AdaptiveSectorRadius(14) == 3 &&
        GuardCombatPolicy.HotspotCapped(5,12) &&
        !GuardCombatPolicy.HotspotCapped(4,12) &&
        !GuardCombatPolicy.HotspotCapped(5,5), "Small-map adaptive sector & engagement cap");
    Require(GuardCombatPolicy.SpacingOffset(6,300,250,-1,true,false,0,420) == 120 &&
        GuardCombatPolicy.SpacingOffset(7,300,300,1,false,false,0,900) == 0 &&
        GuardCombatPolicy.SpacingOffset(7,300,300,1,true,false,0,900) == -140 &&
        GuardCombatPolicy.SpacingOffset(7,300,370,1,true,false,0,900) == 0 &&
        GuardCombatPolicy.SpacingOffset(7,300,349,1,true,true,0,900) == 0 &&
        GuardCombatPolicy.SpacingOffset(7,300,299,1,true,false,0,900) == 0 &&
        GuardCombatPolicy.SpacingOffset(7,110,120,1,true,false,20,900) == 0 &&
        GuardCombatPolicy.SpacingOffset(7,300,340,1,true,false,0,900,crowd:1,areaThreat:false) == 0 &&
        GuardCombatPolicy.SpacingOffset(7,300,340,1,true,false,0,900,crowd:1,areaThreat:true) == -140 &&
        GuardCombatPolicy.SpacingOffset(7,300,340,1,true,false,0,900,crowd:2,areaThreat:false) == -140, "Spacing ties, crouch, 2-man focus fire and hull bounds");
    Require(GuardCombatPolicy.GrenadeReady(10,6) && !GuardCombatPolicy.GrenadeReady(9.99,6), "Squad throw cooldown");
    Require(!GuardCombatPolicy.CanUseMelee(true, 0, 75, true, GuardCombatAction.ShootPush) &&
        GuardCombatPolicy.CanUseMelee(true, -75, 75, true, GuardCombatAction.Melee) &&
        GuardCombatPolicy.CanUseMelee(true, 75, 75, false, GuardCombatAction.None) &&
        !GuardCombatPolicy.CanUseMelee(true, -76, 75, false, GuardCombatAction.None) &&
        !GuardCombatPolicy.CanUseMelee(false, 0, 75, false, GuardCombatAction.None) &&
        !GuardCombatPolicy.CanUseMelee(false, 0, 75, true, GuardCombatAction.Melee) &&
        !GuardCombatPolicy.CanUseMelee(true, 76, 75, true, GuardCombatAction.Melee) &&
        GuardCombatPolicy.CanUseMelee(false, 200, 75, false, GuardCombatAction.None, exhausted: true) &&
        !GuardCombatPolicy.CanUseMelee(false, 0, 0, false, GuardCombatAction.None, exhausted: true), "Melee chamber, hull, height and exhausted fallback");
    Require(GuardCombatPolicy.IsAllyBlockingLineOfFire(0, 100, 300, 100, 120, 105, false) &&
        !GuardCombatPolicy.IsAllyBlockingLineOfFire(0, 100, 300, 100, 120, 105, true) &&
        !GuardCombatPolicy.IsAllyBlockingLineOfFire(0, 100, 300, 100, -40, 100, false) &&
        !GuardCombatPolicy.IsAllyBlockingLineOfFire(0, 100, 300, 100, 290, 100, false) &&
        !GuardCombatPolicy.IsAllyBlockingLineOfFire(0, 100, 300, 100, 120, 160, false), "Standing ally line-of-fire block");
    Require(!GuardCombatPolicy.Confirmed(CueKind.Footstep,0) && !GuardCombatPolicy.Confirmed(CueKind.Thermal,1) &&
        !GuardCombatPolicy.Confirmed(CueKind.Report,1,false) && GuardCombatPolicy.Confirmed(CueKind.Report,1,true) &&
        !GuardCombatPolicy.Confirmed(CueKind.LastSeen,4), "Stale or unconfirmed entry cue");
    Require(!GuardCombatPolicy.ClearRoom(9,220,true,true,true,true) &&
        !GuardCombatPolicy.ClearRoom(9,150,false,true,true,true) &&
        !GuardCombatPolicy.ClearRoom(9,150,true,false,true,true) &&
        !GuardCombatPolicy.ClearRoom(9,150,true,true,false,true) &&
        !GuardCombatPolicy.ClearRoom(9,150,true,true,true,false), "Entry door, ally and cooldown");
    Require(!GuardCombatPolicy.WaitForEntry(8,180,true,false,0,false) &&
        !GuardCombatPolicy.WaitForEntry(8,140,false,false,0,false) &&
        !GuardCombatPolicy.WaitForEntry(8,140,true,true,0,false) &&
        !GuardCombatPolicy.WaitForEntry(8,140,true,false,1.5,false) &&
        !GuardCombatPolicy.WaitForEntry(8,140,true,false,.1,true), "Sync release on arrival, timeout or interruption");
    Require(GuardCombatPolicy.ShouldHeal(6,6,6,false,healEdge,15) &&
        !GuardCombatPolicy.ShouldHeal(6,6,6,false,healEdge,14.99f) &&
        GuardCombatPolicy.ShouldHeal(6,6,6,false,healEdge - 0.05f,0) &&
        !GuardCombatPolicy.ShouldHeal(6,5.9,6,false,.4f,30) &&
        !GuardCombatPolicy.ShouldHeal(6,6,6,true,.4f,30), "Treatment cooldown, bleeding and line of sight");
    Require(GuardCombatPolicy.CanScavenge(false,false,true,4,4) &&
        !GuardCombatPolicy.CanScavenge(true,false,true,4,4) &&
        !GuardCombatPolicy.CanScavenge(false,true,true,4,4) &&
        !GuardCombatPolicy.CanScavenge(false,false,false,4,4) &&
        !GuardCombatPolicy.CanScavenge(false,false,true,3.99,4) &&
        GuardCombatPolicy.LootExpired(10,4) && !GuardCombatPolicy.LootExpired(9.99,4), "Rearm window");
    Require(GuardCombatPolicy.CanTake(true,false,true,false) && GuardCombatPolicy.CanTake(false,true,false,true) &&
        !GuardCombatPolicy.CanTake(false,false,true,true) && !GuardCombatPolicy.CanTake(true,false,false,false),
        "Only usable ground or corpse supplies");
    // Alert-zone scoping: Wave 1 garrison <=3h & <=1800px, Wave 2/3 reinforcement <=5h & <=3000px,
    // contract hunters (FullMap) and 5v5 sparring unrestricted.
    Require(GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, 0, 0f) &&
        GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, 3, 1800f * 1800f) &&
        !GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, 4, 900f * 900f) &&
        !GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, 1, 1801f * 1801f) &&
        !GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, 99, 500f * 500f) &&
        GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, -1, 1200f * 1200f) &&
        !GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Garrison, -1, 1900f * 1900f),
        "Garrison alert zone bounds");
    Require(GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Reinforcement, 5, 3000f * 3000f) &&
        !GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Reinforcement, 6, 1200f * 1200f) &&
        !GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.Reinforcement, 2, 3001f * 3001f),
        "Reinforcement alert zone bounds");
    Require(GuardCombatPolicy.WithinAlertZone(false, GuardCombatPolicy.AlertScope.FullMap, 99, 99999f * 99999f) &&
        GuardCombatPolicy.WithinAlertZone(true, GuardCombatPolicy.AlertScope.Garrison, 99, 99999f * 99999f),
        "FullMap contract hunter and SparringMode unrestricted");
    const GuardCombatPolicy.AlertScope garrison = GuardCombatPolicy.AlertScope.Garrison;
    const GuardCombatPolicy.AlertScope reserve = GuardCombatPolicy.AlertScope.Reinforcement;
    Require(GuardCombatPolicy.WithinPatrolSector(false, garrison, 3, 3, 1800f * 1800f, false, false) &&
        !GuardCombatPolicy.WithinPatrolSector(false, garrison, 3, 4, 500f * 500f, true, true) &&
        !GuardCombatPolicy.WithinPatrolSector(false, garrison, 3, 1, 1801f * 1801f, false, false) &&
        !GuardCombatPolicy.WithinPatrolSector(false, garrison, 2, 3, 100f, true, true) &&
        GuardCombatPolicy.WithinPatrolSector(false, reserve, 5, 5, 3000f * 3000f, false, false) &&
        !GuardCombatPolicy.WithinPatrolSector(false, reserve, 5, 6, 1500f * 1500f, true, true) &&
        !GuardCombatPolicy.WithinPatrolSector(false, reserve, 5, 2, 3001f * 3001f, true, true) &&
        GuardCombatPolicy.WithinPatrolSector(false, GuardCombatPolicy.AlertScope.FullMap, 3, 99, float.MaxValue, false, false),
        "Post limits apply to selected and retained waypoints, including sweeps and confirmed clues");
    // Keep the test inputs off the heap on .NET 8, even before tiered optimization.
    ReadOnlySpan<double> scores = stackalloc double[] { 0.2, 0.9 };
    ReadOnlySpan<bool> legal = stackalloc bool[] { false, false };
    ReadOnlySpan<double> retryAfter = stackalloc double[] { 0.0, 0.0 };
    Require(GuardCombatPolicy.WithinPatrolSector(true, garrison, 3, 6, float.MaxValue, true, true) &&
        !GuardCombatPolicy.WithinPatrolSector(true, garrison, 3, 6, 0, true, false) &&
        !GuardCombatPolicy.UseSectorMask(true, false) && GuardCombatPolicy.UseSectorMask(true, true) &&
        GuardCombatPolicy.UseSectorMask(false, false) &&
        PatrolRoute.Select(scores, legal, retryAfter, -1, 10, 0.35) == -1,
        "Only sparring can fall back to an unrestricted patrol mask");
    var timed = new GuardCombatCover();
    Require(timed.Advance(10, false, 1, false, true, true) &&
        timed.Advance(11.79, false, 1, false, true, true) &&
        !timed.Advance(11.8, false, 1, false, true, true) && !timed.Active &&
        !timed.Advance(14.99, false, 1, false, true, true) &&
        timed.Advance(15, false, 1, false, true, true) &&
        !timed.Advance(15.1, false, 1, false, false, true),
        "Repeated neural cover expires at 1.8s, cools down and clears on route loss");
    // Avoid-target latching prevents up/down stair oscillation across hull boundaries.
    Require(GuardCombatPolicy.ShouldRepickAvoidTarget(false, false, true, 10, 9.5, 400f * 400f, 300f * 300f) &&
        GuardCombatPolicy.ShouldRepickAvoidTarget(true, true, true, 10, 9.5, 400f * 400f, 300f * 300f) &&
        !GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, true, 11.5, 9.5, 200f * 200f, 80f * 80f) &&
        !GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, false, 10.5, 9.5, 200f * 200f, 80f * 80f) &&
        GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, false, 11.0, 9.5, 200f * 200f, 80f * 80f) &&
        !GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, false, 11.0, 9.5, 40f * 40f, 300f * 300f),
        "Avoid-target commit and stair hysteresis");
    Require(GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, true, 10, 9.9, 40000, 10000, 220, 141 * 141) &&
        !GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, true, 10, 9.9, 40000, 10000, 220, 140 * 140) &&
        GuardCombatPolicy.KeepGrenade(140 * 140, 10000) && !GuardCombatPolicy.KeepGrenade(141 * 141, 10000),
        "A rolling grenade can break stair commitment without switching for small distance changes");
    ReadOnlySpan<(float X, float Y)> bombs = [(0, 0), (500, 0)];
    Require(GuardCombatPolicy.NearestThreatSq(480, 0, bombs) == 400 &&
        GuardCombatPolicy.NearestThreatSq(250, 0, bombs) == 62500 &&
        GuardCombatPolicy.AvoidRank(62500, 220, true, true) > GuardCombatPolicy.AvoidRank(90000, 220, false, true) &&
        GuardCombatPolicy.AvoidRank(90000, 220, false, true) > GuardCombatPolicy.AvoidRank(160000, 220, false, false) &&
        GuardCombatPolicy.AvoidRank(400, 220, true, true) < GuardCombatPolicy.AvoidRank(62500, 220, false, false),
        "A safe local floor beats a detour, but a second grenade can invalidate it");
    Require(!GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, false, 3, 2, 0, 300 * 300, 140) &&
        GuardCombatPolicy.ShouldRepickAvoidTarget(true, false, false, 3, 2, 0, 300 * 300, 600 + 64) &&
        !GuardCombatPolicy.RouteStalled(true, true, 4) &&
        !GuardCombatPolicy.RouteStalled(false, true, .24) && GuardCombatPolicy.RouteStalled(false, true, .25) &&
        !GuardCombatPolicy.RouteStalled(false, false, 1.39) && GuardCombatPolicy.RouteStalled(false, false, 1.4),
        "Smoke clearance uses the effect radius, and a completed route cannot stall");
}

CheckCombatRange(new GuardTacticsConfig { GrenadeMinSafeDist = 310f, GrenadeMaxThrowDist = 805f });
CheckP2();
var pressureN6 = new GuardPolicy(6);
var pressureN9 = new GuardPolicy(9);
CheckLocalPressure(pressureN6, pressureN9, 0);
long beforeP2 = GC.GetAllocatedBytesForCurrentThread();
for (int i = 1; i <= 10000; i++)
{
    CheckCombatRange(tac);
    CheckP2();
    CheckLocalPressure(pressureN6, pressureN9, 2 * i);
}
long bytesP2 = GC.GetAllocatedBytesForCurrentThread() - beforeP2;
Require(bytesP2 == 0, "P2-A pure rules allocated on hot path");
Console.WriteLine($"P2-A combat range, roles, overwatch, suppression, spacing, stagger, entry, treatment, rearm and local pressure passed, {bytesP2/10000d:F3} B/pass.");

// Verify blindspot exploration tie-breaker breaks 24s saturation without affecting clue-active scoring or allocating.
var expRoute = new PatrolRoute(4);
expRoute.Arrive(0, 10.0);
expRoute.Arrive(1, 15.0);
expRoute.Receive(2, -1, 18.0);
double[] expScores = [0.60, 0.55, 0.40, 0.35];
bool[] expLegal = [true, true, true, true];
double[] expRetry = [0, 0, 0, 0];
Require(PatrolRoute.Select(expScores, expLegal, expRetry, -1, 40.0, 0.0, 7, expRoute, 0.0) == 0, "Clue-active select ignores exploration bonus");
Require(PatrolRoute.Select(expScores, expLegal, expRetry, -1, 40.0, 0.0, 7, expRoute, 1.0) == 3, "Pure search prefers never-visited blindspot over 25s-saturated hub");
long beforeExp = GC.GetAllocatedBytesForCurrentThread();
for (int i = 0; i < 10000; i++)
    PatrolRoute.Select(expScores, expLegal, expRetry, -1, 40.0, 0.0, 7, expRoute, 1.0);
long bytesExp = GC.GetAllocatedBytesForCurrentThread() - beforeExp;
Require(bytesExp == 0, "Exploration bonus select allocated on hot path");
Console.WriteLine($"Blindspot exploration tie-breaker passed, {bytesExp/10000d:F3} B/pass.");
