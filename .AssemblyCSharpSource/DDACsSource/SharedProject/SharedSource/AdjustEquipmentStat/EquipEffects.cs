using Barotrauma.Items.Components;

namespace AdjustEquipmentStat;

/// <summary>
/// Empty host component for the item <c>&lt;EquipEffects&gt;</c> element:
/// <code>
/// &lt;Item identifier="chip_rapid_receiver" ...&gt;
///   &lt;EquipEffects&gt;
///     &lt;Effect source="weapon" ...&gt;...&lt;/Effect&gt;
///   &lt;/EquipEffects&gt;
/// &lt;/Item&gt;
/// </code>
/// <see cref="ItemComponent.Load"/> resolves every unknown child element of an item to a component by
/// class name, so without a host each item instance declaring <c>&lt;EquipEffects&gt;</c> logs
/// "Could not find the component EquipEffects" on spawn. The host stores no per-item state; rules are
/// pre-parsed from prefabs by <see cref="AdjustEquipmentStatRules"/>.
/// </summary>
public sealed class EquipEffects : ItemComponent
{
    public EquipEffects(Item item, ContentXElement element) : base(item, element) { }
}
