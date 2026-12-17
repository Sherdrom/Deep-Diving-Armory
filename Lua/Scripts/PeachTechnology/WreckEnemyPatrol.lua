-- Moved to C#: SharedProject/SharedSource/WreckEnemyPatrol/ (WreckEnemyPatrolPatch).
-- Kept as a fallback reference; do not execute twice.
do return end

-- 残骸内敌对NPC的巡逻与索敌恢复
-- 背景: 原版 HumanAIController.Update 在潜艇为残骸(IsWreck)时跳过 ReportProblems,
--       且 AIObjectiveIdle.FindTargetHulls 排除残骸/废墟船体,
--       导致残骸内敌对人类NPC既不巡逻也不会看到玩家主动开火(仅受击后反击)。
-- 源码依据:
--   HumanAIController.cs L510-519 (ReportProblems 门禁)
--   AIObjectiveIdle.cs L486 (FindTargetHulls 排除 IsRuin/IsWreck 船体)
--   SubmarineInfo.cs L184 (IsWreck => Type == SubmarineType.Wreck, 表达式属性)
-- 方案:
--   A. think钩子(1秒, 对齐原版 reportProblemsInterval=1.0f)手动调用 ReportProblems,
--      恢复"发现入侵者立即交战+上报fightintruders目标"链路
--   B. FindTargetHulls 执行窗口内临时 spoof IsWreck=false,
--      使原版选房逻辑自行纳入残骸船体并按原版权重填充巡逻列表。
--      不直接写 targetHulls/hullWeights: MoonSharp 会把未注册的 List<T> 自动
--      转换为 Lua 表(1基索引), 无法访问 .Count 也无法写回 C# 字段
--      (同 SpinningBarrels.lua L128 的既有先例)
-- 作用域: 敌对人类(TeamID None)且身处残骸; 玩家船员与护航NPC不受影响

if not SERVER and Game.IsMultiplayer then return end

local HUMAN_AI = LuaUserData.RegisterType("Barotrauma.HumanAIController")
LuaUserData.MakeMethodAccessible(HUMAN_AI, "ReportProblems")

local TEAM_NONE = CharacterTeamType.None

local REPORT_INTERVAL = 1.0 -- 对齐原版 reportProblemsInterval
local lastReportTime = 0

local function IsWreckHostile(character)
    if character == nil or character.Removed or not character.IsHuman then
        return false
    end
    if character.TeamID ~= TEAM_NONE or character.IsOnPlayerTeam then
        return false
    end
    local sub = character.Submarine
    if sub == nil or sub.Info == nil or not sub.Info.IsWreck then
        return false
    end
    return true
end

-- Part A: 恢复残骸内敌对NPC的问题上报(发现入侵者立即交战/上报fightintruders目标)
Hook.Add("think", "WreckEnemyReportProblems", function()
    local now = Timer.GetTime()
    if now - lastReportTime < REPORT_INTERVAL then
        return
    end
    lastReportTime = now

    for _, character in pairs(Character.CharacterList) do
        if IsWreckHostile(character) and character.AIController ~= nil then
            character.AIController:ReportProblems()
        end
    end
end)

-- Part B: 恢复残骸内的Idle巡逻目标收集
-- 窗口标记仅在 FindTargetHulls 的 C# 执行期间为 true:
-- 该函数为同步调用且不会递归, After 补丁保证每次调用后必然复位
local BYPASS_WRECK_CHECK = false

-- 窗口期内所有 IsWreck 查询返回 false -> 原版 FindTargetHulls (L486) 不再排除残骸船体
-- 同期受影响的 IsSuitableSubmarine/连通性检查均不依赖 IsWreck, 行为不变
Hook.Patch("Barotrauma.SubmarineInfo", "get_IsWreck", function(instance, ptable)
    if BYPASS_WRECK_CHECK then
        ptable.PreventExecution = true
        return false
    end
end, Hook.HookMethodType.Before)

-- 仅对身处残骸的敌对NPC开启窗口
Hook.Patch("Barotrauma.AIObjectiveIdle", "FindTargetHulls", function(instance)
    if IsWreckHostile(instance.character) then
        BYPASS_WRECK_CHECK = true
    end
end, Hook.HookMethodType.Before)

Hook.Patch("Barotrauma.AIObjectiveIdle", "FindTargetHulls", function()
    BYPASS_WRECK_CHECK = false
end, Hook.HookMethodType.After)
