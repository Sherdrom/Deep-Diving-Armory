using ModuleHealth;

namespace DeepDivingArmory;

internal enum NetworkHeader { Thermal, WeaponUse, DLCMobileBase, RecyclerRequest, RecyclerState, RecyclerNotice, LegacyEquipEffect, KillFeed, Hitmarker, DeepArmorRicochet, CorpseRemovalSetting, MagazineReload, QuestRequest, QuestState, ContractRequest, ContractState, ContractSetting, QuestNotice, Team1Sound }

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
        components.RegisterItemComponents(typeof(DDA.AmmoLoading.DeepAmmoLoader), typeof(DDA.AmmoLoading.DeepManualMagazineLoading),
            typeof(global::LimbDamageMultiplier.DeepLimbDamageMultiplier), typeof(global::DamageFallOff.DeepDamageFallOffAll),
            typeof(global::AdjustEquipmentStat.DeepEquipEffects), typeof(global::ConditionTransfer.DeepConditionTransfer),
            typeof(global::SpinningBarrels.DeepSpinningBarrels), typeof(global::DeepArmor.DeepArmor),
            typeof(global::GrenadeReload.DeepGrenadeReload), typeof(global::ShotgunReload.DeepShotgunReload),
            typeof(global::WeaponModifyMod.WeaponModify), typeof(Quests.DeepContractTerminal));
        Network.RegisterNetworkHeaders<NetworkHeader>();
        ModuleMonitor.Init(hooks);
        // DLCMobileBase 已停用（暂时用不到）：源码目录在 SharedProject.projitems 中排除编译，恢复时两处一起改。
        // DLCMobileBase.DLCMobileBasePlugin.Init(PluginServiceProvider.GetService<IStatusEffectService>(), hooks);
        hooks.RegisterHook<PluginRoundEndedDelegate>(RoundEnded);
        hooks.RegisterHook<PluginRoundStartedDelegate>(RoundStarted);
        Quests.QuestRuntime.Register(hooks);
        Harmony harmony = patches.GetHarmony();
        VceEvents.Register();
        ProjectilePatches.Install(harmony);
        NoProjectileConsume.Install(harmony);
        DDA.AmmoLoading.Plugin.Init(harmony, Package);
        ModuleMonitor.Install("DeepSlotExpanded", "[DeepSlotExpanded] ", () => DeepSlotExpanded.DeepSlotExpandedPlugin.Init(harmony));
        ModuleMonitor.Install("AfflictionRestriction", "[AfflictionRestriction] ", () => AfflictionRestriction.AfflictionRestrictionPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology (the Lua side is disabled with "do return end").
        ModuleMonitor.Install("NoCollisionHoldable", "[NoCollisionHoldable] ", () => NoCollisionHoldable.NoCollisionHoldablePatch.Install(harmony));
        ModuleMonitor.Install("Hs3000ExoskeletonLock", "[Hs3000ExoskeletonLock] ", () => Hs3000ExoskeletonLock.Hs3000ExoskeletonLockPatch.Install(harmony));
        ModuleMonitor.Install("ResistanceLimit", "[ResistanceLimit] ", () => ResistanceLimit.ResistanceLimitPatch.Install(harmony));
        ModuleMonitor.Install("HeadsetTeamAutoSwitch", "[HeadsetTeamAutoSwitch] ", () => HeadsetTeamAutoSwitch.HeadsetTeamAutoSwitchPatch.Install(harmony));
        ModuleMonitor.Install("ChipBodyshotPenetration", "[ChipBodyshotPenetration] ", () => ChipBodyshotPenetration.ChipBodyshotPenetrationPatch.Install(harmony));
        ModuleMonitor.Install("HeadShotMultiplier", "[HeadShotMultiplier] ", () => HeadShotMultiplier.HeadShotMultiplierPatch.Install(harmony));
        ModuleMonitor.Install("LimbDamageMultiplier", "[LimbDamageMultiplier] ", () => LimbDamageMultiplier.LimbDamageMultiplierPatch.Install(harmony));
        // GiveTalents disabled: deep_talent_all has no active abilities and weapon effects gate on the team1 DeepEquipEffects condition.
        ModuleMonitor.Install("GateBeaconStation", "[GateBeaconStation] ", () => GateBeaconStation.GateBeaconStationPatch.Install(harmony));
        ModuleMonitor.Install("NpcMagazineLoadout", "[NpcMagazineLoadout] ", () => NpcMagazineLoadout.NpcMagazineLoadoutPatch.Install(harmony));
        ModuleMonitor.Install("NoInjuryShaking", "[NoInjuryShaking] ", () => NoInjuryShaking.NoInjuryShakingPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/DamageFallOffAll.lua (the Lua side is disabled).
        ModuleMonitor.Install("DamageFallOff", "[DamageFallOff] ", () => DamageFallOff.DamageFallOffPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua (the Lua side is disabled).
        ModuleMonitor.Install("NoFriendlyDamage", "[NoFriendlyDamage] ", () => NoFriendlyDamage.NoFriendlyDamagePatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/CarriedItemSyncThrottle.lua (the Lua side is disabled).
        ModuleMonitor.Install("CarriedItemSyncThrottle", "[CarriedItemSyncThrottle] ", () => CarriedItemSyncThrottle.CarriedItemSyncThrottlePatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/BlockContainerInsertion.lua (the Lua side is disabled).
        ModuleMonitor.Install("BlockContainerInsertion", "[BlockContainerInsertion] ", () => BlockContainerInsertion.BlockContainerInsertionPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/SpawnBlindBox.lua (the Lua side is disabled).
        ModuleMonitor.Install("SpawnBlindBox", "[SpawnBlindBox] ", () => SpawnBlindBox.BlindBoxPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/AdjustStatvalue/AdjustEquipmentStatvalue.lua (the Lua side is disabled).
        ModuleMonitor.Install("AdjustEquipmentStat", "[AdjustEquipmentStat] ", () => AdjustEquipmentStat.AdjustEquipmentStatPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/DeepClaymoreAutoArm.lua (the Lua side is disabled).
        ModuleMonitor.Install("ClaymoreAutoArm", "[ClaymoreAutoArm] ", () => ClaymoreAutoArm.ClaymoreAutoArmPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/ContainerConditionTransfer.lua (the Lua side is disabled).
        ModuleMonitor.Install("ConditionTransfer", "[ConditionTransfer] ", () => ConditionTransfer.ConditionTransferPatch.Install(harmony));
        ModuleMonitor.Install("MagazineReload", "[MagazineReload] ", () => MagazineReloadPatch.Install(harmony));
        // Ported from Lua/Scripts/BenzeneTechnology/ReloadGrenadeLauncher/M32.lua (the Lua side is disabled).
        ModuleMonitor.Install("GrenadeReload", "[GrenadeReload] ", () => GrenadeReload.GrenadeReloadPatch.Install(harmony));
        // Ported from Lua/Scripts/BenzeneTechnology/ReloadShotGun/* (the Lua side is disabled).
        ModuleMonitor.Install("ShotgunReload", "[ShotgunReload] ", () => ShotgunReload.ShotgunReloadPatch.Install(harmony));
        // Ported from Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua (the Lua side is disabled).
        ModuleMonitor.Install("EnemyBattleBehavior", "[EnemyBattleBehavior] ", () => EnemyBattleBehavior.EnemyBattleBehaviorPatch.Install(harmony));
        // Ported and redesigned from Lua/Scripts/PeachTechnology/KillNotification.lua (the Lua side is disabled).
        ModuleMonitor.Install("KillNotification", "[KillNotification] ", () => KillNotification.KillNotificationSync.Install(harmony));
        // Ported and rewritten from Lua/Scripts/PeachTechnology/DeepHitmarker.lua (the Lua side is disabled).
        ModuleMonitor.Install("DeepHitmarker", "[DeepHitmarker] ", () => DeepHitmarker.HitmarkerSync.Install(harmony));
        // Ported and optimized from Lua/Scripts/AliceTechnology/armorMain.lua (the Lua side is disabled).
        ModuleMonitor.Install("DeepArmor", "[DeepArmor] ", () => DeepArmor.DeepArmorPatch.Install(harmony));
        ModuleMonitor.Install("AvoidMissionConflicts", "[AvoidMissionConflicts] ", () => AvoidMissionConflicts.AvoidMissionConflictsPatch.Install(harmony));
        ModuleMonitor.Install("WreckEnemyPatrol", "[WreckEnemyPatrol] ", () => WreckEnemyPatrol.WreckEnemyPatrolPatch.Install(harmony));
        ModuleMonitor.Install("BattlefieldWreckCleaner", "[BattlefieldWreckCleaner] ", () => BattlefieldWreckCleaner.BattlefieldWreckCleanerPatch.Install(harmony));
        ModuleMonitor.Install("BlockOutpostClaim", "[BlockOutpostClaim] ", () => BlockOutpostClaim.BlockOutpostClaimPatch.Install(harmony));
        // Ported from Lua/Scripts/AliceTechnology/CorpseRemover.lua (the Lua side is disabled).
        ModuleMonitor.Install("CorpseRemover", "[CorpseRemover] ", () => CorpseRemover.CorpseRemoverPatch.Install(harmony));
        ModuleMonitor.Install("TalentsTeam1", "[TalentsTeam1] ", () => TalentsTeam1.TalentsTeam1Patch.Install(harmony));
        ModuleMonitor.Install("EnemyTalents", "[EnemyTalents] ", () => TalentsEnemy.EnemyTalentsPatch.Install(harmony));
        ModuleMonitor.Install("EnemyNpcAbilities", "[EnemyNpcAbilities] ", () => TalentsEnemy.EnemyNpcAbilityPatch.Install(harmony));
        ModuleMonitor.Install("StunGrenadeRagdoll", "[StunGrenadeRagdoll] ", () => StunGrenadeRagdoll.StunGrenadeRagdollPatch.Install(harmony));
        ModuleMonitor.Install("WeaponModify", "[WeaponModify] ", () => WeaponModifyMod.WeaponModifyPatches.Install(harmony));
        ModuleMonitor.Install("ContractRestrictions", "[ContractRestrictions] ", () => Quests.ContractRestrictions.Install(harmony));
        ModuleMonitor.Install("ContractCrewEffects", "[ContractCrewEffects] ", () => Quests.ContractCrewEffects.Install(harmony));
        ModuleMonitor.Install("ContractEnemyEffects", "[ContractEnemyEffects] ", () => Quests.ContractEnemyEffects.Install(harmony));
        ModuleMonitor.Install("ReinforcementPool", "[ReinforcementPool] ", () => global::DeepDivingArmory.ReinforcementPool.ReinforcementPool.Install(harmony));
#if CLIENT
        global::WeaponModifyMod.WeaponModify.RegisterDiagnostics();
#endif
        // WreckEnemyPatrol polls a 1 s report tick, like the Lua think hook it replaces.
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(WreckEnemyPatrol.WreckEnemyPatrolPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(ClaymoreAutoArm.ClaymoreAutoArmPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(ConditionTransfer.ConditionTransferPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(EnemyBattleBehavior.EnemyBattleBehaviorPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(CorpseRemover.CorpseRemoverPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(TalentsTeam1.TalentsTeam1Patch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(TalentsEnemy.EnemyNpcAbilityPatch.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(Quests.ContractEnemyEffects.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(global::DeepDivingArmory.ReinforcementPool.ReinforcementPool.Update);
#if CLIENT
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(global::MissionEnemyRadar.EnemyRadar.Update);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(global::DeepDivingArmory.ReinforcementPool.ReinforcementPreloader.Update);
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
        ModuleMonitor.Install("HeadsetFootstepAmplifier", "[HeadsetFootstepAmplifier] ", () => global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierPatch.Install(harmony));
        // Ported from Lua/Scripts/BenzeneTechnology/zoom.lua (the Lua side is disabled).
        ModuleMonitor.Install("SightZoom", "[SightZoom] ", () => global::SightZoom.SightZoomPatch.Install(harmony));
        // Client-only visual module: the item component is registered above; Warm() logs on the first round.
        ModuleMonitor.Track("SpinningBarrels", "[SpinningBarrels] ");
        ModuleMonitor.Track("MissionEnemyRadar", "[MissionEnemyRadar] ");
        ModuleMonitor.Install("DynamicalParticleEmitter", "[DynamicalParticleEmitter] ", () => global::DynamicalParticleEmitter.DynamicalParticleEmitterPatch.Install(harmony));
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
        using var statusLogs = ModuleMonitor.BeginStatusLogScope();
        ModuleMonitor.NotifyContentLoaded();
#if CLIENT
        DeepVisionPatch.DeepVisionPatch.LoadTextures();
        PatchOptionalMods();
#endif
        patches.PatchAll();
        // 内容（重新）加载完成后重建 deep_onlyaffectcharacter/deep_onlyaffectlimbs 规则缓存。
        AfflictionRestriction.AfflictionRestrictionRules.Warm();
        // Rebuild the deep_nocollisionholdable item cache (also covers content hot reloads).
        NoCollisionHoldable.NoCollisionHoldableRules.Warm();
        ResistanceLimit.ResistanceLimitRules.Warm();
        // Rebuild mission conflict groups from the deep_conflictteam attribute on mission XML elements.
        AvoidMissionConflicts.AvoidMissionConflictsRules.Warm();
        // Rebuild the deep_cleanwreck mission set (which battlefield wrecks are cleaned).
        BattlefieldWreckCleaner.BattlefieldWreckCleanerRules.Warm();
        // Rebuild the deep_allowenemypatrol wreck tag set (whose wreck hostiles patrol again).
        WreckEnemyPatrol.WreckEnemyPatrolRules.Warm();
        // Rebuild the deep_fixroundspawn mission set (whose beacon/wreck forcing waits for selection).
        GateBeaconStation.GateBeaconStationRules.Warm();
        // Rebuild the deep_allowclaim location type set (where outpost claiming stays impossible).
        BlockOutpostClaim.BlockOutpostClaimRules.Warm();
        // Rebuild the deep_adjustpenetration item table (installed chips adjust gun penetration).
        ChipBodyshotPenetration.ChipBodyshotPenetrationRules.Warm();
        // Rebuild the LimbDamageMultiplier rule table (per-limb, per-affliction gun damage scaling).
        LimbDamageMultiplier.LimbDamageMultiplierRules.Warm();
        // Rebuild the injury immunity table (deep_noarmshaking/deep_nolegdeceleration afflictions).
        NoInjuryShaking.NoInjuryShakingRules.Warm();
        // Rebuild the ammo falloff table (DeepDamageFallOffAll elements on ammo items).
        DamageFallOff.DamageFallOffRules.Warm();
        // Rebuild the deep_friendlydamagemultiplier table (items installed in a gun).
        NoFriendlyDamage.NoFriendlyDamageRules.Warm();
        // Resolve the container whitelist of the carried item sync throttle.
        CarriedItemSyncThrottle.CarriedItemSyncThrottleRules.Warm();
        // Rebuild the deep_blockedcontainers table (items that must not enter certain containers).
        BlockContainerInsertion.BlockContainerInsertionRules.Warm();
        // Parse the BlindBox pools of every NPC itemset.
        SpawnBlindBox.BlindBoxRules.Warm();
        // Pre-parse prefab headshot multiplier tags so the combat hot path does not allocate Item.Tags.
        HeadShotMultiplier.HeadShotMultiplierRule.Warm();
        // Rebuild the DeepEquipEffects table (equipment stats declared on item XML elements).
        AdjustEquipmentStat.AdjustEquipmentStatRules.Warm();
        ClaymoreAutoArm.ClaymoreAutoArmRules.Warm();
        ConditionTransfer.ConditionTransferRules.Warm();
        GrenadeReload.GrenadeReloadRules.Warm();
        ShotgunReload.ShotgunReloadRules.Warm();
        EnemyBattleBehavior.EnemyBattleBehaviorRules.Warm();
        TalentsEnemy.EnemyJobProfileRules.Warm();
        TalentsEnemy.EnemyNpcAbilityRules.Warm();
        DeepArmor.DeepArmorRules.Warm();
        DeepSlotExpanded.DeepSlotExpandedPlugin.WarmPrefabCache();
        // Rebuild the deep_ragdollseconds/deep_flashseconds explosion rule table.
        StunGrenadeRagdoll.StunGrenadeRagdollRules.Warm();
        Quests.ContractRestrictions.Warm();
#if CLIENT
        global::MissionEnemyRadar.EnemyRadar.Warm();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierRules.Warm();
        global::SightZoom.SightZoomRules.Warm();
        global::SpinningBarrels.DeepSpinningBarrels.Warm();
        global::DynamicalParticleEmitter.DynamicalParticleEmitterRules.Warm();
        global::GrenadeReload.DeepGrenadeReload.PreloadSounds();
        global::ShotgunReload.DeepShotgunReload.PreloadSounds();
#endif
        // DLCMobileBase 已停用（暂时用不到）。
        // DLCMobileBase.DLCMobileBasePlugin.OnContentLoaded();
        DDA.AmmoLoading.Plugin.PatchWeapons(patches.GetHarmony());
    }

#if CLIENT
    private void PatchOptionalMods()
    {
        MagazineReloadPatch.ConnectPressR();
        VanillaBugFixes.Plugin.PatchPerformanceEnhancement(patches.GetHarmony());
        MoreInformationDisplay.Plugin.DisableStandalone();
    }
#endif

    private static void RoundEnded(GameSession session) => ClearRound();

    private void RoundStarted(GameSession session)
    {
        using var statusLogs = ModuleMonitor.BeginStatusLogScope();
        ModuleMonitor.NotifyContentLoaded();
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
        TalentsEnemy.EnemyJobProfileRules.Warm();
        TalentsEnemy.EnemyNpcAbilityRules.Warm();
        DeepArmor.DeepArmorRules.Warm(contentFinal: true);
        DeepSlotExpanded.DeepSlotExpandedPlugin.WarmPrefabCache();
        StunGrenadeRagdoll.StunGrenadeRagdollRules.Warm();
        Quests.ContractRestrictions.Warm();
#if CLIENT
        global::MissionEnemyRadar.EnemyRadar.Warm();
        global::DeepDivingArmory.ReinforcementPool.ReinforcementPreloader.OnRoundStarted();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierRules.Warm();
        global::SightZoom.SightZoomRules.Warm();
        global::SpinningBarrels.DeepSpinningBarrels.Warm();
        global::DynamicalParticleEmitter.DynamicalParticleEmitterRules.Warm();
        global::GrenadeReload.DeepGrenadeReload.PreloadSounds();
        global::ShotgunReload.DeepShotgunReload.PreloadSounds();
#endif
        EnemyBattleBehavior.EnemyBattleBehaviorPatch.OnRoundStarted();
        TalentsEnemy.EnemyNpcAbilityPatch.OnRoundStarted();
        global::DeepDivingArmory.ReinforcementPool.ReinforcementPool.OnRoundStarted();
        HeadShotMultiplier.HeadShotMultiplierRule.Warm();
        // 新巡回开始：结算上一巡回遗留的虚拟库存（敌人装备折算马克、玩家装备装箱送回船）。
        RecyclerMerchant.RecyclerServer.OnRoundStarted();
    }

    private static void ClearRound()
    {
        Quests.QuestRuntime.ClearRound();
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
        MagazineReloadPatch.ClearRound();
        GrenadeReload.GrenadeReloadPatch.ClearRound();
        ShotgunReload.ShotgunReloadPatch.ClearRound();
        EnemyBattleBehavior.EnemyBattleBehaviorPatch.Clear();
        global::KillNotification.KillNotificationSync.ClearRound();
        CorpseRemover.CorpseRemoverPatch.ClearRound();
        TalentsTeam1.TalentsTeam1Patch.ClearRound();
        TalentsEnemy.EnemyTalentsPatch.ClearRound();
        TalentsEnemy.EnemyNpcAbilityPatch.ClearRound();
        global::DeepDivingArmory.ReinforcementPool.ReinforcementPool.ClearRound();
        global::DeepHitmarker.HitmarkerSync.ClearRound();
        // DLCMobileBase 已停用（暂时用不到）。
        // DLCMobileBase.DLCMobileBasePlugin.ClearRound();
#if CLIENT
        MoreInformationDisplay.Patch_TooltipShiftRefresh.ClearRound();
        DeepVisionPatch.DeepVisionPatch.ClearRound();
        DDA.AmmoLoading.DeepAmmoLoader.ClosePresetPrompts();
        DDA.AmmoLoading.DeepManualMagazineLoading.ResetClient();
        ThermalVisablePatch.ThermalVisablePatch.ClearRound();
        global::MissionEnemyRadar.EnemyRadar.Clear();
        global::DeepDivingArmory.ReinforcementPool.ReinforcementPreloader.ClearRound();
        global::HeadsetFootstepAmplifier.HeadsetFootstepAmplifierPatch.ClearRound();
        global::SightZoom.SightZoomPatch.ClearRound();
        global::DynamicalParticleEmitter.DynamicalParticleEmitterPatch.ClearRound();
        RecyclerMerchant.RecyclerUI.ClearRound();
        RecyclerMerchant.RecyclerServer.ClearRound();
#else
        EntitySpawnerBudget.Plugin.ClearRound();
        RecyclerMerchant.RecyclerServer.ClearRound();
#endif
    }

    public void Dispose()
    {
        VceEvents.Dispose();
        ClearRound();
        Quests.QuestRuntime.Dispose();
        NpcMagazineLoadout.NpcMagazineLoadoutPatch.Dispose();
        SpawnBlindBox.BlindBoxRules.Clear();
        GateBeaconStation.GateBeaconStationPatch.Clear();
        ClaymoreAutoArm.ClaymoreAutoArmRules.Clear();
        ConditionTransfer.ConditionTransferRules.Clear();
        GrenadeReload.GrenadeReloadRules.Clear();
        ShotgunReload.ShotgunReloadRules.Clear();
        EnemyBattleBehavior.EnemyBattleBehaviorRules.Clear();
        DeepArmor.DeepArmorRules.Clear();
        DeepSlotExpanded.SlotRegistry.ClearForReload();
        DamageFallOff.DamageFallOffPatch.Dispose();
        TalentsTeam1.TalentsTeam1Patch.Dispose();
        TalentsEnemy.EnemyTalentsPatch.Dispose();
        TalentsEnemy.EnemyJobProfileRules.Clear();
        TalentsEnemy.EnemyNpcAbilityPatch.Dispose();
        TalentsEnemy.EnemyNpcAbilityRules.Clear();
        Quests.ContractRestrictions.Clear();
        Quests.ContractEnemyEffects.Dispose();
        global::DeepDivingArmory.ReinforcementPool.ReinforcementPool.Dispose();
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
        global::DynamicalParticleEmitter.DynamicalParticleEmitterPatch.Dispose();
        global::SpinningBarrels.DeepSpinningBarrels.DisposeGraphics();
        global::DeepArmor.DeepArmorPatch.DisposeGraphics();
        global::GrenadeReload.DeepGrenadeReload.DisposeGraphics();
        global::ShotgunReload.DeepShotgunReload.DisposeGraphics();
        global::WeaponModifyMod.WeaponModify.UnregisterDiagnostics();
        global::MissionEnemyRadar.EnemyRadar.ClearRules();
#endif
        ModuleMonitor.Dispose();
    }
}
