using System.Globalization;

namespace DDA.EnemyAI;

// One explicitly armed, post-contact decision. The combat controller keeps ownership
// of vision, reaction delays, equipment and the actual execution of the chosen action.
internal sealed class GuardTrial
{
    private static readonly string[] Choices = ["search", "hold", "return"];
    private readonly string mode;
    private readonly GuardNetwork? network;
    private bool sawContact, closed;
    private string choice = "-", baseline = "-", features = "-";
    private double started = -1, reacquired = -1;

    private GuardTrial(string mode, GuardNetwork? network) { this.mode = mode; this.network = network; }

    internal static GuardTrial? Create(string mode, string? packed)
    {
        if (mode != "net")
        {
            return packed == null && (mode == "rule" || Array.IndexOf(Choices, mode) >= 0) ? new(mode, null) : null;
        }
        var network = GuardNetwork.Load(packed);
        return network == null ? null : new(mode, network);
    }

    internal GuardAction Decide(GuardObservation o, GuardAction rule, int losses, float toClue, float toPost,
        float clueToPost, float lastMotion)
    {
        if (o.Contact != 0)
        {
            sawContact = true;
            if (started >= 0 && reacquired < 0) { reacquired = o.Time - started; closed = true; }
            return rule;
        }
        bool eligible = o.Cue == CueKind.LastSeen && o.CueAge < 5.5 &&
            rule is GuardAction.Search or GuardAction.Investigate or GuardAction.Hold or GuardAction.Return;
        if (!eligible || !sawContact || closed)
        {
            if (!eligible && started >= 0) { closed = true; }
            return rule;
        }
        if (started < 0)
        {
            float[] input = [Math.Clamp(toClue / 400, 0, 1), Math.Clamp(toPost / 400, 0, 1),
                Math.Clamp(clueToPost / 400, 0, 1), Math.Clamp(lastMotion, -1, 1),
                Math.Clamp(losses, 0, 3) / 3f, o.AnotherGuardResponding ? 1 : 0];
            features = string.Join(",", Array.ConvertAll(input, v => v.ToString("R", CultureInfo.InvariantCulture)));
            started = o.Time;
            baseline = rule.ToString();
            choice = mode == "net" ? Choices[network!.Predict(input)] : mode;
        }
        return choice switch
        {
            "search" => o.AtCue ? GuardAction.Search : GuardAction.Investigate,
            "hold" => GuardAction.Hold,
            "return" => o.AwayFromPost ? GuardAction.Return : GuardAction.Hold,
            _ => rule
        };
    }

    internal string Describe() => FormattableString.Invariant(
        $"DDAEXP1 mode={mode} choice={choice} rule={baseline} x={features} start={started:R} reacquired={reacquired:R}");
}
