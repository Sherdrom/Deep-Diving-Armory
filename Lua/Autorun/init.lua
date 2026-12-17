Deep_Lua = Deep_Lua or {}
Deep_Lua.Path = ...

-- 全局工具库(AfflictionHelper): 日志器/任务标识/换弹状态/共享静态, 必须先于所有脚本加载
dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/HelperFunctions.lua")

-- Control 系 patch 合并调度器：将 9 个 Character.Control/ControlLocalPlayer
-- 的独立 patch 合并为 2 个（每帧 Lua 互操作 9 次 -> 2 次）。
-- 必须先于 zoom/reloadPatch/M32/霰弹枪系等注册方加载。
dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/ControlHookHub.lua")

--爱丽丝科技
dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/HelpFunctions.lua")--Help Functions
--dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/armorconfigs.lua")--Armor configs(已转为C#插件DeepArmor,规则由物品XML <DeepArmor>驱动)

--VCE Legacy 护甲框架已全量转为原生 C# 插件 DeepArmor（避免与 VCE 本体冲突，零 Lua 钩子/零重复音效加载）
--dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/VCEFramework.lua")--VCE 命名空间引导(已停用)
--if SERVER or not Game.IsMultiplayer then
--    dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/armorMain.lua")--护甲主体(已转为C#插件DeepArmor)
--end
--if CLIENT or not Game.IsMultiplayer then
--    dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/CL_PlayRicochetSound.lua")--跳弹音效(已转为C#插件DeepArmor)
--end
--dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/configmisc.lua")--护甲配置注册接口(已停用)

