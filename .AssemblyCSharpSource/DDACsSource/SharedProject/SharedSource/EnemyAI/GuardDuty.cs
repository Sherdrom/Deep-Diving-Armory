namespace DDA.EnemyAI;

internal enum DutyAction { Follow, Anchor, Patrol }

// Observation bits from the guard's own assignment, location, current clue and observed allies.
// The trainer caches the possible evaluations. The game uses the identical mapping.
internal readonly record struct DutyObservation(bool Hunter, bool Fresh, bool ClueAtPost,
    bool AtPost, bool PostCovered, bool Repeated, bool SquadReport = false, bool AtClueRoom = false)
{
    internal int Key => (Hunter ? 1 : 0) | (Fresh ? 2 : 0) | (ClueAtPost && Fresh ? 4 : 0) |
        (AtPost ? 8 : 0) | (PostCovered ? 16 : 0) | (Repeated && Fresh ? 32 : 0) |
        (SquadReport && Fresh ? 64 : 0) | (AtClueRoom && Fresh ? 128 : 0);
    internal static DutyAction[] Policy(GuardNetwork network)
    {
        var table = new DutyAction[1 << network.InputCount];
        Span<float> x = stackalloc float[network.InputCount];
        for (int key = 0; key < table.Length; key++)
        {
            for (int i = 0; i < x.Length; i++) { x[i] = (key >> i) & 1; }
            table[key] = (DutyAction)network.Predict(x);
        }
        return table;
    }
}
