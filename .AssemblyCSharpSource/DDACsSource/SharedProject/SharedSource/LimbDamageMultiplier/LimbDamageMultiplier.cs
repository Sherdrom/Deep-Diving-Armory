using Barotrauma.Items.Components;

namespace LimbDamageMultiplier;

/// <summary>
/// Empty host component. Barotrauma only asks <see cref="ItemComponent.Load"/> to read the
/// <c>LimbDamageMultiplier</c> block when some component registered for the item owns that element
/// name, and it looks the component up by class name; an unregistered element (or standalone
/// <c>&lt;LimbDamage&gt;</c> rows) would be skipped silently. The actual rules are parsed from the item
/// prefab by <see cref="LimbDamageMultiplierRules"/>; nothing is stored per item instance.
/// </summary>
public sealed class LimbDamageMultiplier : ItemComponent
{
    public LimbDamageMultiplier(Item item, ContentXElement element) : base(item, element) { }
}
