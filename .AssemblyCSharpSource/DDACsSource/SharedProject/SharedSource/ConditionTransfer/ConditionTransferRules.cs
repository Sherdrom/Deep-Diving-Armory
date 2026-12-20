using System.Globalization;
using System.Xml.Linq;

namespace ConditionTransfer;

internal sealed class TransferRecipe
{
    internal readonly int Index;
    internal readonly uint OwnerContainerUintId; // 0 = global (any enabled container)
    internal readonly float GainPerSecond;
    internal readonly float DrainRatio;
    internal readonly float FullCondition;

    internal TransferRecipe(int index, uint ownerContainerUintId, float gainPerSecond, float drainPerSecond, float fullCondition)
    {
        Index = index;
        OwnerContainerUintId = ownerContainerUintId;
        GainPerSecond = gainPerSecond;
        DrainRatio = drainPerSecond / gainPerSecond;
        FullCondition = fullCondition;
    }
}

internal readonly struct ItemTransferRoles
{
    internal readonly TransferRecipe[] Targets;
    internal readonly TransferRecipe[] Sources;

    internal ItemTransferRoles(TransferRecipe[] targets, TransferRecipe[] sources)
    {
        Targets = targets;
        Sources = sources;
    }

    internal bool IsEmpty => Targets.Length == 0 && Sources.Length == 0;
}

/// <summary>
/// Parses <c>deep_conditiontransfer="true"</c> container attributes and <c>&lt;DeepConditionTransfer&gt;</c>
/// / <c>&lt;DeepTransfer&gt;</c> recipe elements from item XML definitions, precompiling every target
/// and source reference (by identifier or tag) into O(1) <see cref="ItemPrefab.UintIdentifier"/>
/// lookups. Replaces Lua/Scripts/PeachTechnology/ContainerConditionTransfer.lua.
/// </summary>
internal static class ConditionTransferRules
{
    private const string LogPrefix = "[ConditionTransfer] ";
    private const float DefaultCheckInterval = 0.25f;
    private const float DefaultFullCondition = 100f;

    private static HashSet<uint> _containers = new();
    private static Dictionary<uint, ItemTransferRoles> _rolesByItem = new();
    private static int _recipeCount;
    private static float _checkInterval = DefaultCheckInterval;
    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static bool HasAny => _containers.Count > 0 && _recipeCount > 0;
    internal static int RecipeCount => _recipeCount;
    internal static float CheckInterval => _checkInterval;

    internal static bool IsEnabledContainer(uint prefabUintId) => _containers.Contains(prefabUintId);

    internal static bool TryGetRoles(uint prefabUintId, out ItemTransferRoles roles) =>
        _rolesByItem.TryGetValue(prefabUintId, out roles);

