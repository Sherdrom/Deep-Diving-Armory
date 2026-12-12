namespace LimbDamageMultiplier;

/// <summary>
/// Configuration of the limb damage multipliers: which weapons scale which afflictions on which
/// limbs. Ported from Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua (same four weapons, same
/// +50% on the six lower-body limbs, gunshot wounds only).
///
/// A multiplier below 1 reduces damage. Limbs are a plain array because the profile is only
/// evaluated once per attack, not per affliction instance.
/// </summary>
internal static class LimbDamageMultiplierRule
{
    /// <summary>Multiplier, affected limbs and affected afflictions of one weapon.</summary>
    internal sealed class Profile
    {
        private static readonly LimbType[] LowerBody =
        [
            LimbType.LeftThigh, LimbType.RightThigh, LimbType.LeftLeg,
            LimbType.RightLeg, LimbType.LeftFoot, LimbType.RightFoot,
        ];

        private static readonly string[] GunshotWounds = ["gunshotwound"];

        internal Profile(float multiplier, LimbType[]? limbs = null, string[]? afflictions = null)
        {
            Multiplier = multiplier;
            Limbs = limbs ?? LowerBody;
            Afflictions = afflictions ?? GunshotWounds;
            AllMask = Afflictions.Length >= 64 ? ulong.MaxValue : (1UL << Afflictions.Length) - 1UL;
        }

        internal float Multiplier { get; }
        internal LimbType[] Limbs { get; }
        internal string[] Afflictions { get; }

        /// <summary>Every affliction consumed once: the pending record can then be dropped.</summary>
        internal ulong AllMask { get; }

        internal bool AffectsLimb(LimbType type) => Array.IndexOf(Limbs, type) >= 0;

        internal int IndexOfAffliction(string identifier)
        {
            for (int i = 0; i < Afflictions.Length; i++)
            {
                // Identifier comparisons in Barotrauma are case-insensitive; keep the same here.
                if (string.Equals(Afflictions[i], identifier, StringComparison.OrdinalIgnoreCase)) { return i; }
            }

            return -1;
        }
    }

    private static readonly Dictionary<string, Profile> Profiles = new(StringComparer.OrdinalIgnoreCase)
    {
        ["deep_mac10"] = new(1.5f),
        ["deep_thompson"] = new(1.5f),
        ["deep_vector"] = new(1.5f),
        ["deep_ump45"] = new(1.5f),
    };

    internal static int Count => Profiles.Count;

    internal static bool TryGet(string? weaponIdentifier, out Profile profile)
    {
        if (weaponIdentifier is null)
        {
            profile = null!;
            return false;
        }

        return Profiles.TryGetValue(weaponIdentifier, out profile!);
    }
}
