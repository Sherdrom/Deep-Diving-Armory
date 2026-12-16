using Barotrauma.Items.Components;

namespace DamageFallOff;

/// <summary>
/// Empty host component for the ammo element:
/// <code>
/// &lt;Item identifier="deep_12shell_lead" ...&gt;
///   &lt;DeepDamageFallOffAll deep_falloffstartdistance="600" deep_falloffenddistance="1200" deep_inwatermultiplier="0.5" /&gt;
/// &lt;/Item&gt;
/// </code>
/// <see cref="ItemComponent.Load"/> resolves every child element of an item to a component by class
/// name, so without a host each ammo item instance logged
/// "Could not find the component DeepDamageFallOffAll" when it was created. The host owns nothing: the
/// rule is parsed from the item prefab by <see cref="DamageFallOffRules"/> and no per-item state is
/// stored, so this class only costs the element lookup.
/// </summary>
public sealed class DeepDamageFallOffAll : ItemComponent
{
    public DeepDamageFallOffAll(Item item, ContentXElement element) : base(item, element) { }
}
