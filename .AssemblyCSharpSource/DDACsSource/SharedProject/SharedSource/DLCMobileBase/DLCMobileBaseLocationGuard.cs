using MobileBase = global::DLCMobileBase.DLCMobileBase;

namespace DLCMobileBase;

/// <summary>
/// 阻止其他系统把移动基地改成其他地点类型。
/// 本插件的移动/归属切换会通过 TypeChangeBypass 放行。
/// 多人客户端信任服务端同步，不做拦截。
/// </summary>
[HarmonyPatch(typeof(Location), nameof(Location.ChangeType), new Type[] { typeof(CampaignMode), typeof(LocationType), typeof(bool), typeof(bool), typeof(bool) })]
internal static class DLCMobileBaseLocationGuard
{
    private static bool Prefix(Location __instance, LocationType newType)
    {
        if (MobileBase.TypeChangeBypass || newType is null) { return true; }
        if (__instance.Type is null) { return true; }
        bool isMobileBase = __instance.Type.Identifier == MobileBase.TargetTypeId ||
                            (__instance.Type.Identifier == "None".ToIdentifier() &&
                             __instance.OriginalType?.Identifier == MobileBase.TargetTypeId);
        if (!isMobileBase) { return true; }
        if (newType.Identifier == MobileBase.TargetTypeId) { return true; }

        // 多人客户端以服务端地图状态为准，允许网络同步覆盖本地类型。
        // 但 DLC 的 ownership 网络同步会把基地临时切到 PlayerOutpost，
        // 那会与服务端保持的 DLCMobileBase 类型不一致，因此单独拦截。
        // 服务端是权威端，继续拦截；单机客户端也继续拦截。
#if !SERVER
        if (!GameMain.IsSingleplayer)
        {
            if (newType.Identifier == "PlayerOutpost".ToIdentifier()) { return false; }
            return true;
        }
#endif

        DebugConsole.NewMessage(
            $"[DLCMobileBase] Blocked type change for {__instance.DisplayName.Value}: " +
            $"{__instance.Type.Identifier.Value} -> {newType.Identifier.Value}");
        return false;
    }
}
