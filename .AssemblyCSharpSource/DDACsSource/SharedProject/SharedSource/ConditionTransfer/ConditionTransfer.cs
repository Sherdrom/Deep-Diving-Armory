using Barotrauma.Items.Components;

namespace ConditionTransfer;

/// <summary>
/// Empty host <see cref="ItemComponent"/> for the custom <c>&lt;DeepConditionTransfer&gt;</c> XML
/// element so vanilla <see cref="Item"/> construction recognizes the element without logging
/// "Could not find the component DeepConditionTransfer".
/// </summary>
internal sealed class DeepConditionTransfer : ItemComponent
{
    public DeepConditionTransfer(Item item, ContentXElement element) : base(item, element)
    {
        IsActive = false;
    }
}
