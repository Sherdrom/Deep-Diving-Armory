using Barotrauma.Items.Components;

namespace WeaponModifyMod;

public sealed partial class WeaponModify
{
    internal static readonly Color PositiveColor = new(255, 215, 0);
    private static readonly Color NegativeColor = new(255, 100, 100);

    public override void AddTooltipInfo(ref LocalizedString name, ref LocalizedString description)
    {
        if (weaponModifyLevel == 0) { return; }

        bool isNegative = weaponModifyLevel < 0;
        string colorStr = XMLExtensions.ToStringHex(isNegative ? NegativeColor : PositiveColor);

        string levelKey = $"WeaponModify.level.{weaponModifyLevel}";
        LocalizedString suffixStr = TextManager.Get(levelKey).Fallback(isNegative ? "Weapon Modification" : "Weapon Modification");
        name += $" ‖color:{colorStr}‖{suffixStr.Value}‖color:end‖";

        for (int i = 0; i < statValues.Length; i++)
        {
            if (!hasStat[i] || statValues[i] == 0f) { continue; }
            int roundedValue = (int)Math.Round(statValues[i] * weaponModifyLevel * 100);
            if (roundedValue == 0) { continue; }

            string statName = ((StatType)i).ToString();
            LocalizedString statNameLocalized = TextManager.Get("WeaponModifystattypenames." + statName).Fallback(statName);
            description += $"\n  ‖color:{colorStr}‖{roundedValue.ToString("+0;-#")}%‖color:end‖ {statNameLocalized.Value}";
        }
    }
}
