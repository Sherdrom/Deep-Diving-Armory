--[[
    LimbDamageMultiplier.lua
    武器对指定肢体的伤害倍率：按武器ID配置肢体集合与倍率,
    命中配置肢体时放大指定 affliction 的强度(如 deep_mac10 对六处下肢枪伤 +65% => x1.65)。
    护甲抗性照常减免, 最终伤害 = 原始 x 倍率 x (1 - 抗性), 不做抗性补偿。

    实现链路(参照已验证的 HeadShotMultiplier 三段式):
      1. Hook Character.ApplyAttack(Before): 从 attack.SourceItem 经 Projectile.Launcher
         回溯发射源枪械(参照 ChipBodyshotPenetration.findSourceGun), 按武器ID与目标肢体
         匹配配置, 记录 per-character pending 表;
      2. Hook Character.ApplyAttack(After): 清理 pending, 兼容多人模式下 ApplyAttack
         被 Prefix 跳过的场景(参照 DeepHitmarker 的 DamageRollbackFix 兼容注释);
      3. Hook CharacterHealth.AddLimbAffliction(Before): 命中配置 affliction 时消费
         pending 并直接放大 Strength, 抗性在后续 ApplyAffliction 阶段照常生效。

    多人安全: 伤害计算服务端权威(本脚本仅服务端加载); pending 生命周期限定在
    单次 ApplyAttack 调用栈内, 无跨巡回持久状态。
]]

local MOD_NAME = "LimbDamageMultiplier"

-- ==================== 配置 ====================
-- multiplier: 1.65 表示增加65%, 低于1表示减伤
-- limbs:      生效肢体集合(LimbType 枚举)
-- afflictions: 生效 affliction id 集合(如 枪伤 gunshotwound)
local CONFIG = {
    ["deep_mac10"] = {
        multiplier = 1.5, -- 增加50% => x1.5, 低于1表示减伤
        limbs = {
            [LimbType.LeftThigh] = true,
            [LimbType.RightThigh] = true,
            [LimbType.LeftLeg] = true,
            [LimbType.RightLeg] = true,
            [LimbType.LeftFoot] = true,
            [LimbType.RightFoot] = true,
        },
        afflictions = {
            ["gunshotwound"] = true, -- 枪伤; 可按需追加其他 affliction id
        },
    },
    ["deep_thompson"] = {
        multiplier = 1.5, -- 增加50% => x1.5, 低于1表示减伤
        limbs = {
            [LimbType.LeftThigh] = true,
            [LimbType.RightThigh] = true,
            [LimbType.LeftLeg] = true,
            [LimbType.RightLeg] = true,
            [LimbType.LeftFoot] = true,
            [LimbType.RightFoot] = true,
        },
        afflictions = {
            ["gunshotwound"] = true,
        },
    },
    ["deep_vector"] = {
        multiplier = 1.5,
        limbs = {
            [LimbType.LeftThigh] = true,
            [LimbType.RightThigh] = true,
            [LimbType.LeftLeg] = true,
            [LimbType.RightLeg] = true,
            [LimbType.LeftFoot] = true,
            [LimbType.RightFoot] = true,
        },
        afflictions = {
            ["gunshotwound"] = true,
        },
    },
    ["deep_ump45"] = {
        multiplier = 1.5,
        limbs = {
            [LimbType.LeftThigh] = true,
            [LimbType.RightThigh] = true,
            [LimbType.LeftLeg] = true,
            [LimbType.RightLeg] = true,
            [LimbType.LeftFoot] = true,
            [LimbType.RightFoot] = true,
        },
        afflictions = {
            ["gunshotwound"] = true,
        },
    },
}

local DEBUG = false

-- ==================== 工具函数 ====================

local function logDebug(message)
    if DEBUG then
        print("[" .. MOD_NAME .. "] " .. message)
    end
end

-- 定位攻击来源对应的枪械物品: 弹丸取 Launcher, 直射类攻击取来源物品自身
local function findSourceGun(source)
    if source == nil or source.Removed then return nil end
    local projectile = source.GetComponentString("Projectile")
    local launcher = projectile and projectile.Launcher
    if launcher ~= nil and not launcher.Removed then
        return launcher
    end
    if source.GetComponentString("SwitchableRangedWeapon") ~= nil
        or source.GetComponentString("RangedWeapon") ~= nil then
        return source
    end
    return nil
end

-- 复制 affliction 集合, 供 AddLimbAffliction 阶段逐条消费
local function copyAfflictionSet(sourceSet)
    local copy = {}
    for affId, flag in pairs(sourceSet) do
        copy[affId] = flag
    end
    return copy
end

