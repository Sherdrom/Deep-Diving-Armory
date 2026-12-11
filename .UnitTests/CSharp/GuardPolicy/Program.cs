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
    var p = new GuardPolicy(tier);
    for (int frame = 0; frame < 90; frame++)
    {
        double t = frame / 60d;
        Equal(t < notice ? GuardAction.Notice : t < reaction ? GuardAction.Aim : GuardAction.Engage,
            p.Decide(See(t)), $"N{tier} first contact frame {frame}");
    }
    Equal(GuardAction.Investigate, p.Decide(Lost(1.51)), "lost sight immediately");
    Equal(GuardAction.Notice, p.Decide(See(1.55)), "quick peek cannot aim on its first frame");
    Equal(GuardAction.Aim, p.Decide(See(1.76)), "reacquisition preserves limited preparation");
    Equal(GuardAction.Notice, p.Decide(See(1.97, 2)), "different contact gets no credit");
    Equal(GuardAction.Investigate, p.Decide(Lost(2.1)), "different exit");
    Equal(GuardAction.Notice, p.Decide(See(4, 2)), "long gap resets preparation");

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
