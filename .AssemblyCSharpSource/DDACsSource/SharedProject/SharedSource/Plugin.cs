namespace DeepDivingArmory;

internal enum NetworkHeader { Thermal, WeaponUse, DLCMobileBase, RecyclerRequest, RecyclerState, RecyclerNotice }

public sealed class Plugin : IBarotraumaPlugin
{
    internal static ContentPackage Package { get; private set; } = null!;
    internal static IGameNetwork Network { get; private set; } = null!;
    private IHarmonyProvider patches = null!;

    public void Init()
    {
        // The loader creates the plugin instance before it registers services for its assembly.
        Package = PluginServiceProvider.GetService<IContentPackageRetrievalService>().ContentPackage;
        Network = PluginServiceProvider.GetService<IGameNetwork>();
        patches = PluginServiceProvider.GetService<IHarmonyProvider>();
        var hooks = PluginServiceProvider.GetService<ISimpleHookService>();
        var components = PluginServiceProvider.GetService<IItemComponentRegistrar>();
        components.RegisterItemComponents(typeof(DDA.AmmoLoading.DeepAmmoLoader), typeof(DDA.AmmoLoading.ManualMagazineLoading));
        Network.RegisterNetworkHeaders<NetworkHeader>();
        DLCMobileBase.DLCMobileBasePlugin.Init(PluginServiceProvider.GetService<IStatusEffectService>(), hooks);
        hooks.RegisterHook<PluginRoundEndedDelegate>(RoundEnded);
        ProjectilePatches.Install(patches.GetHarmony());
        NoProjectileConsume.Install(patches.GetHarmony());
        DDA.AmmoLoading.Plugin.Init(patches.GetHarmony(), Package);
        DeepSlotExpanded.DeepSlotExpandedPlugin.Init(patches.GetHarmony());
#if CLIENT
        hooks.RegisterHook<PluginRoundStartedDelegate>(_ => PatchOptionalMods());
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(global::MissionEnemyRadar.EnemyRadar.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(RecyclerMerchant.RecyclerUI.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(RecyclerMerchant.RecyclerServer.Update);
        hooks.RegisterHook<PluginHandleEscapeKeyDelegate>(RecyclerMerchant.RecyclerUI.HandleEscape);
        RecyclerMerchant.RecyclerUI.Init();
        PluginSettings.Register(Package, PluginServiceProvider.GetService<ISettingsService>());
        DeepVisionPatch.DeepVisionPatch.RegisterActions(PluginServiceProvider.GetService<IStatusEffectService>());
        ThermalVisablePatch.ThermalVisablePatch.Register();
        WeaponSyncFix.WeaponUseFeedback.Register();
#else
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(EntitySpawnerBudget.Plugin.OnUpdate);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(RecyclerMerchant.RecyclerServer.Update);
        RecyclerMerchant.RecyclerServer.Init();
        hooks.RegisterHook<PluginClientJoinedRoundDelegate>(ThermalVisablePatch.ThermalVisablePatch.SyncClient);
#endif
    }

    public void OnContentLoaded()
    {
#if CLIENT
        DeepVisionPatch.DeepVisionPatch.LoadTextures();
        PatchOptionalMods();
#endif
        patches.PatchAll();
        DLCMobileBase.DLCMobileBasePlugin.OnContentLoaded();
        DDA.AmmoLoading.Plugin.PatchWeapons(patches.GetHarmony());
    }

#if CLIENT
    private void PatchOptionalMods()
    {
        VanillaBugFixes.Plugin.PatchPerformanceEnhancement(patches.GetHarmony());
        MoreInformationDisplay.Plugin.DisableStandalone();
    }
#endif

    private static void RoundEnded(GameSession session) => ClearRound();

    private static void ClearRound()
    {
        WeaponSyncFix.WeaponUseFeedback.ClearRound();
        ProjectileCollisions.ClearRound();
        NoProjectileConsume.ClearRound();
        FriendlyFireProjectile.ClearRound();
        ContractNoHighPenetration.ClearRound();
        DeepSlotExpanded.DeepSlotExpandedPlugin.ClearRound();
        DLCMobileBase.DLCMobileBasePlugin.ClearRound();
#if CLIENT
        MoreInformationDisplay.Patch_TooltipShiftRefresh.ClearRound();
        DeepVisionPatch.DeepVisionPatch.ClearRound();
        DDA.AmmoLoading.DeepAmmoLoader.ClosePresetPrompts();
        DDA.AmmoLoading.ManualMagazineLoading.ResetClient();
        ThermalVisablePatch.ThermalVisablePatch.ClearRound();
        global::MissionEnemyRadar.EnemyRadar.Clear();
        RecyclerMerchant.RecyclerUI.ClearRound();
        RecyclerMerchant.RecyclerServer.ClearRound();
#else
        EntitySpawnerBudget.Plugin.ClearRound();
        RecyclerMerchant.RecyclerServer.Reset();
#endif
    }

    public void Dispose()
    {
        ClearRound();
        DeepSlotExpanded.SlotRegistry.ClearForReload();
        DDA.AmmoLoading.Plugin.Dispose();
        DLCMobileBase.DLCMobileBasePlugin.Dispose();
#if CLIENT
        DeepVisionPatch.DeepVisionPatch.RemoveActions();
        PluginSettings.Clear();
        DeepLaser.DeepLaser.DisposeGraphics();
        DeepVisionPatch.DeepVisionPatch.DisposeTextures();
#endif
    }
}
