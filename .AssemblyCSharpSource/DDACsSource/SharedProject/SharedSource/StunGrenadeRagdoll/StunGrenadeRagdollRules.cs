using System.Globalization;
using System.Xml.Linq;

namespace StunGrenadeRagdoll;

/// <summary>
/// Per-explosion ragdoll + flash rule parsed from a <c>&lt;Explosion&gt;</c> element:
/// <c>deep_ragdollseconds</c> (how long creatures in range are knocked into ragdoll state),
/// <c>deep_ragdollseconds_ragdolled</c> (optional forced stun seconds applied to creatures already in ragdoll state,
/// overriding <c>deep_blockbyragdoll</c> for stun without disabling flash immunity),
/// <c>deep_flashseconds</c> (how long the local screen white flash lasts) and
/// <c>deep_blockbyragdoll</c> (when true, creatures already ragdolled are skipped by flash and, unless
/// <c>deep_ragdollseconds_ragdolled</c> is set, by stun as well).
/// All attributes live on the &lt;Explosion&gt; element inside an item's status effects,
/// so the rule is keyed by the owning ItemPrefab's UintIdentifier.
/// </summary>
internal readonly struct StunGrenadeRagdollRule
{
    internal const string RagdollSecondsAttribute = "deep_ragdollseconds";
    internal const string RagdollSecondsWhenRagdolledAttribute = "deep_ragdollseconds_ragdolled";
    internal const string FlashSecondsAttribute = "deep_flashseconds";
    internal const string BlockByRagdollAttribute = "deep_blockbyragdoll";

    internal readonly float RagdollSeconds;
    internal readonly float RagdollSecondsWhenRagdolled;
    internal readonly float FlashSeconds;
    internal readonly bool BlockByRagdoll;

    internal StunGrenadeRagdollRule(float ragdollSeconds, float ragdollSecondsWhenRagdolled, float flashSeconds, bool blockByRagdoll)
    {
        RagdollSeconds = ragdollSeconds;
        RagdollSecondsWhenRagdolled = ragdollSecondsWhenRagdolled;
        FlashSeconds = flashSeconds;
        BlockByRagdoll = blockByRagdoll;
    }

    internal static bool TryParse(ContentXElement element, out StunGrenadeRagdollRule rule)
    {
        rule = default;
        XAttribute? ragdoll = element.GetAttribute(RagdollSecondsAttribute);
        XAttribute? ragdollWhenRagdolled = element.GetAttribute(RagdollSecondsWhenRagdolledAttribute);
        XAttribute? flash = element.GetAttribute(FlashSecondsAttribute);
        if (ragdoll is null && ragdollWhenRagdolled is null && flash is null) { return false; }

        float ragdollSeconds = ParseSeconds(ragdoll, element, RagdollSecondsAttribute);
        float ragdollSecondsWhenRagdolled = ParseSeconds(ragdollWhenRagdolled, element, RagdollSecondsWhenRagdolledAttribute);
        float flashSeconds = ParseSeconds(flash, element, FlashSecondsAttribute);
        if (ragdollSeconds <= 0.0f && ragdollSecondsWhenRagdolled <= 0.0f && flashSeconds <= 0.0f) { return false; }

        bool blockByRagdoll = ParseBool(element.GetAttribute(BlockByRagdollAttribute), element, BlockByRagdollAttribute);
        rule = new StunGrenadeRagdollRule(ragdollSeconds, ragdollSecondsWhenRagdolled, flashSeconds, blockByRagdoll);
        return true;
    }

    private static bool ParseBool(XAttribute? attribute, ContentXElement element, string name)
    {
        if (attribute is null) { return false; }
        if (!bool.TryParse(attribute.Value, out bool value))
        {
            DebugConsole.ThrowError(
                $"[StunGrenadeRagdoll] invalid {name}=\"{attribute.Value}\" on an <Explosion> element in item \"{element.Name}\" (expected true or false).");
            return false;
        }
        return value;
    }

    private static float ParseSeconds(XAttribute? attribute, ContentXElement element, string name)
    {
        if (attribute is null) { return 0.0f; }
        if (!float.TryParse(attribute.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out float value) ||
            !float.IsFinite(value) || value < 0.0f)
        {
            DebugConsole.ThrowError(
                $"[StunGrenadeRagdoll] invalid {name}=\"{attribute.Value}\" on an <Explosion> element in item \"{element.Name}\" (expected a non-negative number).");
            return 0.0f;
        }
        return value;
    }
}

internal static class StunGrenadeRagdollRules
{
    private const string LogPrefix = "[StunGrenadeRagdoll] ";
    private static Dictionary<uint, StunGrenadeRagdollRule> rules = new();
    private static int lastRuleCount = -1;

    internal static bool TryGet(uint itemPrefabId, out StunGrenadeRagdollRule rule) =>
        rules.TryGetValue(itemPrefabId, out rule);

    /// <summary>Rebuilds the cache. Called after content load and at round start, never from Install.</summary>
    internal static void Warm()
    {
        var newRules = new Dictionary<uint, StunGrenadeRagdollRule>();
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab?.ConfigElement is not { } element) { continue; }
            foreach (var explosionElement in element.Descendants())
            {
                if (explosionElement.NameAsIdentifier() != "explosion") { continue; }
                if (!StunGrenadeRagdollRule.TryParse(explosionElement, out StunGrenadeRagdollRule rule)) { continue; }
                // First explosion element wins: one grenade defines one ragdoll/flash behavior.
                newRules.TryAdd(prefab.UintIdentifier, rule);
                break;
            }
        }

        rules = newRules;
        if (rules.Count != lastRuleCount)
        {
            if (rules.Count > 0)
            {
                var names = new List<string>();
                foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
                {
                    if (rules.ContainsKey(prefab.UintIdentifier)) { names.Add(prefab.Identifier.Value); }
                }
                DebugConsole.NewMessage($"{LogPrefix}{rules.Count} explosion(s) marked for ragdoll + flash: {string.Join(", ", names)}");
            }
            else
            {
                DebugConsole.NewMessage(LogPrefix + "no explosions marked with deep_ragdollseconds/deep_flashseconds.");
            }
            lastRuleCount = rules.Count;
        }
    }
}
