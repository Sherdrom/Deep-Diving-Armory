namespace DDA.EnemyAI;

// Scratch builds only. PatrolRoute adds a small term even when base scores differ.
internal sealed record PatrolSalt(string Seat, int ActualId, uint? Seed, int Salt)
{
    public string Version => "paired-v1";
    public string Mode => Seed.HasValue ? "paired" : "native";

    internal static PatrolSalt Resolve(string seat, int actualId, uint? seed = null)
    {
        int slot = seat switch { "h0" => 0, "h1" => 1, _ => -1 };
        if (slot < 0 || seed is null) return new(seat, actualId, null, actualId);
        int salt = unchecked((int)(seed.Value * 2654435761u + (uint)slot));
        return new(seat, actualId, seed, salt);
    }
}
