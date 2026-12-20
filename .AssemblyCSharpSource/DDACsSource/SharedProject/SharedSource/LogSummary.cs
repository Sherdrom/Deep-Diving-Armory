namespace DeepDivingArmory;

/// <summary>
/// Keeps the one-line console summaries short. The full list is still used for change detection;
/// only the printed preview is cut, so long rule sets no longer flood the console.
/// </summary>
internal static class LogSummary
{
    internal const int MaxLength = 160;

    internal static string Shorten(string text) =>
        text.Length <= MaxLength ? text : string.Concat(text.AsSpan(0, MaxLength), " ...");
}
