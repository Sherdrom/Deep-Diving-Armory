using Barotrauma.Items.Components;

namespace LimbDamageMultiplier;

/// <summary>
/// Empty host component. Barotrauma only asks <see cref="ItemComponent.Load"/> to read the
/// <c>DeepLimbDamageMultiplier</c> block when some component registered for the item owns that element
/// name, and it looks the component up by class name; an unregistered element (or standalone
/// <c>&lt;DeepLimbDamage&gt;</c> rows) would be skipped silently. The actual rules are parsed from the item
/// prefab by <see cref="LimbDamageMultiplierRules"/>; nothing is stored per item instance.
/// </summary>
public sealed class DeepLimbDamageMultiplier : ItemComponent
{
    public DeepLimbDamageMultiplier(Item item, ContentXElement element) : base(item, element) { }
}
