using Barotrauma.Items.Components;
using VCE_SRW;

namespace GrenadeReload;

/// <summary>
/// 零反射、零热路径分配的 Harmony 钩子：
///   1. <see cref="ItemContainer.OnItemContained"/> / <see cref="ItemContainer.OnItemRemoved"/>：
///      直接驱动 <see cref="DeepGrenadeReload"/> 装填状态机（直接读取 publicized <c>initializingLoadedItems</c>，零反射）；
///   2. <see cref="RangedWeapon.Use"/> / <see cref="SwitchableRangedWeapon.Use"/>：
///      装填期拦截开火（替代 <c>Condition=0</c> Hack）并在支持打断时触发提前关仓；击发成功时累计真实空壳数；
///   3. （仅客户端）<see cref="Item.SetActiveSprite"/>：开仓期间保护 <c>activeSprite</c> 不被原版或贴图补丁覆盖回合仓。
/// </summary>
internal static class GrenadeReloadPatch
{
    private const string LogPrefix = "[GrenadeReload] ";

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
                LogPrefix + "ItemContainer.OnItemContained/OnItemRemoved not found; grenade reload is disabled.");
            return;
        }

        harmony.Patch(contained,
            prefix: new HarmonyMethod(typeof(GrenadeReloadPatch), nameof(OnItemContainedPrefix)),
            postfix: new HarmonyMethod(typeof(GrenadeReloadPatch), nameof(OnItemContainedPostfix)));
        harmony.Patch(removed,
            postfix: new HarmonyMethod(typeof(GrenadeReloadPatch), nameof(OnItemRemovedPostfix)));

        var usePrefix = new HarmonyMethod(typeof(GrenadeReloadPatch), nameof(OnRangedWeaponUsePrefix));
        var usePostfix = new HarmonyMethod(typeof(GrenadeReloadPatch), nameof(OnRangedWeaponUsePostfix));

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
            var spritePostfix = new HarmonyMethod(typeof(GrenadeReloadPatch), nameof(OnSetActiveSpritePostfix))
            {
                priority = Priority.Last,
            };
            harmony.Patch(setActiveSprite, postfix: spritePostfix);
        }
#endif

        DebugConsole.NewMessage(
            $"{LogPrefix}native state-machine reload active ({patchedWeapons} weapon Use hook(s), driven by <DeepGrenadeReload>).");
    }

    private static void OnItemContainedPrefix(
        ItemContainer __instance, Item? containedItem, bool triggerOnInsertedEffects, out bool __state)
    {
        __state = false;
        if (!triggerOnInsertedEffects || containedItem is null || !GrenadeReloadRules.HasRules) { return; }
        Item? owner = __instance?.item;
        if (owner is null || owner.Removed || !GrenadeReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return; }
        if (owner.Submarine is { Loading: true } || __instance!.initializingLoadedItems) { return; }
        if (containedItem.OnInsertedEffectsApplied) { return; }
        __state = true;
    }

    private static void OnItemContainedPostfix(ItemContainer __instance, Item? containedItem, bool __state)
    {
        if (!__state) { return; }
        if (__instance?.item?.GetComponent<DeepGrenadeReload>() is { } comp)
        {
            comp.HandleItemInserted(containedItem);
        }
    }

    private static void OnItemRemovedPostfix(ItemContainer __instance, Item? containedItem)
    {
        if (containedItem is null || !GrenadeReloadRules.HasRules) { return; }
        Item? owner = __instance?.item;
        if (owner is null || !GrenadeReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return; }
        if (owner.GetComponent<DeepGrenadeReload>() is { } comp)
        {
            comp.HandleItemRemoved(containedItem);
        }
    }

    private static bool OnRangedWeaponUsePrefix(RangedWeapon __instance, ref bool __result)
    {
        if (!GrenadeReloadRules.HasRules) { return true; }
        Item? owner = __instance?.Item;
        if (owner is null || !GrenadeReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return true; }
        if (owner.GetComponent<DeepGrenadeReload>() is { IsReloading: true } comp && comp.TryBlockOrInterruptFire())
        {
            __result = false;
            return false;
        }
        return true;
    }

    private static void OnRangedWeaponUsePostfix(RangedWeapon __instance, bool __result)
    {
        if (!__result || !GrenadeReloadRules.HasRules) { return; }
        Item? owner = __instance?.Item;
        if (owner is null || !GrenadeReloadRules.HasRule(owner.Prefab.UintIdentifier)) { return; }
        if (owner.GetComponent<DeepGrenadeReload>() is { } comp)
        {
            comp.NotifyWeaponFired();
        }
    }

#if CLIENT
    private static void OnSetActiveSpritePostfix(Item __instance)
    {
        if (!GrenadeReloadRules.HasRules || __instance is null || __instance.Container is not null) { return; }
        if (!GrenadeReloadRules.HasRule(__instance.Prefab.UintIdentifier)) { return; }
        if (__instance.GetComponent<DeepGrenadeReload>() is { } comp)
        {
            comp.EnsureOpenSpriteActive();
        }
    }
#endif

    internal static void ClearRound() => DeepGrenadeReload.ClearRound();
}
