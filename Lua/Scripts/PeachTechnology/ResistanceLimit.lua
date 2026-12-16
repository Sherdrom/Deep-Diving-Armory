-- 已由 C# 插件接管：SharedProject/SharedSource/ResistanceLimit/（ResistanceLimitPatch + ResistanceLimitRules）。
-- 配置已改为 XML：在 NPC set 的 <npc> 里写 <DeepResistanceLimit><DeepTargetAffliction deep_target="gunshotwound" deep_limitmax="0.8" /></DeepResistanceLimit>。
-- 下面硬编码的 ENEMY_JOB_IDS / RESISTANCE_OVERRIDES 仅作回退参考。
-- 保留此文件用于回退参考，禁止重复执行。
do return end

-- ============================================================
-- ResistanceLimit - Enemy job characters bypass affliction resistance
-- When a human with job deep_securityofficer_enemy or
-- deep_medicaldoctor_enemy attacks, the target's affliction
-- resistance is overridden.
--
-- CONFIG:
--   RESISTANCE_OVERRIDES = {
--       afflictionId = maxValue,    -- cap resistance at this value
--       afflictionType = maxValue,  -- affliction type also supported
--   }
--   Afflictions NOT listed in RESISTANCE_OVERRIDES remain unchanged
--   (original game resistance applies).
--   Example: gunshotwound = 0.5 means target's gunshotwound
--   resistance is capped at 0.5 when attacked by enemy jobs.
-- ============================================================

local ENEMY_JOB_IDS = {
    ["deep_securityofficer_enemy"] = true,
    ["deep_medicaldoctor_enemy"] = true,
}

-- ============================================================
-- Per-affliction resistance override values (max cap)
-- Keyed by affliction identifier or type (lowercase)
-- ============================================================

local RESISTANCE_OVERRIDES = {
     gunshotwound = 0.8,
    -- bleeding = 0.3,
    -- damage = 0.2,
}

local DEBUG = false

-- ============================================================
-- Attack depth counter (handles nested ApplyAttack calls)
-- ============================================================

local activeEnemyTargets = {}

-- ============================================================
-- Build lowercase lookup table for O(1) resistance override access
-- ============================================================

local resistanceOverrideLookup = {}
local overrideCount = 0

for key, maxVal in pairs(RESISTANCE_OVERRIDES) do
    if type(maxVal) == "number" and maxVal >= 0 then
        resistanceOverrideLookup[key:lower()] = maxVal
        overrideCount = overrideCount + 1
    end
end

local hasOverrides = overrideCount > 0

-- Per-AfflictionPrefab cap cache: 避免每次 GetResistance 都做 ToString/lower 分配
local overrideCapCache = {}

local function GetOverrideCap(prefab)
    local idValue = prefab.Identifier.Value
    local cached = overrideCapCache[idValue]
    if cached ~= nil then
        return cached or nil
    end

    local id = idValue:lower()
    local affType = prefab.AfflictionType.Value:lower()
    local capById = resistanceOverrideLookup[id]
    local capByType = resistanceOverrideLookup[affType]
    local cap = nil
    if capById or capByType then
        cap = capById
        if capByType and (not cap or capByType < cap) then
            cap = capByType
        end
    end

    overrideCapCache[idValue] = cap or false
    return cap
end

-- ============================================================
-- Helper: check if a character is a valid enemy-job attacker
-- ============================================================

local function IsEnemyJobAttacker(character)
    if character == nil then
        return false
    end
    if not character.IsHuman then
        return false
    end
    for jobId, _ in pairs(ENEMY_JOB_IDS) do
        if character:HasJob(jobId) then
            return true
        end
    end
    return false
end

-- ============================================================
-- Hook: Character.ApplyAttack Before
-- Detect enemy-job attackers and increment depth counter
-- ============================================================

