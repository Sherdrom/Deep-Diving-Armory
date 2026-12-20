using System.Xml.Linq;

namespace NoCollisionHoldable;

/// <summary>
/// Items whose Holdable component declares <c>deep_nocollisionholdable="true"</c>.
///
/// The attribute only matters together with <c>blocksplayers="true"</c>: that is what makes the
/// game create the pusher physics body, and the pusher body is the only thing this module changes.
/// Without it there is nothing to disable, so that pairing is reported once at load time.
///
/// Reading is done here on the cold path and cached as <see cref="ItemPrefab.UintIdentifier"/>,
/// which keeps the collision callback to a single hash-set lookup.
/// </summary>
internal static class NoCollisionHoldableRules
{
    private const string LogPrefix = "[NoCollisionHoldable] ";
    private const string Attribute = "deep_nocollisionholdable";
    private const string BlocksPlayersAttribute = "blocksplayers";

    // Swap the whole set instead of mutating it: readers always see a complete rule set.
    private static HashSet<uint> _enabled = new();
    private static int _lastCount;

    internal static bool IsEnabled(uint prefabId) => _enabled.Contains(prefabId);

    /// <summary>
    /// Rebuilds the cache. Called from Install (best effort), after content load and at every round
    /// start: OnContentLoaded fires per content package, so items from packages loaded after this one
    /// are only visible at round start.
    /// </summary>
    internal static void Warm()
    {
        var enabled = new HashSet<uint>();
        var names = new List<string>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            ContentXElement? config = prefab.ConfigElement;
            if (config is null) { continue; }

            // The flag may sit on <Holdable> or on a Holdable-derived component element
            // (<MeleeWeapon>, <Throwable>); they all pass their element to the Holdable constructor.
            foreach (ContentXElement element in config.Elements())
            {
                XAttribute? attribute = element.GetAttribute(Attribute);
                if (attribute is null) { continue; }

                if (!IsHoldableElement(element))
                {
                    DebugConsole.AddWarning(
                        $"{LogPrefix}item \"{prefab.Identifier}\" sets {Attribute} on <{element.Name}>, which is not a " +
                        "Holdable-derived component. Only <Holdable>, <MeleeWeapon> and <Throwable> are read.");
                    continue;
                }

                if (!bool.TryParse(attribute.Value.Trim(), out bool value))
                {
                    DebugConsole.AddWarning(
                        $"{LogPrefix}item \"{prefab.Identifier}\" has {Attribute}=\"{attribute.Value}\", which is not true/false. " +
                        "Ignoring it and keeping vanilla collisions.");
                    continue;
                }
                if (!value) { continue; }

                if (!element.GetAttributeBool(BlocksPlayersAttribute, false))
                {
                    DebugConsole.AddWarning(
                        $"{LogPrefix}item \"{prefab.Identifier}\" sets {Attribute} but not {BlocksPlayersAttribute}=\"true\". " +
                        "No pusher body is created for it, so the attribute has no effect.");
                }

                enabled.Add(prefab.UintIdentifier);
                names.Add(prefab.Identifier.Value);
                break;
            }
        }

        _enabled = enabled;

        // Install() runs before content is loaded and the round start rebuild repeats this, so only
        // report an actual change instead of once per call.
        if (enabled.Count != _lastCount)
        {
            DebugConsole.NewMessage($"{LogPrefix}{enabled.Count} item(s) with {Attribute}: {LogSummary.Shorten(string.Join(", ", names))}");
            _lastCount = enabled.Count;
        }
    }

    /// <summary>Holdable and the components that inherit it and pass their element to its constructor.</summary>
    private static bool IsHoldableElement(ContentXElement element)
    {
        Identifier name = element.NameAsIdentifier();
        return name == "holdable" || name == "meleeweapon" || name == "throwable";
    }
}
