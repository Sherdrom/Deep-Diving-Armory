namespace DeepDivingArmory;

internal enum NetworkHeader { Thermal, WeaponUse, DLCMobileBase, RecyclerRequest, RecyclerState, RecyclerNotice, LegacyEquipEffect, KillFeed, Hitmarker, DeepArmorRicochet }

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
        components.RegisterItemComponents(typeof(DDA.AmmoLoading.DeepAmmoLoader), typeof(DDA.AmmoLoading.ManualMagazineLoading),
            typeof(global::LimbDamageMultiplier.LimbDamageMultiplier), typeof(global::DamageFallOff.DamageFallOffAll),
            typeof(global::AdjustEquipmentStat.EquipEffects), typeof(global::ConditionTransfer.ConditionTransfer),
            typeof(global::SpinningBarrels.SpinningBarrels), typeof(global::DeepArmor.DeepArmor),
            typeof(global::GrenadeReload.GrenadeReload), typeof(global::ShotgunReload.ShotgunReload));
        Network.RegisterNetworkHeaders<NetworkHeader>();
        // DLCMobileBase 已停用（暂时用不到）：源码目录在 SharedProject.projitems 中排除编译，恢复时两处一起改。
        // DLCMobileBase.DLCMobileBasePlugin.Init(PluginServiceProvider.GetService<IStatusEffectService>(), hooks);
        hooks.RegisterHook<PluginRoundEndedDelegate>(RoundEnded);
        hooks.RegisterHook<PluginRoundStartedDelegate>(RoundStarted);
        ProjectilePatches.Install(patches.GetHarmony());
        NoProjectileConsume.Install(patches.GetHarmony());
        DDA.AmmoLoading.Plugin.Init(patches.GetHarmony(), Package);
        DeepSlotExpanded.DeepSlotExpandedPlugin.Init(patches.GetHarmony());
        AfflictionRestriction.AfflictionRestrictionPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology (the Lua side is disabled with "do return end").
        NoCollisionHoldable.NoCollisionHoldablePatch.Install(patches.GetHarmony());
        Hs3000ExoskeletonLock.Hs3000ExoskeletonLockPatch.Install(patches.GetHarmony());
        ResistanceLimit.ResistanceLimitPatch.Install(patches.GetHarmony());
        HeadsetTeamAutoSwitch.HeadsetTeamAutoSwitchPatch.Install(patches.GetHarmony());
        ChipBodyshotPenetration.ChipBodyshotPenetrationPatch.Install(patches.GetHarmony());
        HeadShotMultiplier.HeadShotMultiplierPatch.Install(patches.GetHarmony());
        LimbDamageMultiplier.LimbDamageMultiplierPatch.Install(patches.GetHarmony());
        GiveTalents.GiveTalentsPatch.Install(patches.GetHarmony());
        GateBeaconStation.GateBeaconStationPatch.Install(patches.GetHarmony());
        NpcMagazineLoadout.NpcMagazineLoadoutPatch.Install(patches.GetHarmony());
        NoInjuryShaking.NoInjuryShakingPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/DamageFallOffAll.lua (the Lua side is disabled).
        DamageFallOff.DamageFallOffPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua (the Lua side is disabled).
        NoFriendlyDamage.NoFriendlyDamagePatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/CarriedItemSyncThrottle.lua (the Lua side is disabled).
        CarriedItemSyncThrottle.CarriedItemSyncThrottlePatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/BlockContainerInsertion.lua (the Lua side is disabled).
        BlockContainerInsertion.BlockContainerInsertionPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/SpawnBlindBox.lua (the Lua side is disabled).
        SpawnBlindBox.BlindBoxPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/AdjustStatvalue/AdjustEquipmentStatvalue.lua (the Lua side is disabled).
        AdjustEquipmentStat.AdjustEquipmentStatPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/DeepClaymoreAutoArm.lua (the Lua side is disabled).
        ClaymoreAutoArm.ClaymoreAutoArmPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/ContainerConditionTransfer.lua (the Lua side is disabled).
        ConditionTransfer.ConditionTransferPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/BenzeneTechnology/ReloadGrenadeLauncher/M32.lua (the Lua side is disabled).
        GrenadeReload.GrenadeReloadPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/BenzeneTechnology/ReloadShotGun/* (the Lua side is disabled).
        ShotgunReload.ShotgunReloadPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua (the Lua side is disabled).
        EnemyBattleBehavior.EnemyBattleBehaviorPatch.Install(patches.GetHarmony());
        // Ported and redesigned from Lua/Scripts/PeachTechnology/KillNotification.lua (the Lua side is disabled).
        KillNotification.KillNotificationSync.Install(patches.GetHarmony());
        // Ported and rewritten from Lua/Scripts/PeachTechnology/DeepHitmarker.lua (the Lua side is disabled).
        DeepHitmarker.HitmarkerSync.Install(patches.GetHarmony());
        // Ported and optimized from Lua/Scripts/AliceTechnology/armorMain.lua (the Lua side is disabled).
        DeepArmor.DeepArmorPatch.Install(patches.GetHarmony());
        AvoidMissionConflicts.AvoidMissionConflictsPatch.Install(patches.GetHarmony());
        WreckEnemyPatrol.WreckEnemyPatrolPatch.Install(patches.GetHarmony());
        BattlefieldWreckCleaner.BattlefieldWreckCleanerPatch.Install(patches.GetHarmony());
        BlockOutpostClaim.BlockOutpostClaimPatch.Install(patches.GetHarmony());
        // WreckEnemyPatrol polls a 1 s report tick, like the Lua think hook it replaces.
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(WreckEnemyPatrol.WreckEnemyPatrolPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(ClaymoreAutoArm.ClaymoreAutoArmPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(ConditionTransfer.ConditionTransferPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(EnemyBattleBehavior.EnemyBattleBehaviorPatch.Update);
#if CLIENT
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(global::MissionEnemyRadar.EnemyRadar.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(global::KillNotification.KillNotificationHud.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(DeepSlotExpanded.DeepSlotExpandedPlugin.UpdateClient);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(RecyclerMerchant.RecyclerUI.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(RecyclerMerchant.RecyclerServer.Update);
        hooks.RegisterHook<PluginHandleEscapeKeyDelegate>(RecyclerMerchant.RecyclerUI.HandleEscape);
        RecyclerMerchant.RecyclerUI.Init();
        PluginSettings.Register(Package, PluginServiceProvider.GetService<ISettingsService>());
        DeepVisionPatch.DeepVisionPatch.RegisterActions(PluginServiceProvider.GetService<IStatusEffectService>());
        ThermalVisablePatch.ThermalVisablePatch.Register();
        AdjustEquipmentStat.AdjustEquipmentStatPatch.RegisterNetwork();
        global::KillNotification.KillNotificationSync.RegisterNetwork();
        global::DeepHitmarker.HitmarkerSync.RegisterNetwork();
        global::DeepArmor.DeepArmorPatch.RegisterNetwork();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierPatch.Install(patches.GetHarmony());
        // Ported from Lua/Scripts/BenzeneTechnology/zoom.lua (the Lua side is disabled).
        global::SightZoom.SightZoomPatch.Install(patches.GetHarmony());
        WeaponSyncFix.WeaponUseFeedback.Register();
#else
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(EntitySpawnerBudget.Plugin.OnUpdate);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(RecyclerMerchant.RecyclerServer.Update);
        RecyclerMerchant.RecyclerServer.Init();
        hooks.RegisterHook<PluginClientJoinedRoundDelegate>(ThermalVisablePatch.ThermalVisablePatch.SyncClient);
        hooks.RegisterHook<PluginClientJoinedRoundDelegate>(AdjustEquipmentStat.AdjustEquipmentStatPatch.SyncLegacyToClient);
#endif
    }

    public void OnContentLoaded()
    {
#if CLIENT
        DeepVisionPatch.DeepVisionPatch.LoadTextures();
        PatchOptionalMods();
#endif
        patches.PatchAll();
        // 内容（重新）加载完成后重建 onlyaffectcharacter/onlyaffectlimbs 规则缓存。
        AfflictionRestriction.AfflictionRestrictionRules.Warm();
        GiveTalents.GiveTalentsPatch.Warm();
        // Rebuild the nocollisionholdable item cache (also covers content hot reloads).
        NoCollisionHoldable.NoCollisionHoldableRules.Warm();
        ResistanceLimit.ResistanceLimitRules.Warm();
        // Rebuild mission conflict groups from the conflictteam attribute on mission XML elements.
        AvoidMissionConflicts.AvoidMissionConflictsRules.Warm();
        // Rebuild the cleanwreck mission set (which battlefield wrecks are cleaned).
        BattlefieldWreckCleaner.BattlefieldWreckCleanerRules.Warm();
        // Rebuild the allowenemypatrol wreck tag set (whose wreck hostiles patrol again).
        WreckEnemyPatrol.WreckEnemyPatrolRules.Warm();
        // Rebuild the fixroundspawn mission set (whose beacon/wreck forcing waits for selection).
        GateBeaconStation.GateBeaconStationRules.Warm();
        // Rebuild the allowclaim location type set (where outpost claiming stays impossible).
        BlockOutpostClaim.BlockOutpostClaimRules.Warm();
        // Rebuild the adjustpenetration item table (installed chips adjust gun penetration).
        ChipBodyshotPenetration.ChipBodyshotPenetrationRules.Warm();
        // Rebuild the LimbDamageMultiplier rule table (per-limb, per-affliction gun damage scaling).
        LimbDamageMultiplier.LimbDamageMultiplierRules.Warm();
        // Rebuild the injury immunity table (noarmshaking/nolegdeceleration afflictions).
        NoInjuryShaking.NoInjuryShakingRules.Warm();
        // Rebuild the ammo falloff table (DamageFallOffAll elements on ammo items).
        DamageFallOff.DamageFallOffRules.Warm();
        // Rebuild the friendlydamagemultiplier table (items installed in a gun).
        NoFriendlyDamage.NoFriendlyDamageRules.Warm();
        // Resolve the container whitelist of the carried item sync throttle.
        CarriedItemSyncThrottle.CarriedItemSyncThrottleRules.Warm();
        // Rebuild the blockedcontainers table (items that must not enter certain containers).
        BlockContainerInsertion.BlockContainerInsertionRules.Warm();
        // Parse the BlindBox pools of every NPC itemset.
        SpawnBlindBox.BlindBoxRules.Warm();
        // Pre-parse prefab headshot multiplier tags so the combat hot path does not allocate Item.Tags.
        HeadShotMultiplier.HeadShotMultiplierRule.Warm();
        // Rebuild the EquipEffects table (equipment stats declared on item XML elements).
        AdjustEquipmentStat.AdjustEquipmentStatRules.Warm();
        ClaymoreAutoArm.ClaymoreAutoArmRules.Warm();
        ConditionTransfer.ConditionTransferRules.Warm();
        GrenadeReload.GrenadeReloadRules.Warm();
        ShotgunReload.ShotgunReloadRules.Warm();
        EnemyBattleBehavior.EnemyBattleBehaviorRules.Warm();
        DeepArmor.DeepArmorRules.Warm();
        DeepSlotExpanded.DeepSlotExpandedPlugin.WarmPrefabCache();
#if CLIENT
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierRules.Warm();
        global::SightZoom.SightZoomRules.Warm();
        global::SpinningBarrels.SpinningBarrels.Warm();
        global::GrenadeReload.GrenadeReload.PreloadSounds();
        global::ShotgunReload.ShotgunReload.PreloadSounds();
#endif
        // DLCMobileBase 已停用（暂时用不到）。
        // DLCMobileBase.DLCMobileBasePlugin.OnContentLoaded();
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

    private void RoundStarted(GameSession session)
    {
#if CLIENT
        PatchOptionalMods();
#endif
        // Prefabs and NPC sets from packages loaded after ours only exist by now, so rebuild their caches here.
        AfflictionRestriction.AfflictionRestrictionRules.Warm();
        NoCollisionHoldable.NoCollisionHoldableRules.Warm();
        ResistanceLimit.ResistanceLimitRules.Warm(contentFinal: true);
        AvoidMissionConflicts.AvoidMissionConflictsRules.Warm(contentFinal: true);
        BattlefieldWreckCleaner.BattlefieldWreckCleanerRules.Warm();
        WreckEnemyPatrol.WreckEnemyPatrolRules.Warm();
        GateBeaconStation.GateBeaconStationRules.Warm();
        BlockOutpostClaim.BlockOutpostClaimRules.Warm();
        ChipBodyshotPenetration.ChipBodyshotPenetrationRules.Warm();
        LimbDamageMultiplier.LimbDamageMultiplierRules.Warm();
        NoInjuryShaking.NoInjuryShakingRules.Warm();
        DamageFallOff.DamageFallOffRules.Warm();
        NoFriendlyDamage.NoFriendlyDamageRules.Warm();
        CarriedItemSyncThrottle.CarriedItemSyncThrottleRules.Warm();
        BlockContainerInsertion.BlockContainerInsertionRules.Warm();
        SpawnBlindBox.BlindBoxRules.Warm();
        AdjustEquipmentStat.AdjustEquipmentStatRules.Warm(contentFinal: true);
        ClaymoreAutoArm.ClaymoreAutoArmRules.Warm();
        ClaymoreAutoArm.ClaymoreAutoArmPatch.OnRoundStarted();
        ConditionTransfer.ConditionTransferRules.Warm();
        ConditionTransfer.ConditionTransferPatch.OnRoundStarted();
        GrenadeReload.GrenadeReloadRules.Warm();
        ShotgunReload.ShotgunReloadRules.Warm();
        EnemyBattleBehavior.EnemyBattleBehaviorRules.Warm();
        DeepArmor.DeepArmorRules.Warm(contentFinal: true);
        DeepSlotExpanded.DeepSlotExpandedPlugin.WarmPrefabCache();
#if CLIENT
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierRules.Warm();
        global::SightZoom.SightZoomRules.Warm();
        global::SpinningBarrels.SpinningBarrels.Warm();
        global::GrenadeReload.GrenadeReload.PreloadSounds();
        global::ShotgunReload.ShotgunReload.PreloadSounds();
#endif
        EnemyBattleBehavior.EnemyBattleBehaviorPatch.OnRoundStarted();
        HeadShotMultiplier.HeadShotMultiplierRule.Warm();
        // 新巡回开始：结算上一巡回遗留的虚拟库存（敌人装备折算马克、玩家装备装箱送回船）。
        RecyclerMerchant.RecyclerServer.OnRoundStarted();
    }

    private static void ClearRound()
    {
        WeaponSyncFix.WeaponUseFeedback.ClearRound();
        ProjectileCollisions.ClearRound();
        NoProjectileConsume.ClearRound();
        FriendlyFireProjectile.ClearRound();
        ContractNoHighPenetration.ClearRound();
        DeepSlotExpanded.DeepSlotExpandedPlugin.ClearRound();
        // Attack windows are keyed by Character.ID; clear them so ids cannot go stale.
        ResistanceLimit.ResistanceLimitPatch.Clear();
        HeadShotMultiplier.HeadShotMultiplierPatch.Clear();
        LimbDamageMultiplier.LimbDamageMultiplierPatch.Clear();
        NoInjuryShaking.NoInjuryShakingPatch.Clear();
        DamageFallOff.DamageFallOffPatch.Clear();
        NoFriendlyDamage.NoFriendlyDamagePatch.Clear();
        CarriedItemSyncThrottle.CarriedItemSyncThrottlePatch.Clear();
        WreckEnemyPatrol.WreckEnemyPatrolPatch.Clear();
        AdjustEquipmentStat.AdjustEquipmentStatPatch.Clear();
        ClaymoreAutoArm.ClaymoreAutoArmPatch.Clear();
        ConditionTransfer.ConditionTransferPatch.Clear();
        GrenadeReload.GrenadeReloadPatch.ClearRound();
        ShotgunReload.ShotgunReloadPatch.ClearRound();
        EnemyBattleBehavior.EnemyBattleBehaviorPatch.Clear();
        global::KillNotification.KillNotificationSync.ClearRound();
        global::DeepHitmarker.HitmarkerSync.ClearRound();
        // DLCMobileBase 已停用（暂时用不到）。
        // DLCMobileBase.DLCMobileBasePlugin.ClearRound();
#if CLIENT
        MoreInformationDisplay.Patch_TooltipShiftRefresh.ClearRound();
        DeepVisionPatch.DeepVisionPatch.ClearRound();
        DDA.AmmoLoading.DeepAmmoLoader.ClosePresetPrompts();
        DDA.AmmoLoading.ManualMagazineLoading.ResetClient();
        ThermalVisablePatch.ThermalVisablePatch.ClearRound();
        global::MissionEnemyRadar.EnemyRadar.Clear();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierPatch.ClearRound();
        global::SightZoom.SightZoomPatch.ClearRound();
        RecyclerMerchant.RecyclerUI.ClearRound();
        RecyclerMerchant.RecyclerServer.ClearRound();
#else
        EntitySpawnerBudget.Plugin.ClearRound();
        RecyclerMerchant.RecyclerServer.ClearRound();
#endif
    }

    public void Dispose()
    {
        ClearRound();
        SpawnBlindBox.BlindBoxRules.Clear();
        GateBeaconStation.GateBeaconStationPatch.Clear();
        ClaymoreAutoArm.ClaymoreAutoArmRules.Clear();
        ConditionTransfer.ConditionTransferRules.Clear();
        GrenadeReload.GrenadeReloadRules.Clear();
        ShotgunReload.ShotgunReloadRules.Clear();
        EnemyBattleBehavior.EnemyBattleBehaviorRules.Clear();
        DeepArmor.DeepArmorRules.Clear();
        DeepSlotExpanded.SlotRegistry.ClearForReload();
        DDA.AmmoLoading.Plugin.Dispose();
        // DLCMobileBase 已停用（暂时用不到）。
        // DLCMobileBase.DLCMobileBasePlugin.Dispose();
#if CLIENT
        DeepVisionPatch.DeepVisionPatch.RemoveActions();
        PluginSettings.Clear();
        DeepLaser.DeepLaser.DisposeGraphics();
        DeepVisionPatch.DeepVisionPatch.DisposeTextures();
        global::KillNotification.KillNotificationHud.DisposeGraphics();
        global::DeepHitmarker.HitmarkerHud.DisposeGraphics();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierPatch.Clear();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierRules.Clear();
        global::SightZoom.SightZoomPatch.Clear();
        global::SightZoom.SightZoomRules.Clear();
        global::SpinningBarrels.SpinningBarrels.DisposeGraphics();
        global::DeepArmor.DeepArmorPatch.DisposeGraphics();
        global::GrenadeReload.GrenadeReload.DisposeGraphics();
        global::ShotgunReload.ShotgunReload.DisposeGraphics();
#endif
    }
}
