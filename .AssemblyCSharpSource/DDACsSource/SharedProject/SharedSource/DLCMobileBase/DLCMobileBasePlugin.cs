using MobileBase = global::DLCMobileBase.DLCMobileBase;

namespace DLCMobileBase;

internal static class DLCMobileBasePlugin
{
    private static bool initialized;
    private static bool dlcUnavailable;
    private static bool dlcUnavailableLogged;

    internal static void Init(ISimpleHookService hooks)
    {
        if (initialized) { return; }
        initialized = true;

        // 紧急更新：不再注册 DDA_DLCMobileBase 动作工厂，
        // 使内容 XML 中的 <DDA_DLCMobileBase /> 被 StatusEffect 解析时直接忽略，不触发呼叫。
        hooks.RegisterHook<PluginCampaignMapGenerationFinishedDelegate>(MobileBase.OnMapGenerationFinished);
        hooks.RegisterHook<PluginRoundStartedDelegate>(_ => EnsureDlcAvailable());

#if CLIENT
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(DLCMobileBaseClient.Update);
        DeepDivingArmory.Plugin.Network.RegisterHandler<NetworkHeader, DLCMobileBaseNotification>(
            NetworkHeader.DLCMobileBase, static notification =>
            {
                if (notification.Success) { DLCMobileBaseClient.NotifySuccess(); }
                else { DLCMobileBaseClient.NotifyFailure(); }
            });
#endif
    }

    internal static void OnContentLoaded()
    {
#if SERVER
        if (LocationType.Prefabs.TryGet(MobileBase.TargetTypeId, out LocationType baseType))
        {
            baseType.DisallowLocationTypeChanges = true;
        }
#endif
    }

    internal static void EnsureDlcAvailable()
    {
        if (dlcUnavailable) { return; }

        if (!DLCMobileBaseOutpostBridge.IsAvailable)
        {
            dlcUnavailable = true;
            if (!dlcUnavailableLogged)
            {
                DebugConsole.NewMessage("未使用dlc");
                dlcUnavailableLogged = true;
            }
            return;
        }

#if SERVER
        if (LocationType.Prefabs.TryGet(MobileBase.TargetTypeId, out LocationType baseType))
        {
            baseType.DisallowLocationTypeChanges = true;
        }
#endif
    }

    internal static void ClearRound() => MobileBase.ClearRound();

    internal static void Dispose()
    {
        MobileBase.Dispose();
        initialized = false;
    }
}