--尸体自动清除(已转为C#插件CorpseRemover,含权威端门控/30s延迟/管理员客户端开关同步)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/CorpseRemover.lua")

--dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/deployables.lua")--Deployables

dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/Airburst.lua")--Airburst stuff, work both side

if SERVER or not Game.IsMultiplayer then
    --SACLOS导弹制导(消费者FGM-172定义在weapon/explosive/launchers.xml,该文件未列入filelist.xml,prefab从未加载,框架空转,故停用)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/missileconfigs.lua")--Missile configs, will load before missileframework
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/missileframework.lua")--Missile Main, will be override if Framework is already exist
    dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/LockFix.lua")--Locked Item Fixer
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/AliceTechnology/RefreshTool.lua")--Item Refresh Tool
end
--爱丽丝科技

--苯科技
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/zoom.lua")--瞄具视野(已转为C#插件SightZoom,由物品XML的deep_zoom*属性驱动)
dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/reloadPatch.lua")--换弹自动填充
dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/VirtualMagazineReload.lua")--混装弹匣整匣换弹
dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/TacticalHelmetInterface.lua")--战术头盔开关状态重应用
--所有贴图修改（减少卡顿）
dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/AllSprite/AllSprite.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/HelmetTacSprite/6B47.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/HelmetTacSprite/ALTYN.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/HelmetTacSprite/FAST.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/HelmetTacSprite/FAST_BLACK.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/HelmetTacSprite/GHOST.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/HelmetTacSprite/MASKA.lua")

-- 物品栏贴图修改（有加载类性能问题，巡回加载时间逐渐增加：9s  19s  35s）
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/MosinMagIcon.lua")

--枪械改装系统
local gunsmithPackage = {
    modDir = Deep_Lua.Path,
    entry = "Lua/Scripts/Gunsmith/Config.lua"
}
GunsmithFramework = GunsmithFramework or {}
if GunsmithFramework.RegisterPackage then
    GunsmithFramework.RegisterPackage(gunsmithPackage)
else
    GunsmithFramework.PendingPackages = GunsmithFramework.PendingPackages or {}
    table.insert(GunsmithFramework.PendingPackages, gunsmithPackage)
end

--GL特殊换弹
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadGrenadeLauncher/M32.lua")--(已转为C#插件GrenadeReload,由物品XML的<DeepGrenadeReload>驱动)
--霰弹枪特殊换弹（已全量转为C#插件ShotgunReload,由物品XML的<DeepShotgunReload>驱动）
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadShotGun/M4_super90.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadShotGun/M590.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadShotGun/M870.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadShotGun/M1887.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadShotGun/ServerSync.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadShotGun/supernova.lua")
--火箭筒贴图修改
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadLaunchers/SaintPredator.lua")
--机枪贴图修改
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadMachineGun/6P41.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadMachineGun/M60.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadMachineGun/M249.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadMachineGun/MG42.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadMachineGun/PKP.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadMachineGun/RM338.lua")
--狙击枪贴图修改
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/56BAN.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/AWM.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/FN49.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/GEW43.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/KAR98K.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/LEE.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/M700.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/M1903.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/MK22.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/MOSIN.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/MosinMagIcon.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/R93.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/SKS.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/SV98.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/TYPE_38.lua")
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ReloadSniperRifle/ZHONGZHENG.lua")
--盾牌贴图修改
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/ShieldSprite/MobileShield.lua")
--衣服贴图修改
--dofile(Deep_Lua.Path .. "/Lua/Scripts/BenzeneTechnology/SuitSprite/MarkSuit.lua")
--苯科技

--桃子科技
-- ==================== 双端（客户端与服务端各自加载生效） ====================
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/AdjustStatvalue/AdjustEquipmentStatvalue.lua")--装备属性调整(已转为C#插件,含XML<DeepEquipEffects>/无阵营原生抵消/前置检测/115条旧伤病兼容与联机同步)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/Hs3000ExoskeletonLock.lua")--HS3000需外骨骼持握(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/NoCollisionHoldable.lua")--盾牌不推人(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/NoInjuryShaking.lua")--止痛药，受伤手臂不会乱晃(已转为C#插件,规则改为affliction XML的deep_noarmshaking/deep_nolegdeceleration)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/HeadShotOnly.lua")--致命爆头only(已转为C#插件,规则改由affliction XML的deep_onlyaffectcharacter/deep_onlyaffectlimbs配置)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/DamageFallOffAll.lua")--伤害衰减(已转为C#插件,改由子弹XML的DeepDamageFallOffAll决定)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua")--友谊芯片强制伤害为0(已转为C#插件,规则改为物品XML的deep_friendlydamagemultiplier,仅缩放枪击)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/ResistanceLimit.lua")--抗性限制(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/SpawnBlindBox.lua")--随机生成(已转为C#插件,奖池改为NPC itemset内的<DeepBlindBox>/<DeepPrize>)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/CarriedItemSyncThrottle.lua")--穿戴时移动实体优化(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/BlockContainerInsertion.lua")--强制禁止放入物品栏(已转为C#插件,规则改为物品XML的deep_blockedcontainers)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/HeadsetTeamAutoSwitch.lua")--耳机阵营切换(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/ChipBodyshotPenetration.lua")--碎甲芯片额外穿甲(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/HeadShotMultiplier.lua")--爆头倍率(已转为C#插件)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/GateBeaconStation.lua")--信标站按选中门控(已转为C#插件)

-- ==================== 服务端（AI模拟/物品生成/伤害权威均在服务端） ====================
if SERVER or not Game.IsMultiplayer then
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua")--敌人脑子修改(含手雷逃离/后脑勺视野/随机换武器,已转为C#插件,由Job/Affliction/Item XML属性驱动)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/GiveTalents.lua")--给予天赋(已转为C#插件)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/ContainerConditionTransfer.lua")--压弹机和插板修理台(已转为C#插件,由XML deep_conditiontransfer/<DeepConditionTransfer>驱动)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/DeepClaymoreAutoArm.lua")--敌我识别阔剑(已转为C#插件,由物品XML deep_autoarmmode驱动)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua")--武器对指定肢体的枪伤倍率(已转为C#插件)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/AmmoFill/NpcMagazineLoadout.lua")--NPC虚拟弹匣按身份填充弹药(已转为C#插件)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/AvoidMissionConflicts.lua")--任务冲突自动取消(已转为C#插件)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/WreckEnemyPatrol.lua")--残骸内敌对NPC巡逻与索敌恢复(已转为C#插件)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/BattlefieldWreckCleaner.lua")--战场残骸不生成尸体/装死husk/残骸核心(已转为C#插件)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/BlockOutpostClaim.lua")--禁止占领交战区前哨(DLC占领提示拦截,内部自带权威端守卫)(已转为C#插件)
    -- 注意: SpawnBlindBox 里的 NpcMagazineLoadout.RequeueCharacter 通知已失效（LuaCs 不允许 Lua 注册
    -- 非 Barotrauma.* 类型）。C# 版在角色入队后 0.5s / 2s / 5s 各处理一次，覆盖异步生成延迟。
end
-- ==================== 客户端（UI/音效/本地渲染表现） ====================
if CLIENT or not Game.IsMultiplayer then
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/KillNotification.lua")--击杀通知(已转为C#插件,美化战术击杀播报+武器图标/爆头/连杀/联机权威同步)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/DdaRefreshUI.lua")--额外插槽UI刷新(已整合进C#插件DeepSlotExpandedPlugin.UpdateClient,零Lua每帧开销)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/HeadsetFootstepAmplifier.lua")--耳机声音放大(已转为C#插件,由物品XML deep_footstepvolumemult/deep_footsteprangemult/deep_selffootstepvolumemult/deep_footstepdoorpenetration驱动)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/SpinningBarrels.lua")--手持加特林旋转枪管(已转为C#原生IDrawableComponent组件,由物品XML <DeepSpinningBarrels>驱动)
    --dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/DeepHitmarker.lua")--命中反馈(已重写为C#插件DeepHitmarker:精准准星锚定+SDF抗锯齿战术图标+VCE直连+联机权威击杀与护甲格挡同步)
end
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/WearableContainerPatch.lua")--穿着态容器物品绘制(客户端)（未完成）
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/TwoHandGripSwitch.lua")--双持切换(暂时用不到)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/DeathEquipmentRecycling.lua")--死亡装备回收(暂时用不到)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/TruePercentDamage.lua")--致命爆头无视虚血（有character性能问题）(暂时用不到)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/HumanAiIgnoreEnemyAi.lua")--使IgnoredByEnemyAI对人类敌人ai生效(暂时用不到)
--dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/ImmuneToImpact.lua")--冲击力修改(暂时用不到)
--桃子科技