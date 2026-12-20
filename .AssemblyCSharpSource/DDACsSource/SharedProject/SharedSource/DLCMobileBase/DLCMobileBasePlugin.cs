using MobileBase = global::DLCMobileBase.DLCMobileBase;

namespace DLCMobileBase;

internal static class DLCMobileBasePlugin
{
    private static bool initialized;
    private static bool dlcUnavailable;
    private static bool dlcUnavailableLogged;

    internal static void Init(IStatusEffectService statusEffectService, ISimpleHookService hooks)
    {
        if (initialized) { return; }
        initialized = true;

        // 动作工厂必须在内容解析前注册；DLC 程序集此时可能尚未加载，
        // 因此 PersistentOutpostData 的可用性检查延后到 OnContentLoaded。
        statusEffectService.RegisterAction(new StatusEffectActionFactory("DDA_DLCMobileBase",
            (effect, _) => new DLCMobileBaseAction()));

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

#if CLIENT
        // DLC 已加载：安装客户端弹窗抑制补丁。
        // DLC 的归属同步会用默认 createMessageBox=true 调用 SetPlayerOwned，
        // 导致移动基地迁移时弹出“哨站失守”提示。
        DLCMobileBasePopupGuard.Install(
            PluginServiceProvider.GetService<IHarmonyProvider>(),
            DLCMobileBaseOutpostBridge.DataType);
#endif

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
