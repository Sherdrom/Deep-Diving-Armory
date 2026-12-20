local HELPER_DEBUG = false

local function dbg(msg)
    if HELPER_DEBUG then
        print("[AfflictionHelper] " .. tostring(msg))
    end
end

-- 反射元数据一次性注册: 原先在 8 个换弹/换弹补丁脚本中重复执行
LuaUserData.RegisterType("Barotrauma.Items.Components.ItemContainer+SlotRestrictions")
if not SERVER then
    -- 该泛型类型仅在客户端可解析, 与霰弹枪换弹脚本的原始加载条件一致
    LuaUserData.RegisterType('System.Collections.Immutable.ImmutableArray`1[[Barotrauma.Items.Components.ItemContainer+SlotRestrictions, Barotrauma]]')
end
LuaUserData.MakeFieldAccessible(Descriptors['Barotrauma.ItemInventory'], 'slots')
LuaUserData.MakeFieldAccessible(Descriptors['Barotrauma.Items.Components.ItemContainer'], 'slotRestrictions')

local AfflictionHelper = {}

function AfflictionHelper.SetDebug(enabled)
    HELPER_DEBUG = enabled
end

function AfflictionHelper.GetAffStrength(character, identifier)
    if character == nil or character.CharacterHealth == nil then
        return 0
    end
    return character.CharacterHealth.GetAfflictionStrengthByIdentifier(identifier)
end

-- ==================== 日志器工厂 ====================

-- 普通日志器: print("[prefix] " .. tostring(msg))
function AfflictionHelper.CreateLogger(prefix)
    return function(msg)
        print("[" .. prefix .. "] " .. tostring(msg))
    end
end

-- 单参调试日志器: 仅 isEnabledFn() 为真时输出
-- 传 getter 而非布尔快照, 支持运行期热切换调试开关
function AfflictionHelper.CreateDebugLogger(prefix, isEnabledFn)
    return function(msg)
        if isEnabledFn() then
            print("[" .. prefix .. "] " .. tostring(msg))
        end
    end
end

-- 变参调试日志器: 仅 isEnabledFn() 为真时 print("[prefix]", ...)
function AfflictionHelper.CreateVarargDebugLogger(prefix, isEnabledFn)
    return function(...)
        if isEnabledFn() then print("[" .. prefix .. "]", ...) end
    end
end

-- ==================== 通用工具 ====================

-- 物品 -> 发射源枪械 的弱键缓存: 同一件枪/弹丸会被反复查询, 缓存可避免重复反射
local sourceGunCache = setmetatable({}, { __mode = "k" })

-- 定位攻击来源对应的枪械物品: 弹丸取 Launcher, 直射类攻击取来源物品自身
function AfflictionHelper.FindSourceGun(source)
    if source == nil or source.Removed then return nil end

    local cached = sourceGunCache[source]
    if cached ~= nil then
        if cached == false then return nil end
        if cached.Removed then
            sourceGunCache[source] = nil
            return nil
        end
        return cached
    end

    local projectile = source.GetComponentString("Projectile")
    local launcher = projectile and projectile.Launcher
    if launcher ~= nil and not launcher.Removed then
        sourceGunCache[source] = launcher
        return launcher
    end

    local gun = nil
    if source.GetComponentString("SwitchableRangedWeapon") ~= nil
        or source.GetComponentString("RangedWeapon") ~= nil then
        gun = source
    end

    -- 有 Projectile 组件但 Launcher 为空: 可能是尚未发射的弹丸, 结果不稳定, 不缓存
    if projectile == nil then
        sourceGunCache[source] = gun or false
    end
    return gun
end

-- 取任务预制体 identifier 字符串 (Mission.Prefab.Identifier.Value), 统一小写
function AfflictionHelper.GetMissionIdentifier(mission)
    if mission == nil or mission.Prefab == nil then
        return nil
    end
    local identifier = mission.Prefab.Identifier
    if identifier == nil then
        return nil
    end
    return string.lower(identifier.Value)
end

-- ==================== 换弹状态 ====================

function AfflictionHelper.CancelReload(reloadStates, itemID)
    local state = reloadStates[itemID]
    if state then
        for _, timerID in pairs(state.timers) do
            Timer.Cancel(timerID)
        end
        reloadStates[itemID] = nil
    end
end

function AfflictionHelper.OnReloadComplete(reloadStates, itemID)
    local state = reloadStates[itemID]
    if state then
        state.completeTime = Timer.GetTime()
    end
end

-- ==================== 共享静态包装 ====================

AfflictionHelper.Static = {
    GameMain = LuaUserData.CreateStatic("Barotrauma.GameMain"),
    Identifier = LuaUserData.CreateStatic("Barotrauma.Identifier"),
    HumanAIController = LuaUserData.CreateStatic("Barotrauma.HumanAIController"),
}

_G.AfflictionHelper = AfflictionHelper

return AfflictionHelper
