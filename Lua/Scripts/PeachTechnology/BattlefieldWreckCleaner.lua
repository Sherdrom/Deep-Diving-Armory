-- Moved to C#: SharedProject/SharedSource/BattlefieldWreckCleaner/ (BattlefieldWreckCleanerPatch).
-- Kept as a fallback reference; do not execute twice.
do return end

-- 战场残骸清理: 兵戎相见系列任务的残骸不生成尸体与敌人
--
-- 原版机制 (源码依据):
--   尸体: Level.SpawnCorpses (Level.cs L5336) 按残骸遍历, 在 SpawnType.Corpse/Human
--         舱点生成人类尸体并击杀, 按 HuskProbability 概率变为装死husk
--         (TurnIntoHusk(playDead:true), L5406-5410, 会复活攻击 = 敌人来源之一)
--         该方法仅遍历残骸 (L5340), 不涉及哨站/主潜艇; 战场关卡中 Wrecks
--         只含任务残骸本体, 整体抑制即精确对应战场残骸
--   敌人: 残骸含 thalamus 物品且概率触发时 CreateWreckAI (Level.cs L4260-L4271)
--         生成脑体/操控炮塔/生成怪物; WreckAI.Create 返回 null 时原版自动
--         DisableWreckAI 移除 thalamus 物品 (L4262-L4271), 本脚本借用该路径
--   链路: 尸体被击杀会触发 CorpseRemover.lua 的 character.death 钩子转化为
--         遗物袋, 因此必须从源头抑制生成, 而非生成后移除
-- 作用域: 当前地点已选任务含受控任务 ID 时生效。战场残骸任务为
--         campaignonly 的 SalvageWreck, 选中即由其 wreckTags 决定本轮残骸,
--         受控任务已选 <=> 本轮残骸为战场残骸; 其他残骸任务零影响
-- 判定源: Campaign.Map.CurrentLocation.SelectedMissions (AvoidMissionConflicts.lua
--         同款路径), 关卡生成前即确定, 时序先于 WreckAI.Create 与 SpawnCorpses
-- 多人: SpawnCorpses 仅服务端执行 (客户端 L5338 早退), 抑制发生在生成之前,
--       无实体需要同步, 多人天然一致
-- LuaCs 注意事项 (本项目实测):
--   会话入口为 Game.GameSession (GameMain 在服务端上下文为 nil)
--   HashSet<Identifier> 无法 pairs/Contains, 故不读 MissionTags, 改按任务 ID 判定

if not SERVER and Game.IsMultiplayer then return end

local WATCHED_MISSIONS = {
    deep_meet_on_the_battleground_separatists = true,
    deep_meet_on_the_battleground_coalition = true,
}

-- 受控任务是否已选/进行中
local function IsWatchedMissionSelected()
    local session = Game.GameSession
    if session == nil then return false end
    local campaign = session.Campaign
    if campaign == nil then return false end
    local map = campaign.Map
    if map == nil then return false end
    local location = map.CurrentLocation
    if location == nil or location.SelectedMissions == nil then return false end

    for mission in location.SelectedMissions do
        if mission ~= nil and mission.Prefab ~= nil and mission.Prefab.Identifier ~= nil then
            if WATCHED_MISSIONS[string.lower(mission.Prefab.Identifier.Value)] then
                return true
            end
        end
    end
    return false
end

-- 1) 抑制残骸核心: Create 返回 null -> 原版 DisableWreckAI 自动移除 thalamus 物品
--    (static 方法, 兼容 LuaCs 仅传 ptable 的调用形态)
Hook.Patch("Barotrauma.WreckAI", "Create", function(instance, ptable)
    if type(instance) == "table" then
        ptable = instance
    end
    if IsWatchedMissionSelected() then
        ptable.PreventExecution = true
        return nil
    end
end, Hook.HookMethodType.Before)

-- 2) 抑制尸体(含装死husk): 受控任务激活时整体跳过 SpawnCorpses
--    该方法只遍历残骸生成尸体, 战场关卡 Wrecks 仅含任务残骸, 抑制即精确生效;
--    必须从源头抑制: 生成后移除会触发 CorpseRemover 的遗物袋转化, 且husk
--    装死者不是 IsDead 无法按死亡状态过滤
Hook.Patch("Barotrauma.Level", "SpawnCorpses", function(instance, ptable)
    if IsWatchedMissionSelected() then
        ptable.PreventExecution = true
    end
end, Hook.HookMethodType.Before)
