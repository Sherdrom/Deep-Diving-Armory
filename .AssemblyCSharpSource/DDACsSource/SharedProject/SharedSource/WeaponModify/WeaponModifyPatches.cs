using Barotrauma.Items.Components;

namespace WeaponModifyMod;

internal static class WeaponModifyPatches
{
    private const string LogPrefix = "[WeaponModify] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? getQualityModifier = AccessTools.DeclaredMethod(
            typeof(Item), nameof(Item.GetQualityModifier), [typeof(Quality.StatType)]);
        if (getQualityModifier is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Item.GetQualityModifier not found; WeaponModify is disabled.");
            return;
        }
        harmony.Patch(getQualityModifier,
            postfix: new HarmonyMethod(typeof(WeaponModifyPatches), nameof(GetQualityModifierPostfix)));

        MethodInfo? getSpread = AccessTools.DeclaredMethod(
            typeof(RangedWeapon), "GetSpread", [typeof(Character)]);
        if (getSpread is null)
        {
            DebugConsole.ThrowError(LogPrefix + "RangedWeapon.GetSpread not found; RangedSpreadReduction will not apply.");
        }
        else
        {
            harmony.Patch(getSpread,
                postfix: new HarmonyMethod(typeof(WeaponModifyPatches), nameof(GetSpreadPostfix)));
        }

#if CLIENT
        WeaponModifyBorderPatch.Install(harmony);
#endif
        DebugConsole.NewMessage(LogPrefix + "weapon modify patches installed.");
    }

    /// <summary>
    /// 把 WeaponModify 的加成按 Quality.StatType 枚举索引叠加进 GetQualityModifier：
    /// RangedWeapon / SwitchableRangedWeapon 的火力与射速、Explosion 的伤害/范围、
    /// MeleeWeapon 的攻强/攻速、RepairTool/Repairable 的修理属性以及 Item 的耐久上限自动生效。
    /// </summary>
    private static void GetQualityModifierPostfix(Item __instance, Quality.StatType statType, ref float __result)
    {
        WeaponModify? modify = __instance.GetComponent<WeaponModify>();
        if (modify is null || modify.WeaponModifyLevel == 0) { return; }

        int index = (int)statType;
        if ((uint)index >= 11) { return; }
        __result += modify.GetValue((WeaponModify.StatType)index);
    }

    /// <summary>RangedSpreadReduction 不在原版 Quality.StatType 中，单独作用于武器散布。</summary>
    private static void GetSpreadPostfix(RangedWeapon __instance, ref float __result)
    {
        Item? item = __instance.Item;
        if (item is null) { return; }

        WeaponModify? modify = item.GetComponent<WeaponModify>();
        if (modify is null || modify.WeaponModifyLevel == 0) { return; }

        float reduction = modify.GetValue(WeaponModify.StatType.RangedSpreadReduction);
        if (reduction == 0f) { return; }

        float divisor = 1f + reduction;
        if (divisor <= 0.01f) { divisor = 0.01f; }
        __result /= divisor;
    }
}