Hook.Patch(
    "ResistanceLimit_ApplyAttack",
    "Barotrauma.Character",
    "ApplyAttack",
    {
        "Barotrauma.Character",
        "Microsoft.Xna.Framework.Vector2",
        "Barotrauma.Attack",
        "System.Single",
        "Microsoft.Xna.Framework.Vector2",
        "System.Boolean",
        "Barotrauma.Limb",
        "System.Single",
    },
    function(instance, ptable)
        local attacker = ptable["attacker"]
        if IsEnemyJobAttacker(attacker) then
            local targetId = instance.ID
            local entry = activeEnemyTargets[targetId]
            if entry ~= nil then
                entry.count = entry.count + 1
                entry.lastTime = Timer.GetTime()
            else
                activeEnemyTargets[targetId] = { count = 1, lastTime = Timer.GetTime() }
            end
            if DEBUG then
                print("[ResistanceLimit] enemy attack begin, target=" .. targetId
                    .. " count=" .. activeEnemyTargets[targetId].count
                    .. " attacker=" .. (attacker.Name or "?"))
            end
        end
    end,
    Hook.HookMethodType.Before
)

-- ============================================================
-- Hook: Character.ApplyAttack After
-- Decrement depth counter when attack completes
-- ============================================================

Hook.Patch(
    "ResistanceLimit_ApplyAttackAfter",
    "Barotrauma.Character",
    "ApplyAttack",
    {
        "Barotrauma.Character",
        "Microsoft.Xna.Framework.Vector2",
        "Barotrauma.Attack",
        "System.Single",
        "Microsoft.Xna.Framework.Vector2",
        "System.Boolean",
        "Barotrauma.Limb",
        "System.Single",
    },
    function(instance, ptable)
        local targetId = instance.ID
        local entry = activeEnemyTargets[targetId]
        if entry ~= nil then
            entry.count = entry.count - 1
            if entry.count <= 0 then
                activeEnemyTargets[targetId] = nil
            end
            if DEBUG then
                print("[ResistanceLimit] enemy attack end, target=" .. targetId)
            end
        end
    end,
    Hook.HookMethodType.After
)

-- ============================================================
-- Hook: CharacterHealth.GetResistance After
-- Override resistance when an enemy-job character is attacking.
-- If the affliction has a configured override, clamp to that max.
-- Otherwise, keep the original resistance unchanged.
-- ============================================================

Hook.Patch(
    "ResistanceLimit_GetResistance",
    "Barotrauma.CharacterHealth",
    "GetResistance",
    { "Barotrauma.AfflictionPrefab", "Barotrauma.LimbType" },
    function(instance, ptable)
        local character = instance.Character
        if character == nil then
            return
        end
        local entry = activeEnemyTargets[character.ID]
        if entry == nil or entry.count <= 0 then
            return
        end

        local value = ptable.ReturnValue
        if type(value) ~= "number" or value == 0 then
            return
        end

        local prefab = ptable["afflictionPrefab"]
        if not prefab then
            return
        end

        if not hasOverrides then
            return
        end

        local maxCap = GetOverrideCap(prefab)
        if not maxCap or value <= maxCap then
            return
        end

        if DEBUG then
            print("[ResistanceLimit] resistance override: " .. prefab.Identifier.Value
                .. " original=" .. tostring(value) .. " -> " .. maxCap)
        end

        return maxCap
    end,
    Hook.HookMethodType.After
)

-- ============================================================
-- Lifecycle hooks
-- ============================================================

Hook.Add("loaded", "ResistanceLimit.Loaded", function()
    if not DEBUG then return end
    local jobList = {}
    for jobId in pairs(ENEMY_JOB_IDS) do
        jobList[#jobList + 1] = jobId
    end
    print("[ResistanceLimit] loaded, enemy jobs: " .. table.concat(jobList, ", "))
    if hasOverrides then
        print("[ResistanceLimit] resistance overrides: " .. overrideCount .. " entries")
        for key, maxVal in pairs(resistanceOverrideLookup) do
            print("[ResistanceLimit]   " .. key .. " -> max " .. maxVal)
        end
    end
end)

Hook.Add("think", "ResistanceLimit.Watchdog", function()
    if next(activeEnemyTargets) == nil then
        return
    end
    local now = Timer.GetTime()
    for id, entry in pairs(activeEnemyTargets) do
        if now - entry.lastTime > 1.0 then
            activeEnemyTargets[id] = nil
        end
    end
end)

Hook.Add("roundStart", "ResistanceLimit.RoundStart", function()
    activeEnemyTargets = {}
    if not DEBUG then return end
    print("[ResistanceLimit] roundStart, active targets reset")
end)