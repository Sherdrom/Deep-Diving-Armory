using Barotrauma.Items.Components;

namespace AdjustEquipmentStat;

/// <summary>
/// Empty host component for the item <c>&lt;DeepEquipEffects&gt;</c> element:
/// <code>
/// &lt;Item identifier="chip_rapid_receiver" ...&gt;
///   &lt;DeepEquipEffects&gt;
///     &lt;DeepEffect deep_source="weapon" ...&gt;...&lt;/DeepEffect&gt;
///   &lt;/DeepEquipEffects&gt;
/// &lt;/Item&gt;
/// </code>
/// <see cref="ItemComponent.Load"/> resolves every unknown child element of an item to a component by
/// class name, so without a host each item instance declaring <c>&lt;DeepEquipEffects&gt;</c> logs
/// "Could not find the component DeepEquipEffects" on spawn. The host stores no per-item state; rules are
/// pre-parsed from prefabs by <see cref="AdjustEquipmentStatRules"/>.
/// </summary>
public sealed class DeepEquipEffects : ItemComponent
{
    public DeepEquipEffects(Item item, ContentXElement element) : base(item, element) { }
}
