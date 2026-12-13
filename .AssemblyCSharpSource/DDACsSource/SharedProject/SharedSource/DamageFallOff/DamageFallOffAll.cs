using Barotrauma.Items.Components;

namespace DamageFallOff;

/// <summary>
/// Empty host component for the ammo element:
/// <code>
/// &lt;Item identifier="deep_12shell_lead" ...&gt;
///   &lt;DamageFallOffAll falloffStartDistance="600" falloffEndDistance="1200" inwatermultiplier="0.5" /&gt;
/// &lt;/Item&gt;
/// </code>
/// <see cref="ItemComponent.Load"/> resolves every child element of an item to a component by class
/// name, so without a host each ammo item instance logged
/// "Could not find the component DamageFallOffAll" when it was created. The host owns nothing: the
/// rule is parsed from the item prefab by <see cref="DamageFallOffRules"/> and no per-item state is
/// stored, so this class only costs the element lookup.
/// </summary>
public sealed class DamageFallOffAll : ItemComponent
{
    public DamageFallOffAll(Item item, ContentXElement element) : base(item, element) { }
}