-- 调试: 输出配置概要
local function buildStatusMessage()
    local count = 0
    local lines = ""
    for weaponId, profile in pairs(CONFIG) do
        count = count + 1
        local limbNames = {}
        for limbType, _ in pairs(profile.limbs) do
            limbNames[#limbNames + 1] = tostring(limbType)
        end
        local affNames = {}
        for affId, _ in pairs(profile.afflictions) do
            affNames[#affNames + 1] = tostring(affId)
        end
        lines = lines .. "\n  " .. tostring(weaponId)
            .. " x" .. tostring(profile.multiplier)
            .. " limbs=[" .. table.concat(limbNames, ",") .. "]"
            .. " afflictions=[" .. table.concat(affNames, ",") .. "]"
    end
    return "Entries: " .. count .. " | Debug: " .. (DEBUG and "on" or "off") .. lines
end

-- ==================== Hook 1: ApplyAttack(Before) 记录倍率 ====================

-- pending[character] = { multiplier, afflictions }
local pending = {}

Hook.Patch(
    MOD_NAME .. "_ApplyAttackBefore",
    "Barotrauma.Character",
    "ApplyAttack",
    function(instance, ptable)
        if instance == nil then return end

        pending[instance] = nil

        if instance.Removed then return end

        local attack = ptable["attack"]
        if attack == nil then return end

        local sourceItem = attack.SourceItem
        if sourceItem == nil then return end

        local gunItem = findSourceGun(sourceItem)
        if gunItem == nil or gunItem.Prefab == nil then return end

        local weaponId = tostring(gunItem.Prefab.Identifier)
        local profile = CONFIG[weaponId]
        if profile == nil then return end

        local targetLimb = ptable["targetLimb"]
        if targetLimb == nil or profile.limbs[targetLimb.type] ~= true then return end

        pending[instance] = {
            multiplier = profile.multiplier,
            afflictions = copyAfflictionSet(profile.afflictions),
        }
        logDebug("Pending recorded: weapon=" .. weaponId
            .. " limb=" .. tostring(targetLimb.type)
            .. " multiplier=" .. tostring(profile.multiplier))
    end,
    Hook.HookMethodType.Before
)

-- ==================== Hook 2: ApplyAttack(After) 清理 pending ====================
-- 后置清理兼容 ApplyAttack 被其他 Prefix 跳过的多人场景, 防止 pending 残留误伤后续攻击

Hook.Patch(
    MOD_NAME .. "_ApplyAttackAfter",
    "Barotrauma.Character",
    "ApplyAttack",
    function(instance)
        pending[instance] = nil
    end,
    Hook.HookMethodType.After
)

-- ==================== Hook 3: AddLimbAffliction(Before) 放大枪伤 ====================
-- 抗性在后续 ApplyAffliction 阶段照常除以 (1 - resistance), 此处直接乘倍率即可

Hook.Patch(
    MOD_NAME .. "_AddLimbAffliction",
    "Barotrauma.CharacterHealth",
    "AddLimbAffliction",
    {
        "Barotrauma.Limb",
        "Barotrauma.Affliction",
        "System.Boolean",
        "System.Boolean"
    },
    function(instance, p)
        local character = instance.Character
        local data = character ~= nil and pending[character] or nil
        if data == nil then return end

        local limb = p["limb"]
        if limb == nil then return end

        local affliction = p["newAffliction"]
        if affliction == nil or affliction.Prefab == nil then return end

        local affId = tostring(affliction.Prefab.Identifier)
        if data.afflictions[affId] ~= true then return end

        -- 逐条消费, 全部消费完即清除 pending, 防止残留误伤后续无关 affliction
        data.afflictions[affId] = nil
        if next(data.afflictions) == nil then
            pending[character] = nil
        end

        local oldStrength = affliction.Strength
        affliction.Strength = oldStrength * data.multiplier
        logDebug("Multiplier applied: " .. affId
            .. " limb=" .. tostring(limb.type)
            .. " old=" .. tostring(oldStrength)
            .. " new=" .. tostring(affliction.Strength))
    end,
    Hook.HookMethodType.Before
)

-- ==================== 调试命令 ====================

Hook.Add("chatMessage", MOD_NAME .. ".Commands", function(message, client)
    if not message:startsWith("/limbdmg") then return end

    local args = {}
    for arg in message:gmatch("%S+") do
        args[#args + 1] = arg
    end

    local cmd = args[2]
    if cmd == nil then
        return true, "Usage: /limbdmg [debug|status]"
    elseif cmd == "debug" then
        DEBUG = not DEBUG
        return true, "Debug: " .. (DEBUG and "on" or "off")
    elseif cmd == "status" then
        return true, buildStatusMessage()
    end

    return true, "Unknown: " .. tostring(cmd)
end)

local entryCount = 0
for _ in pairs(CONFIG) do
    entryCount = entryCount + 1
end
print("[" .. MOD_NAME .. "] Initialized | entries=" .. tostring(entryCount))
