-- 整合脚本：伤害衰减 + 深潜枪水中检测 + 对巨兽衰减

-- Moved to C#: SharedProject/SharedSource/DamageFallOff (DamageFallOffPatch + DamageFallOffRules).
-- Which round falls off is now declared by the ammo item with a <DeepDamageFallOffAll> element;
-- the deep_condition_100 gun tag and the deepgun_inwater_detect_chip marker are no longer read.
-- Kept as a fallback reference; do not execute twice.
do return end

-- ==================== 配置 ====================

-- 距离衰减配置
local cfg = {
    enabled = true,
    showInConsole = false,
    debugMode = false,
    damageFalloffEnabled = true,
}

-- 深潜枪通用配置
local DEEP_GUN_TAG = "deep_condition_100"
local DEEP_GUN_IN_WATER_MULTIPLIER = 0.5
local DEEP_GUN_LEVIATHAN_MULTIPLIER = 0.1
local DEEP_GUN_LEVIATHAN_MASS_THRESHOLD = 3000
local IN_WATER_CHIP_MARKER = Identifier("deepgun_inwater_detect_chip")
local DEEP_GUN_CACHE_TTL = 0.5
local deepGunCache = {}

local function hasDeepGunEquipped(character)
    if character == nil or character.Inventory == nil then return false end
    return character.HasEquippedItem(DEEP_GUN_TAG)
end

local function hasDeepGunEquippedCached(character)
    if character == nil or character.Inventory == nil then return false end
    local characterId = character.ID
    if characterId == nil then
        return hasDeepGunEquipped(character)
    end

    local now = Timer.GetTime()
    local cached = deepGunCache[characterId]
    if cached ~= nil and now < cached.expire then
        return cached.value
    end

    local value = hasDeepGunEquipped(character) and true or false
    deepGunCache[characterId] = {
        value = value,
        expire = now + DEEP_GUN_CACHE_TTL,
    }
    return value
end

-- ==================== 距离衰减 ====================

local falloffProfiles = {
    ["deep_damage_fall_off_600_1200_detect"] = {
        marker = Identifier("deep_damage_fall_off_600_1200_detect"),
        falloffStartDistance = 600,
        falloffEndDistance = 1200,
        minDamageMultiplier = 0.05
    },
    ["deep_damage_fall_off_1500_2300_detect"] = {
        marker = Identifier("deep_damage_fall_off_1500_2300_detect"),
        falloffStartDistance = 1500,
        falloffEndDistance = 2300,
        minDamageMultiplier = 0.05
    },
}

local pendingFalloff = {}
local RANGED_THRESHOLD = 150
local FALLOFF_CACHE_TTL = 0.5
local falloffCache = {}

-- 虚拟弹匣的当前弹种上下文：弹鼓可混装霰弹/独头弹，不能靠弹鼓上的静态标记判断。
-- ApplyAttack 时读取 VCE 虚拟弹丸对应弹匣的当前顶部弹种，damageLimb 时按实际弹种决定是否衰减。
local SHOTGUN_FALLOFF_NAME = "deep_damage_fall_off_600_1200_detect"
local SHOTGUN_FALLOFF_PROFILE = falloffProfiles[SHOTGUN_FALLOFF_NAME]
local VIRTUAL_PROJECTILE_ID = "VCE_VirtualizedProjectile"
local LOADED_AMMO_PROPERTY = Identifier("LoadedAmmoIdentifiersArray")
local VIRTUAL_AMMO_CONTEXT_TTL = 0.5
local pendingVirtualShotgunAmmo = {}

local function classifyShotgunAmmo(ammoId)
    if ammoId == nil or ammoId == "" then return nil, nil end
    -- 独头弹不衰减；霰弹(含原版 shotgunshell)使用 600-1200 衰减。
    if string.sub(ammoId, 1, 13) == "deep_12slug_" then
        return false, ammoId
    end
    if string.sub(ammoId, 1, 13) == "deep_12shell_" or ammoId == "shotgunshell" then
        return SHOTGUN_FALLOFF_PROFILE, ammoId
    end
    return nil, nil
end