    internal static void Warm()
    {
        var containers = new HashSet<uint>();
        var rawRecipes = new List<(TransferRecipe Recipe, Identifier TargetRef, Identifier SourceRef)>();
        var containerSummary = new List<string>();
        var errors = new List<string>();
        float minInterval = float.PositiveInfinity;

        // Pass 1: discover enabled containers and parse every <DeepConditionTransfer>/<DeepTransfer>.
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            XElement? element = prefab.ConfigElement?.Element;
            if (element is null) { continue; }

            string? enabledRaw = GetAttribute(element, "deep_conditiontransfer");
            if (enabledRaw is not null)
            {
                if (TryParseBool(enabledRaw, out bool enabled))
                {
                    if (enabled)
                    {
                        containers.Add(prefab.UintIdentifier);
                        containerSummary.Add(prefab.Identifier.Value);
                    }
                }
                else
                {
                    errors.Add($"item \"{prefab.Identifier}\" has invalid deep_conditiontransfer \"{enabledRaw}\" (expected true/false); ignored.");
                }
            }

            string? intervalRaw = GetAttribute(element, "deep_conditiontransferinterval");
            if (intervalRaw is not null)
            {
                if (float.TryParse(intervalRaw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsedInterval) &&
                    float.IsFinite(parsedInterval) && parsedInterval > 0f)
                {
                    if (parsedInterval < minInterval) { minInterval = parsedInterval; }
                }
                else
                {
                    errors.Add($"item \"{prefab.Identifier}\" has invalid deep_conditiontransferinterval \"{intervalRaw}\" (expected positive number); ignored.");
                }
            }

            foreach (XElement block in element.Elements())
            {
                if (!string.Equals(block.Name.LocalName, "DeepConditionTransfer", StringComparison.OrdinalIgnoreCase)) { continue; }

                string? blockIntervalRaw = GetAttribute(block, "deep_interval");
                if (blockIntervalRaw is not null)
                {
                    if (float.TryParse(blockIntervalRaw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float bi) &&
                        float.IsFinite(bi) && bi > 0f)
                    {
                        if (bi < minInterval) { minInterval = bi; }
                    }
                    else
                    {
                        errors.Add($"item \"{prefab.Identifier}\" <DeepConditionTransfer> has invalid deep_interval \"{blockIntervalRaw}\"; ignored.");
                    }
                }

                bool blockContainerOnly = false;
                string? containerOnlyRaw = GetAttribute(block, "deep_containeronly");
                if (containerOnlyRaw is not null)
                {
                    if (!TryParseBool(containerOnlyRaw, out blockContainerOnly))
                    {
                        errors.Add($"item \"{prefab.Identifier}\" <DeepConditionTransfer> has invalid deep_containeronly \"{containerOnlyRaw}\"; ignored.");
                        continue;
                    }
                    if (blockContainerOnly)
                    {
                        if (containers.Add(prefab.UintIdentifier))
                        {
                            containerSummary.Add(prefab.Identifier.Value);
                        }
                    }
                }

                foreach (XElement child in block.Elements())
                {
                    if (!string.Equals(child.Name.LocalName, "DeepTransfer", StringComparison.OrdinalIgnoreCase))
                    {
                        errors.Add($"item \"{prefab.Identifier}\" <DeepConditionTransfer> has unknown child <{child.Name.LocalName}>; ignored.");
                        continue;
                    }

                    string? targetRaw = GetAttribute(child, "deep_target")?.Trim();
                    if (string.IsNullOrEmpty(targetRaw))
                    {
                        errors.Add($"item \"{prefab.Identifier}\" <DeepTransfer> is missing required deep_target attribute; ignored.");
                        continue;
                    }

                    // If source is omitted, the declaring item itself is the source (ideal for repair kits).
                    string? sourceRaw = GetAttribute(child, "deep_source")?.Trim();
                    Identifier sourceRef = string.IsNullOrEmpty(sourceRaw) ? prefab.Identifier : new Identifier(sourceRaw);
                    Identifier targetRef = new(targetRaw);

                    if (!TryParseRequiredPositiveFloat(child, "deep_gain", prefab.Identifier, errors, out float gain) ||
                        !TryParseNonNegativeFloat(child, "deep_drain", 0f, prefab.Identifier, errors, out float drain) ||
                        !TryParsePositiveFloat(child, "deep_full", DefaultFullCondition, prefab.Identifier, errors, out float full))
                    {
                        continue;
                    }

                    uint ownerContainer = blockContainerOnly ? prefab.UintIdentifier : 0u;
                    var recipe = new TransferRecipe(rawRecipes.Count, ownerContainer, gain, drain, full);
                    rawRecipes.Add((recipe, targetRef, sourceRef));
                }
            }
        }

