-- Moved to C#: SharedProject/SharedSource/NoInjuryShaking/ (NoInjuryShakingPatch).
-- The buff list is now the deep_noarmshaking/deep_nolegdeceleration attributes on the affliction XML elements.
-- Kept as a fallback reference; do not execute twice.
do return end

-- 止痛药/冷静buff: 免疫受伤瞄准抖动与移动惩罚
-- 双端运行: GetAimWobble 客户端控制本地瞄准抖动(服务端影响bot瞄准),
--           CalculateMovementPenalty 服务端权威移动速度(客户端本地模拟同步)
--
-- 性能说明:
--   两个补丁均挂在逐帧热路径上(GetAimWobble 每帧1次/持物角色,
--   CalculateMovementPenalty 每帧2~8次/移动角色), 无缓存时每秒触发数千次,
--   每次 2~6 次 Lua-C# 跨界查询 + GetSavedStatValue 的 LINQ 临时分配。
--   buff 增减是低频事件, 因此按角色做 0.5s TTL 缓存:
--   每角色每 0.5s 才真正查询一次(2次affliction扫描+1次天赋统计),
--   命中缓存时仅一次表读取, 消耗削减约95%。
--   buff 移除后最多延迟 0.5s 生效(止痛药场景无感知)。
-- 依赖: HelperFunctions.lua 提供的全局 AfflictionHelper (加载顺序在 init.lua 保证)

local AH = AfflictionHelper

-- 两个补丁的buff列表当前完全一致, 合并为一份配置(一次扫描同时服务两个补丁)
local BUFF_IDS = { "deep_calm_buff", "deep_contract_harsh_training_detect" }
local STABLE_SHOOTING_MARKER = Identifier("deep_stable_shooting")

local CACHE_TTL = 0.5
local PRUNE_INTERVAL = 30.0
local PRUNE_AGE = 60.0
local cache = {}
local lastPruneTime = 0
local currentTime = 0

-- nil角色/无生命组件角色的共享空状态(不写入缓存)
local EMPTY_STATE = { hasBuff = false, hasStable = false }

local function ComputeState(character, now)
    local hasBuff = false
    if character ~= nil and character.CharacterHealth ~= nil then
        for _, id in ipairs(BUFF_IDS) do
            if AH.GetAffStrength(character, id) > 0 then
                hasBuff = true
                break
            end
        end
    end

    local hasStable = false
    local info = character and character.Info
    if info ~= nil then
        hasStable = info:GetSavedStatValue(StatTypes.None, STABLE_SHOOTING_MARKER) > 0
    end

    return { expire = now + CACHE_TTL, hasBuff = hasBuff, hasStable = hasStable }
end

local function GetState(character)
    if character == nil then
        return EMPTY_STATE
    end

    local id = character.ID
    if id == nil then
        return ComputeState(character, currentTime)
    end

    local entry = cache[id]
    if entry ~= nil and currentTime < entry.expire then
        return entry
    end

    entry = ComputeState(character, currentTime)
    cache[id] = entry
    return entry
end

-- 每帧只取一次时间, 同时做低频缓存清理; 避免在逐帧热路径里反复跨边界取时间
Hook.Add("think", "NoInjuryShaking.Tick", function()
    currentTime = Timer.GetTime()
    if currentTime - lastPruneTime >= PRUNE_INTERVAL then
        lastPruneTime = currentTime
        local expireLimit = currentTime - PRUNE_AGE
        for id, entry in pairs(cache) do
            if entry.expire < expireLimit then
                cache[id] = nil
            end
        end
    end
end)

Hook.Patch("Barotrauma.AnimController", "GetAimWobble", function(instance, ptable)
    local state = GetState(instance.Character)
    if state.hasStable or state.hasBuff then
        ptable.PreventExecution = true
        return 0
    end
end, Hook.HookMethodType.Before)

Hook.Patch("Barotrauma.Character", "CalculateMovementPenalty", function(instance, ptable)
    if GetState(instance).hasBuff then
        ptable.PreventExecution = true
        return 0
    end
end, Hook.HookMethodType.Before)

-- 回合结束清空缓存, 避免跨巡回残留
Hook.Add("roundEnd", "NoInjuryShaking.ClearCache", function()
    cache = {}
end)
