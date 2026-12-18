using System.Xml.Linq;
using Barotrauma.Items.Components;

namespace WeaponModifyMod;

/// <summary>
/// 武器改装等级组件：类似原版 <see cref="Quality"/>，但等级只能由 StatusEffect 等外部途径修改，
/// 不受制造技能 / 世界生成品质影响。XML 用法：
/// <code>
/// &lt;WeaponModify&gt;
///   &lt;WeaponModifyStat stattype="FirepowerMultiplier" value="0.05" /&gt;
/// &lt;/WeaponModify&gt;
/// </code>
/// 等级范围 -5..5；升级套件通过 StatusEffect 属性 <c>WeaponModifylevel="1"</c> 触发极限改装。
/// </summary>
public sealed partial class WeaponModify : ItemComponent
{
    public const int MinWeaponModify = -5;
    public const int MaxWeaponModify = 5;

    /// <summary>前 11 项顺序与 <see cref="Quality.StatType"/> 完全一致，便于在 GetQualityModifier 中按索引直通。</summary>
    public enum StatType
    {
        Condition = 0,
        ExplosionRadius = 1,
        ExplosionDamage = 2,
        RepairSpeed = 3,
        RepairToolStructureRepairMultiplier = 4,
        RepairToolStructureDamageMultiplier = 5,
        RepairToolDeattachTimeMultiplier = 6,
        FirepowerMultiplier = 7,
        StrikingPowerMultiplier = 8,
        StrikingSpeedMultiplier = 9,
        FiringRateMultiplier = 10,
        RangedSpreadReduction = 11
    }

    private const int StatTypeCount = 12;

    private readonly float[] statValues = new float[StatTypeCount];
    private readonly bool[] hasStat = new bool[StatTypeCount];

    private int weaponModifyLevel;

    // InGameEditable lets native ChangeProperty events sync the level to clients after spawn.
    [InGameEditable(MinValueInt = MinWeaponModify, MaxValueInt = MaxWeaponModify), Serialize(0, IsPropertySaveable.Yes, alwaysUseInstanceValues: true)]
    public int WeaponModifyLevel
    {
        get { return weaponModifyLevel; }
        set
        {
            if (value == weaponModifyLevel) { return; }

            bool wasInFullCondition = item.IsFullCondition;
            weaponModifyLevel = MathHelper.Clamp(value, MinWeaponModify, MaxWeaponModify);
            item.RecalculateConditionValues();
            if (wasInFullCondition && hasStat[(int)StatType.Condition])
            {
                item.Condition = item.MaxCondition;
            }
        }
    }

    public WeaponModify(Item item, ContentXElement element) : base(item, element)
    {
        foreach (XElement subElement in element.Elements())
        {
            string elementName = subElement.Name.ToString().ToLowerInvariant();
            if (elementName != "weaponmodifystat" && elementName != "stattype" && elementName != "statvalue")
            {
                continue;
            }

            string statTypeString = subElement.GetAttributeString("stattype", "");
            if (!Enum.TryParse(statTypeString, true, out StatType statType))
            {
                DebugConsole.ThrowError(
                    "Invalid weapon modify stat type \"" + statTypeString + "\" in item (" + item.Prefab.Identifier + ")",
                    contentPackage: element.ContentPackage);
                continue;
            }

            int index = (int)statType;
            if ((uint)index >= StatTypeCount || hasStat[index]) { continue; }

            float statValue = subElement.GetAttributeFloat("value", 0f);
            if (!float.IsFinite(statValue)) { statValue = 0f; }
            statValues[index] = statValue;
            hasStat[index] = true;
        }
    }

    public float GetValue(StatType statType)
    {
        if (weaponModifyLevel == 0) { return 0.0f; }
        int index = (int)statType;
        if ((uint)index >= StatTypeCount || !hasStat[index]) { return 0.0f; }
        return statValues[index] * weaponModifyLevel;
    }
}
