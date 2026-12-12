namespace HeadshotOnly;

/// <summary>
/// Rule for the fatal headshot afflictions (ported from
/// Lua/Scripts/PeachTechnology/HeadShotOnly.lua).
///
/// deep_headshot_deadly and deep_headshot_deadly_irresistible are scaled against human max health,
/// so they may only be applied to human heads. Everything else (non-humans, other limbs, no limb)
/// is dropped; otherwise monsters die to a single hit and leg shots count as headshots.
///
/// Deliberately free of game types: the rule is a pure function shared by both ends. The hot path
/// does not call it; the patch compares <c>AfflictionPrefab.UintIdentifier</c> and only falls back
/// here when the cache is not ready, so this doubles as the readable specification.
/// </summary>
internal static class HeadshotOnlyRule
{
    internal const string Deadly = "deep_headshot_deadly";
    internal const string DeadlyIrresistible = "deep_headshot_deadly_irresistible";

    /// <summary>
    /// Lengths act as a cheap filter: almost every other affliction identifier differs in length,
    /// so one int compare rejects it before entering the case-insensitive character loop.
    /// </summary>
    private static readonly int DeadlyLength = Deadly.Length;
    private static readonly int IrresistibleLength = DeadlyIrresistible.Length;

    /// <summary>Whether the identifier is a restricted fatal headshot affliction (case-insensitive, allocation free).</summary>
    internal static bool IsDeadlyHeadshot(string? identifier)
    {
        if (identifier is null) { return false; }

        int length = identifier.Length;
        if (length == DeadlyLength)
        {
            return string.Equals(identifier, Deadly, StringComparison.OrdinalIgnoreCase);
        }

        if (length == IrresistibleLength)
        {
            return string.Equals(identifier, DeadlyIrresistible, StringComparison.OrdinalIgnoreCase);
        }

        return false;
    }
}
