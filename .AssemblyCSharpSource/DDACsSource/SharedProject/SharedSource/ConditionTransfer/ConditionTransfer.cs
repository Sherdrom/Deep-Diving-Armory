using Barotrauma.Items.Components;

namespace ConditionTransfer;

/// <summary>
/// Empty host <see cref="ItemComponent"/> for the custom <c>&lt;ConditionTransfer&gt;</c> XML
/// element so vanilla <see cref="Item"/> construction recognizes the element without logging
/// "Could not find the component ConditionTransfer".
/// </summary>
internal sealed class ConditionTransfer : ItemComponent
{
    public ConditionTransfer(Item item, ContentXElement element) : base(item, element)
    {
        IsActive = false;
    }
}