        // Pass 2: precompile every ItemPrefab's matching target/source recipes by UintIdentifier.
        var rolesByItem = new Dictionary<uint, ItemTransferRoles>();
        if (rawRecipes.Count > 0)
        {
            var matchedTargets = new List<TransferRecipe>();
            var matchedSources = new List<TransferRecipe>();

            foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
            {
                matchedTargets.Clear();
                matchedSources.Clear();

                for (int i = 0; i < rawRecipes.Count; i++)
                {
                    (TransferRecipe recipe, Identifier targetRef, Identifier sourceRef) = rawRecipes[i];
                    if (MatchesPrefab(prefab, targetRef))
                    {
                        matchedTargets.Add(recipe);
                    }
                    if (MatchesPrefab(prefab, sourceRef))
                    {
                        matchedSources.Add(recipe);
                    }
                }

                if (matchedTargets.Count > 0 || matchedSources.Count > 0)
                {
                    rolesByItem[prefab.UintIdentifier] = new ItemTransferRoles(
                        matchedTargets.Count > 0 ? matchedTargets.ToArray() : Array.Empty<TransferRecipe>(),
                        matchedSources.Count > 0 ? matchedSources.ToArray() : Array.Empty<TransferRecipe>());
                }
            }
        }

        _containers = containers;
        _rolesByItem = rolesByItem;
        _recipeCount = rawRecipes.Count;
        _checkInterval = float.IsFinite(minInterval) ? MathF.Max(0.05f, minInterval) : DefaultCheckInterval;

        if (errors.Count > 0)
        {
            errors.Sort(StringComparer.Ordinal);
            string errSig = string.Join("\n", errors);
            if (errSig != _lastErrorSignature)
            {
                _lastErrorSignature = errSig;
                for (int i = 0; i < errors.Count; i++)
                {
                    DebugConsole.ThrowError(LogPrefix + errors[i]);
                }
            }
        }
        else
        {
            _lastErrorSignature = string.Empty;
        }

        containerSummary.Sort(StringComparer.Ordinal);
        string sig = $"{string.Join(",", containerSummary)}|{rawRecipes.Count}|{rolesByItem.Count}|{_checkInterval:R}";
        if (sig != _lastSignature)
        {
            _lastSignature = sig;
            if (HasAny)
            {
                DebugConsole.NewMessage(
                    $"{LogPrefix}{containers.Count} container(s), {rawRecipes.Count} recipe(s), {rolesByItem.Count} participating item prefab(s) (interval {_checkInterval:0.##}s).");
            }
            else
            {
                DebugConsole.NewMessage(LogPrefix + "no active condition transfer containers or recipes found.");
            }
        }
    }

    internal static void Clear()
    {
        _containers = new HashSet<uint>();
        _rolesByItem = new Dictionary<uint, ItemTransferRoles>();
        _recipeCount = 0;
        _checkInterval = DefaultCheckInterval;
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static bool MatchesPrefab(ItemPrefab prefab, Identifier idOrTag) =>
        prefab.Identifier == idOrTag || prefab.Tags.Contains(idOrTag);

    private static bool TryParseBool(string raw, out bool value)
    {
        string trimmed = raw.Trim();
        if (string.Equals(trimmed, "true", StringComparison.OrdinalIgnoreCase))
        {
            value = true;
            return true;
        }
        if (string.Equals(trimmed, "false", StringComparison.OrdinalIgnoreCase))
        {
            value = false;
            return true;
        }
        value = false;
        return false;
    }

    private static bool TryParseRequiredPositiveFloat(
        XElement element, string attrName, Identifier prefabId, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is not null &&
            float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed > 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add($"item \"{prefabId}\" <DeepTransfer> has invalid or missing {attrName} \"{raw ?? ""}\" (expected positive number); ignored.");
        value = 0f;
        return false;
    }

    private static bool TryParsePositiveFloat(
        XElement element, string attrName, float defaultValue, Identifier prefabId, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed > 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add($"item \"{prefabId}\" <DeepTransfer> has invalid {attrName} \"{raw}\" (expected positive number); ignored.");
        value = defaultValue;
        return false;
    }

    private static bool TryParseNonNegativeFloat(
        XElement element, string attrName, float defaultValue, Identifier prefabId, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed >= 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add($"item \"{prefabId}\" <DeepTransfer> has invalid {attrName} \"{raw}\" (expected non-negative number); ignored.");
        value = defaultValue;
        return false;
    }

    private static string? GetAttribute(XElement element, string name)
    {
        foreach (XAttribute attr in element.Attributes())
        {
            if (string.Equals(attr.Name.LocalName, name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }
}