local function resolveVirtualShotgunAmmo(sourceItem)
    if sourceItem == nil or sourceItem.Removed then return nil, nil end
    local prefab = sourceItem.Prefab
    if prefab == nil then return nil, nil end

    local prefabId = prefab.Identifier.Value
    if prefabId == nil then return nil, nil end

    -- BOSG 等实体弹药直接读弹药物品标识，不依赖会随装填/发射变化的 talent marker。
    if prefabId ~= VIRTUAL_PROJECTILE_ID then
        return classifyShotgunAmmo(prefabId)
    end

    local inventory = sourceItem.ParentInventory
    local magazine = inventory and inventory.Container
    if magazine == nil then return nil, nil end

    -- VCE 的 TopIdentifier 未暴露给 MoonSharp，改读可序列化数组。
    -- LoadedAmmoIdentifiersArray 是栈反转后的顺序，数组最后一项就是当前顶部弹。
    local serializable = magazine.SerializableProperties
    local property = serializable and serializable[LOADED_AMMO_PROPERTY]
    if property == nil then return nil, nil end
    local values = property:GetValue(magazine)
    if values == nil or values == false then return nil, nil end

    -- CLR 数组在当前环境不能可靠地按下标访问，改用 for-in 枚举。
    -- 枚举顺序与数组存储顺序一致，数组最后一项就是当前顶部弹。
    local topIdentifier
    for id in values do
        topIdentifier = id
    end
    if topIdentifier == nil then return nil, nil end

    local ammoId = topIdentifier.Value
    if ammoId == nil or ammoId == "" then ammoId = tostring(topIdentifier) end
    return classifyShotgunAmmo(ammoId)
end

local function captureVirtualShotgunAmmo(instance, ptable)
    local targetId = instance and instance.ID
    if targetId == nil then return end

    local attack = ptable["attack"]
    local sourceItem = attack and attack.SourceItem
    local profile, ammoId = resolveVirtualShotgunAmmo(sourceItem)
    if profile == nil then return end

    pendingVirtualShotgunAmmo[targetId] = {
        profile = profile,
        ammoId = ammoId,
        expire = Timer.GetTime() + VIRTUAL_AMMO_CONTEXT_TTL,
    }
end

Hook.Patch("DamageFallOffAll_CaptureVirtualShotgunAmmo", "Barotrauma.Character", "ApplyAttack",
    captureVirtualShotgunAmmo, Hook.HookMethodType.Before)

Hook.Patch("DamageFallOffAll_ClearVirtualShotgunAmmo", "Barotrauma.Character", "ApplyAttack",
function(instance)
    local targetId = instance and instance.ID
    if targetId ~= nil then pendingVirtualShotgunAmmo[targetId] = nil end
end, Hook.HookMethodType.After)

local function debugPrint(...)
    if not cfg.debugMode then return end
    print("[DistanceCalculator]", ...)
end

local function calcDistance(pos1, pos2)
    if pos1 == nil or pos2 == nil then return 0 end
    local dx = pos1.X - pos2.X
    local dy = pos1.Y - pos2.Y
    return math.sqrt(dx * dx + dy * dy)
end

local function calcFalloffMultiplier(distance, profile)
    if not cfg.damageFalloffEnabled then return 1.0 end
    if distance <= profile.falloffStartDistance then return 1.0 end
    if distance >= profile.falloffEndDistance then return profile.minDamageMultiplier end

    local falloffRange = profile.falloffEndDistance - profile.falloffStartDistance
    local currentFalloff = distance - profile.falloffStartDistance
    local falloffRatio = currentFalloff / falloffRange
    return 1.0 - (falloffRatio * (1.0 - profile.minDamageMultiplier))
end

