-- Moved to C#: SharedProject/SharedSource/BlockOutpostClaim/ (BlockOutpostClaimPatch).
-- Kept as a fallback reference; do not execute twice.
do return end

-- =====================================================================
-- 禁止占领指定前哨 (Block Outpost Claim) - 桃子科技
--
-- 功能:
--   deep_outpost_fight(交战区)与 deep_mobile_city_typhoon(移动城市)地点
--   禁止 Home & Harbor DLC 的占领提示(占为己有/让给联合体/让给分离派);
--   任务完成后的地点类型转换(Missions.xml 的 LocationTypeChange)不受影响。
--
-- 实现原理:
--   DLC 触发占领提示的全部路径(任务目标完成 / NPC击杀过多 / 回合开始
--   低人口)最终都调用 EventManager.TryTriggerEvent, 以 outpostclaimable
--   或 outpostconquered 事件标签触发对话事件(已用 Cecil 反汇编安装版
--   HomeAndHarborClient.dll 确认调用链)。
--   DLC 程序集被 LuaCs 沙盒禁止 Hook.Patch, 故 patch 主程序集统一入口
--   Barotrauma.EventManager.TryTriggerEvent(安装版 1.15.34.1 仅一个重载,
--   参数 eventIdentifier/eventTag/callingContentPackage), 前缀检查事件
--   标签与当前回合起始地点类型, 命中禁止集合则跳过原方法: 事件不入队,
--   不触发对话, 不产生网络广播。
--
-- 拦截条件:
--   事件标签为 outpostclaimable / outpostconquered, 且
--   Level.Loaded.StartLocation.Type 位于 BLOCKED_LOCATION_TYPES 集合。
--
-- 配合(纯 XML, 见 map/LocationTypes.xml):
--   上述地点类型均已设 AllowClaimingWhenPopulationLow="false", DLC 在
--   代码内部即拦掉人口过低/废弃两条触发路径, 与本拦截互为双保险。
--
-- 多人同步:
--   事件由服务器权威触发并入队, 服务器不入队则事件不会同步给任何客户端;
--   多人客户端上下文不加载本脚本, 单机(CLIENT 上下文)正常生效。
--
-- 兼容性:
--   EventManager 属主程序集, 无 DLC 环境同样存在且沙盒允许 Hook;
--   Identifier 读取用 .Value(代码库已验证方式, AvoidMissionConflicts.lua)。
-- =====================================================================

-- 多人客户端上下文不加载 (权威端: 单人 CLIENT 或多人 SERVER)
if not SERVER and Game.IsMultiplayer then return end

local MOD_ID = "BlockOutpostClaim"
-- 调试开关: false 关闭日志
local DEBUG = false

-- 禁止触发占领提示的地点类型集合
local BLOCKED_LOCATION_TYPES = {
    deep_outpost_fight = true,
    deep_mobile_city_typhoon = true,
}

-- DLC 占领对话事件的标签 (OutpostDwellerManager.cs L277 / L368)
local BLOCKED_EVENT_TAGS = {
    outpostclaimable = true,
    outpostconquered = true,
}

local DebugLog = AfflictionHelper.CreateDebugLogger(MOD_ID, function() return DEBUG end)

-- 读取 Barotrauma.Identifier 的字符串值
-- .Value 是代码库已验证的读取方式(AvoidMissionConflicts.lua L94);
-- tostring 在部分 MoonSharp 包装下可能返回类型名而非值, 仅作回退
local function GetIdentifierString(value)
    if value == nil then return nil end
    local fieldValue = value.Value
    if fieldValue ~= nil then
        return string.lower(tostring(fieldValue))
    end
    return string.lower(tostring(value))
end

-- 当前回合起始地点是否在禁止占领集合
local function GetStartLocationTypeName()
    local level = Level.Loaded
    if level == nil or level.StartLocation == nil then return nil end
    local locationType = level.StartLocation.Type
    if locationType == nil then return nil end
    return GetIdentifierString(locationType.Identifier)
end

-- 前缀拦截: 命中禁止集合时置 PreventExecution 跳过原方法, 事件不入队
-- (LuaCs 跳过原方法的约定是 ptable.PreventExecution = true,
-- BattlefieldWreckCleaner.lua L60 已验证写法, return false 无效);
-- 其余事件照常触发。TryTriggerEvent 仅在离散事件点调用, 非逐帧热路径。
Hook.Patch("Barotrauma.EventManager", "TryTriggerEvent",
    function(instance, ptable)
        local tagStr = GetIdentifierString(ptable["eventTag"])
        if tagStr == nil then return end
        if not BLOCKED_EVENT_TAGS[tagStr] then return end

        local typeName = GetStartLocationTypeName()
        if typeName ~= nil and BLOCKED_LOCATION_TYPES[typeName] then
            DebugLog("blocked claim event '" .. tagStr .. "' at " .. typeName)
            ptable.PreventExecution = true
            return
        end
        DebugLog("claim event '" .. tagStr .. "' allowed at " .. tostring(typeName))
    end,
    Hook.HookMethodType.Before)

DebugLog("loaded")
