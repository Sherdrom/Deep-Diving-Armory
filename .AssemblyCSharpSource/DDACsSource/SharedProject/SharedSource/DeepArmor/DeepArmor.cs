using Barotrauma.Items.Components;

namespace DeepArmor;

/// <summary>
/// Empty host ItemComponent for &lt;DeepArmor ... /&gt; child elements inside &lt;Item&gt;.
/// Prevents vanilla Item.cs from logging 'Could not find the component "DeepArmor"' on spawn,
/// while avoiding any name collision with VCE's VCE_ArmorSystem / ArmorPrefab.
/// </summary>
internal sealed class DeepArmor : ItemComponent
{
    public DeepArmor(Item item, ContentXElement element) : base(item, element)
    {
        IsActive = false;
    }
}