local function detectFalloff(attacker)
    if attacker == nil or attacker.Info == nil then return nil, nil end

    local attackerId = attacker.ID
    if attackerId == nil then
        for affName, profile in pairs(falloffProfiles) do
            if attacker.Info:GetSavedStatValue(StatTypes.None, profile.marker) > 0 then
                debugPrint("Match:", affName)
                return affName, profile
            end
        end
        return nil, nil
    end

    local now = Timer.GetTime()
    local cached = falloffCache[attackerId]
    if cached ~= nil and now < cached.expire then
        if cached.name then
            return cached.name, cached.profile
        end
        return nil, nil
    end

    for affName, profile in pairs(falloffProfiles) do
        if attacker.Info:GetSavedStatValue(StatTypes.None, profile.marker) > 0 then
            debugPrint("Match:", affName)
            falloffCache[attackerId] = {
                name = affName,
                profile = profile,
                expire = now + FALLOFF_CACHE_TTL,
            }
            return affName, profile
        end
    end

    falloffCache[attackerId] = {
        name = false,
        profile = false,
        expire = now + FALLOFF_CACHE_TTL,
    }

    if cfg.debugMode then
        local names = {}
        for name, _ in pairs(falloffProfiles) do
            names[#names + 1] = tostring(name)
        end
        debugPrint("No match. Checked: " .. table.concat(names, ", "))
    end

    return nil, nil
end

local function getAllAffsDebug(attacker)
    if attacker == nil or attacker.Info == nil then return "" end

    local parts = {}
    for affName, profile in pairs(falloffProfiles) do
        if attacker.Info:GetSavedStatValue(StatTypes.None, profile.marker) > 0 then
            parts[#parts + 1] = tostring(affName) .. "=active"
        else
            parts[#parts + 1] = tostring(affName) .. "=none"
        end
    end
    return table.concat(parts, " | ")
end

-- 距离衰减：记录伤害倍率
Hook.Add("character.damageLimb", "DamageFallOffAll.OnDamageLimb",
function(character, worldPosition, hitLimb, afflictions, stun, playSound, attackImpulse, attacker, damageMultiplier, allowStacking, penetration, shouldImplode)
    if not cfg.enabled then return nil end
    if not cfg.damageFalloffEnabled and not cfg.showInConsole and not cfg.debugMode then return nil end
    if attacker == nil or attacker.Removed then return nil end
    if character == nil or character.Removed then return nil end

    local targetId = character.ID
    local ammoContext = targetId ~= nil and pendingVirtualShotgunAmmo[targetId] or nil
    local matchedName, matchedProfile
    if ammoContext ~= nil and Timer.GetTime() <= ammoContext.expire then
        matchedName = ammoContext.ammoId
        matchedProfile = ammoContext.profile
    else
        matchedName, matchedProfile = detectFalloff(attacker)
    end
    local hasBurn = (matchedProfile ~= nil and matchedProfile ~= false)
    if not hasBurn and not cfg.showInConsole then return nil end

    local attackerPos = attacker.WorldPosition
    if attackerPos == nil then return nil end

    local targetPos = character.WorldPosition
    if targetPos == nil then return nil end

    local distanceCm = calcDistance(attackerPos, targetPos)
    local isRanged = distanceCm > RANGED_THRESHOLD

    if cfg.showInConsole then
        local attackerName = tostring(attacker.Name or "?")
        local targetName = character and tostring(character.Name or "?") or "?"
        local msg = string.format("[dist] %s(%.0f,%.0f)->%s(%.0f,%.0f) | %.0fcm | %s",
            attackerName, attackerPos.X, attackerPos.Y,
            targetName, targetPos.X, targetPos.Y,
            distanceCm, isRanged and "ranged" or "melee")

        if hasBurn then
            msg = msg .. string.format(" | %s [%.0f-%.0fcm min%.0f%%]",
                tostring(matchedName),
                matchedProfile.falloffStartDistance,
                matchedProfile.falloffEndDistance,
                matchedProfile.minDamageMultiplier * 100)

            if isRanged then
                local fm = calcFalloffMultiplier(distanceCm, matchedProfile)
                if fm < 1.0 then
                    msg = msg .. string.format(" | dmg:%.0f%%", fm * 100)
                end
            end
        else
            local affs = getAllAffsDebug(attacker)
            if affs ~= "" then
                msg = msg .. " | " .. affs
            end
            if ammoContext ~= nil and matchedName ~= nil then
                msg = msg .. " | ammo:" .. tostring(matchedName) .. " (no falloff)"
            end
        end
        if not hasBurn then
            msg = msg .. " | no falloff"
        end
        print(msg)
    end

    local falloffMultiplier = 1.0
    if isRanged and hasBurn then
        falloffMultiplier = calcFalloffMultiplier(distanceCm, matchedProfile)
    end

    if falloffMultiplier < 1.0 then
        local charId = character.ID
        if charId == nil then return nil end
        pendingFalloff[charId] = {
            multiplier = falloffMultiplier,
            time = os.time()
        }
        if cfg.debugMode then
            debugPrint(string.format("Stored falloff: %s, multiplier=%.2f", charId, falloffMultiplier))
        end
    end
end)

-- 距离衰减：应用伤害倍率
Hook.Patch("Barotrauma.CharacterHealth", "ApplyDamage",
function(instance, ptable)
    if not cfg.enabled or not cfg.damageFalloffEnabled then return end

    local character = instance.Character
    if character == nil then return end

    local charId = character.ID
    if charId == nil then return end
    local data = pendingFalloff[charId]
    if data == nil then return end

    local attackResult = ptable["attackResult"]
    if attackResult == nil then return end

    local afflictions = attackResult.Afflictions
    if afflictions == nil then return end

    if os.time() - data.time > 5 then
        pendingFalloff[charId] = nil
        return
    end

    local multiplier = data.multiplier
    for _, affliction in ipairs(afflictions) do
        if affliction ~= nil then
            affliction.Strength = affliction.Strength * multiplier
        end
    end

    if cfg.debugMode then
        debugPrint(string.format("Applied falloff: %s, multiplier=%.2f", charId, multiplier))
    end
    pendingFalloff[charId] = nil
end, Hook.HookMethodType.Before)

-- 距离衰减：定时清理过期数据
local cleanupCounter = 0
Hook.Add("think", "DamageFallOffAll.Cleanup", function()
    cleanupCounter = cleanupCounter + 1
    if cleanupCounter < 60 then return end
    cleanupCounter = 0

    if not next(pendingFalloff) and not next(pendingVirtualShotgunAmmo) then return end

    local now = os.time()
    local expired = {}
    for id, data in pairs(pendingFalloff) do
        if now - data.time > 10 then
            expired[#expired + 1] = id
        end
    end
    for _, id in ipairs(expired) do
        pendingFalloff[id] = nil
    end

    if next(pendingVirtualShotgunAmmo) then
        local nowSeconds = Timer.GetTime()
        local expiredAmmo = {}
        for id, data in pairs(pendingVirtualShotgunAmmo) do
            if nowSeconds > data.expire then
                expiredAmmo[#expiredAmmo + 1] = id
            end
        end
        for _, id in ipairs(expiredAmmo) do
            pendingVirtualShotgunAmmo[id] = nil
        end
    end
end)

-- ==================== 深海枪：水中/巨兽衰减 ====================

Hook.Add("character.applyDamage", "DamageFallOffAll.DeepGunModifiers",
function(characterHealth, attackResult, hitLimb, allowStacking)
    local targetCharacter = characterHealth.Character
    if targetCharacter == nil or targetCharacter.Removed then return end

    local attacker = targetCharacter.LastAttacker
    if attacker == nil or attacker.Removed then return end

    if not hasDeepGunEquippedCached(attacker) then return end

    local inWater = attacker.InWater or targetCharacter.InWater
    if inWater and attacker.Info and attacker.Info:GetSavedStatValue(StatTypes.None, IN_WATER_CHIP_MARKER) > 0 then
        inWater = false
    end
    local isLeviathan = attacker.IsHuman and targetCharacter.Mass >= DEEP_GUN_LEVIATHAN_MASS_THRESHOLD
    if not inWater and not isLeviathan then return end

    local afflictions = attackResult.Afflictions
    if afflictions == nil then return end

    if inWater then
        for _, a in ipairs(afflictions) do
            if a ~= nil then
                a.Strength = a.Strength * DEEP_GUN_IN_WATER_MULTIPLIER
            end
        end
    end
    if isLeviathan then
        for _, a in ipairs(afflictions) do
            if a ~= nil then
                a.Strength = a.Strength * DEEP_GUN_LEVIATHAN_MULTIPLIER
            end
        end
    end
end)

Hook.Add("roundEnd", "DamageFallOffAll.ResetCaches", function()
    falloffCache = {}
    deepGunCache = {}
    pendingFalloff = {}
    pendingVirtualShotgunAmmo = {}
end)

-- ==================== 聊天命令 ====================
Hook.Add("chatMessage", "DamageFallOffAll.Commands", function(message, client)
    if not message:startsWith("/distance") then return end

    local args = {}
    for arg in message:gmatch("%S+") do
        args[#args + 1] = arg
    end

    if #args < 2 then
        return true, "Usage: /distance [on|off|status|console|falloff|falloffon|falloffoff|profiles|setstart|setend|setmin]"
    end

    local cmd = args[2]:lower()

    if cmd == "on" then
        cfg.enabled = true
        return true, "Enabled"
    elseif cmd == "off" then
        cfg.enabled = false
        return true, "Disabled"
    elseif cmd == "debug" then
        cfg.debugMode = not cfg.debugMode
        cfg.showInConsole = cfg.debugMode
        return true, string.format("Debug: %s (console: %s)",
            cfg.debugMode and "on" or "off", cfg.showInConsole and "on" or "off")
    elseif cmd == "status" then
        local count = 0
        for _ in pairs(falloffProfiles) do count = count + 1 end
        local status = string.format("Enabled: %s | Console: %s | Falloff: %s | Profiles: %d",
            cfg.enabled and "yes" or "no",
            cfg.showInConsole and "yes" or "no",
            cfg.damageFalloffEnabled and "yes" or "no", count)
        local profileList = ""
        for name, profile in pairs(falloffProfiles) do
            profileList = profileList .. string.format("\n  %s [%.0f-%.0fcm, min%.0f%%]",
                tostring(name), profile.falloffStartDistance, profile.falloffEndDistance,
                profile.minDamageMultiplier * 100)
        end
        return true, status .. profileList
    elseif cmd == "console" then
        cfg.showInConsole = not cfg.showInConsole
        return true, "Console: " .. (cfg.showInConsole and "on" or "off")
    elseif cmd == "falloffon" then
        cfg.damageFalloffEnabled = true
        return true, "Falloff enabled"
    elseif cmd == "falloffoff" then
        cfg.damageFalloffEnabled = false
        return true, "Falloff disabled"
    elseif cmd == "falloff" then
        cfg.damageFalloffEnabled = not cfg.damageFalloffEnabled
        return true, "Falloff: " .. (cfg.damageFalloffEnabled and "on" or "off")
    elseif cmd == "profiles" then
        local count = 0
        local msg = ""
        for name, profile in pairs(falloffProfiles) do
            count = count + 1
            msg = msg .. string.format("\n  [%s] start:%.0fcm end:%.0fcm min:%.2f(%.0f%%)",
                tostring(name), profile.falloffStartDistance, profile.falloffEndDistance,
                profile.minDamageMultiplier, profile.minDamageMultiplier * 100)
        end
        return true, string.format("%d profiles:%s", count, msg)
    elseif cmd == "setstart" and #args >= 3 then
        local val = tonumber(args[3])
        if val == nil then return true, "Error: need a number" end
        local first = next(falloffProfiles)
        if first then
            falloffProfiles[first].falloffStartDistance = val
            return true, string.format("Set start to %.0f (%s)", val, first)
        else
            return true, "Error: no profiles"
        end
    elseif cmd == "setend" and #args >= 3 then
        local val = tonumber(args[3])
        if val == nil then return true, "Error: need a number" end
        local first = next(falloffProfiles)
        if first then
            falloffProfiles[first].falloffEndDistance = val
            return true, string.format("Set end to %.0f (%s)", val, first)
        else
            return true, "Error: no profiles"
        end
    elseif cmd == "setmin" and #args >= 3 then
        local val = tonumber(args[3])
        if val == nil then return true, "Error: need a number" end
        if val < 0 then val = 0 elseif val > 1 then val = 1 end
        local first = next(falloffProfiles)
        if first then
            falloffProfiles[first].minDamageMultiplier = val
            return true, string.format("Set min to %.2f (%.0f%%) (%s)", val, val * 100, first)
        else
            return true, "Error: no profiles"
        end
    end

    return true, string.format("Unknown: %s", cmd)
end)
