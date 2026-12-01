-- =====================================================================
-- 避免任务冲突 (Avoid Mission Conflicts) - 桃子科技
--
-- 功能:
--   将任务划分为互斥组: 每个组内只能选中一个任务。当检测到某个组内
--   出现两个及以上已选任务时, 判定为冲突, 自动取消该组内全部已选任务
--   (含后选的任务), 由玩家重新决定选择; 被取消的任务仍保留在该地点的
--   可选列表中。
--
-- 触发机制:
--   Hook.Patch 挂在 Barotrauma.Map.SelectMission 的 After 阶段
--   (Map.cs L1312, 战役界面任务选择的统一入口, 单人与多人共用)。
--   postfix 中读取的是选择完成后的最终已选集合, 天然覆盖"同一次操作
--   同时勾选组内多个任务"的顺序问题。
--
-- 取消语义:
--   仅调用 Location.DeselectMission (Location.cs L952, 公开方法) 移除
--   已选状态; 任务仍在 Location.AvailableMissions 中可见。不处理已
--   激活进行中的任务。
--
-- 多人同步:
--   仅权威端执行 (单人进程或多人服务器), 多人客户端上下文直接退出。
--   服务器端取消已选状态后调用 MultiPlayerCampaign 的
--   IncrementLastUpdateIdForFlag(MapAndMissions) 触发地图与任务数据
--   的增量广播 (原版同款机制, Mission.cs L715 / Location.cs L1753),
--   所有客户端地图界面随即刷新。
--
-- 配置:
--   修改下方 MissionGroups 即可, 无需改动其余代码。
--   可填 DDA 自身任务 (Missions/Missions.xml) 或其他内容包的任务 identifier。
-- =====================================================================

-- 多人客户端上下文不做任何处理 (权威端: 单人 CLIENT 或多人 SERVER)
if not SERVER and Game.IsMultiplayer then return end

local MOD_ID = "AvoidMissionConflicts"
local DEBUG = false

-- ==================== 配置 ====================
-- MissionGroups: 互斥任务组, 组名 -> 组内任务 identifier 列表
-- 组内任意任务被选中后, 该组其余任务再被选中即触发冲突,
-- 冲突时取消该组内全部已选任务
-- 示例:
--   ["委托互斥组1"] = { "mission_a", "mission_b", "mission_c" },
local MissionGroups = {
    ["信标互斥组"] = { "deep_clear_husk_beacon", "deep_beacon_fight_pirate_normal", "deep_beacon_fight_pirate_hard" },
}

-- 组索引: 任务 identifier -> 所属组名列表 (同一任务可属于多个组)
-- 统一小写, 与游戏 Identifier 的不区分大小写语义一致
local GroupIndex = {}
for groupName, members in pairs(MissionGroups) do
    for _, missionId in ipairs(members) do
        if missionId ~= nil then
            local key = string.lower(missionId)
            GroupIndex[key] = GroupIndex[key] or {}
            GroupIndex[key][#GroupIndex[key] + 1] = string.lower(groupName)
        end
    end
end

-- MultiPlayerCampaign.NetFlags.MapAndMissions (MultiPlayerCampaign.cs L18, 0x2)
-- LuaCs 枚举参数接受数值, 语义与原版 IncrementLastUpdateIdForFlag 调用一致
local NET_FLAG_MAP_AND_MISSIONS = 2

-- ==================== 工具 ====================

local function DebugLog(message)
    if DEBUG then
        print(string.format("[%s] %s", MOD_ID, message))
    end
end

-- 通知: SERVER 上下文走服务器聊天广播;
-- 单人 CLIENT 上下文没有 Game.SendMessage (#if SERVER 专有, LuaGame.cs L532),
-- 走本地聊天框 (地图界面下 ChatBox 可能为空, 需判空)
local function Notify(text)
    if SERVER then
        Game.SendMessage(text, ChatMessageType.Server)
    elseif Game.ChatBox ~= nil then
        Game.ChatBox.AddMessage(ChatMessage.Create("", text, ChatMessageType.Server, nil))
    end
end

-- 取任务预制体 identifier 字符串 (Mission.Prefab.Identifier.Value)
local function GetMissionIdentifier(mission)
    if mission == nil or mission.Prefab == nil then
        return nil
    end
    local identifier = mission.Prefab.Identifier
    if identifier == nil then
        return nil
    end
    return string.lower(identifier.Value)
end

-- 取任务显示名 (MissionPrefab.Name 为 LocalizedString, .Value 为当前语言翻译,
-- MissionPrefab.cs L90)
local function GetMissionDisplayName(mission)
    if mission == nil or mission.Prefab == nil then
        return nil
    end
    local name = mission.Prefab.Name
    if name == nil then
        return nil
    end
    return name.Value
end

-- ==================== 核心逻辑 ====================

-- 检查当前地点已选任务, 取消所有发生互斥冲突的组内全部已选任务
local function CancelConflictingMissions()
    -- 经 LuaGame 访问会话 (Game.GameSession, TyphoonCall.lua L74 同款);
    -- GameMain 非内置全局, SERVER 上下文中为 nil
    local session = Game.GameSession
    if session == nil then return end

    local campaign = session.Campaign
    if campaign == nil then return end

    local map = campaign.Map
    if map == nil then return end

    local location = map.CurrentLocation
    if location == nil then return end

    -- 快照已选集合, 避免遍历过程中 DeselectMission 修改底层列表
    local selected = {}
    for mission in location.SelectedMissions do
        selected[#selected + 1] = mission
    end

    -- 按组聚合已选任务: groupName -> 该组内已选任务数组
    local selectedPerGroup = {}
    for i = 1, #selected do
        local missionId = GetMissionIdentifier(selected[i])
        local groups = missionId and GroupIndex[missionId] or nil
        if groups ~= nil then
            for _, groupName in ipairs(groups) do
                local bucket = selectedPerGroup[groupName]
                if bucket == nil then
                    bucket = {}
                    selectedPerGroup[groupName] = bucket
                end
                bucket[#bucket + 1] = selected[i]
            end
        end
    end

    -- 组内已选数量 >= 2 即冲突, 取消该组内全部已选任务
    local notices = {}
    local hasConflict = false
    for groupName, bucket in pairs(selectedPerGroup) do
        if #bucket >= 2 then
            hasConflict = true
            local cancelledNames = {}
            for _, mission in ipairs(bucket) do
                location.DeselectMission(mission)
                cancelledNames[#cancelledNames + 1] =
                    GetMissionDisplayName(mission) or GetMissionIdentifier(mission) or "?"
            end
            notices[#notices + 1] = string.format(
                "组[%s]只能选一个任务, 已取消: %s",
                groupName, table.concat(cancelledNames, ", "))
            DebugLog(string.format(
                "group conflict [%s]: cancelled %d selected missions",
                groupName, #bucket))
        end
    end

    if not hasConflict then return end

    -- 多人: 通知服务器增量广播地图与任务状态, 客户端地图界面随即刷新
    if Game.IsMultiplayer and campaign.IncrementLastUpdateIdForFlag ~= nil then
        campaign.IncrementLastUpdateIdForFlag(NET_FLAG_MAP_AND_MISSIONS)
    end

    Notify("任务冲突: " .. table.concat(notices, "; "))
end

-- ==================== 钩子注册 ====================

Hook.Patch("Barotrauma.Map", "SelectMission",
    function(instance, ptable)
        CancelConflictingMissions()
    end,
    Hook.HookMethodType.After)

DebugLog("loaded")
