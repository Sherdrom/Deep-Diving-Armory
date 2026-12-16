using Barotrauma.Items.Components;
using VCE_SRW;

namespace ShotgunReload;

/// <summary>
/// 零反射、零热路径分配的 Harmony 钩子：
///   1. <see cref="ItemContainer.OnItemContained"/> / <see cref="ItemContainer.OnItemRemoved"/>：
///      直接驱动 <see cref="DeepShotgunReload"/> 装填状态机（跳过地图加载与已触发过的物品）；
///   2. <see cref="RangedWeapon.Use"/> / <see cref="SwitchableRangedWeapon.Use"/>：
///      装填期拦截开火（替代 <c>Condition=0</c> 与 <c>ServerSync.lua</c>）并在塞弹期支持左键战术打断；
///      击发成功时自动驱动射后抽拉/拨杆/枪机循环；
///   3. （仅客户端）<see cref="Item.SetActiveSprite"/>：开膛/拉栓期间保护 <c>activeSprite</c> 不被覆盖。
/// </summary>
internal static class ShotgunReloadPatch
{
    private const string LogPrefix = "[ShotgunReload] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? contained = AccessTools.DeclaredMethod(
            typeof(ItemContainer), nameof(ItemContainer.OnItemContained),
            [typeof(Item), typeof(bool)]);
        MethodInfo? removed = AccessTools.DeclaredMethod(
            typeof(ItemContainer), nameof(ItemContainer.OnItemRemoved),
            [typeof(Item)]);

        if (contained is null || removed is null)
        {
            DebugConsole.ThrowError(
                LogPrefix + "ItemContainer.OnItemContained/OnItemRemoved not found; shotgun reload is disabled.");
            return;
        }

        harmony.Patch(contained,
            prefix: new HarmonyMethod(typeof(ShotgunReloadPatch), nameof(OnItemContainedPrefix)),
            postfix: new HarmonyMethod(typeof(ShotgunReloadPatch), nameof(OnItemContainedPostfix)));
        harmony.Patch(removed,
            postfix: new HarmonyMethod(typeof(ShotgunReloadPatch), nameof(OnItemRemovedPostfix)));

        var usePrefix = new HarmonyMethod(typeof(ShotgunReloadPatch), nameof(OnRangedWeaponUsePrefix));
        var usePostfix = new HarmonyMethod(typeof(ShotgunReloadPatch), nameof(OnRangedWeaponUsePostfix));

        int patchedWeapons = 0;
        foreach (Type weaponType in new[] { typeof(RangedWeapon), typeof(SwitchableRangedWeapon) })
        {
            MethodInfo? useMethod = AccessTools.DeclaredMethod(
                weaponType, nameof(RangedWeapon.Use), [typeof(float), typeof(Character)]);
            if (useMethod is null) { continue; }
            harmony.Patch(useMethod, prefix: usePrefix, postfix: usePostfix);
            patchedWeapons++;
        }

#if CLIENT
        MethodInfo? setActiveSprite = AccessTools.DeclaredMethod(typeof(Item), nameof(Item.SetActiveSprite), Type.EmptyTypes);
        if (setActiveSprite is not null)
        {
            var spritePostfix = new HarmonyMethod(typeof(ShotgunReloadPatch), nameof(OnSetActiveSpritePostfix))
            {
                priority = Priority.Last,
            };
            harmony.Patch(setActiveSprite, postfix: spritePostfix);
        }
#endif

        DebugConsole.NewMessage(
            $"{LogPrefix}native state-machine reload active ({patchedWeapons} weapon Use hook(s), driven by <DeepShotgunReload>).");
    }

    private static void OnItemContainedPrefix(
        ItemContainer __instance, Item? containedItem, bool triggerOnInsertedEffects, out bool __state)
    {
        __state = false;
        if (!triggerOnInsertedEffects || containedItem is null || !ShotgunReloadRules.HasRules) { return; }
        Item? owner = __instance?.item;
        if (owner is null || owner.Removed || !ShotgunReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return; }
        if (owner.Submarine is { Loading: true } || __instance!.initializingLoadedItems) { return; }
        if (containedItem.OnInsertedEffectsApplied) { return; }
        __state = true;
    }

    private static void OnItemContainedPostfix(ItemContainer __instance, Item? containedItem, bool __state)
    {
        if (!__state) { return; }
        if (__instance?.item?.GetComponent<DeepShotgunReload>() is { } comp)
        {
            comp.HandleItemInserted(containedItem);
        }
    }

    private static void OnItemRemovedPostfix(ItemContainer __instance, Item? containedItem)
    {
        if (containedItem is null || !ShotgunReloadRules.HasRules) { return; }
        Item? owner = __instance?.item;
        if (owner is null || !ShotgunReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return; }
        if (owner.GetComponent<DeepShotgunReload>() is { } comp)
        {
            comp.HandleItemRemoved(containedItem);
        }
    }

    private static bool OnRangedWeaponUsePrefix(RangedWeapon __instance, ref bool __result)
    {
        if (!ShotgunReloadRules.HasRules) { return true; }
        Item? owner = __instance?.Item;
        if (owner is null || !ShotgunReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return true; }
        if (owner.GetComponent<DeepShotgunReload>() is { IsReloading: true } comp && comp.TryBlockOrInterruptFire())
        {
            __result = false;
            return false;
        }
        return true;
    }

    private static void OnRangedWeaponUsePostfix(RangedWeapon __instance, bool __result)
    {
        if (!__result || !ShotgunReloadRules.HasRules) { return; }
        Item? owner = __instance?.Item;
        if (owner is null || !ShotgunReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return; }
        if (owner.GetComponent<DeepShotgunReload>() is { } comp)
        {
            comp.NotifyWeaponFired();
        }
    }

#if CLIENT
    private static void OnSetActiveSpritePostfix(Item __instance)
    {
        if (!ShotgunReloadRules.HasRules || __instance is null || __instance.Container is not null) { return; }
        if (!ShotgunReloadRules.HasRule(__instance.Prefab.UintIdentifier)) { return; }
        if (__instance.GetComponent<DeepShotgunReload>() is { } comp)
        {
            comp.EnsureOpenSpriteActive();
        }
    }
#endif

    internal static void ClearRound() => DeepShotgunReload.ClearRound();
}
