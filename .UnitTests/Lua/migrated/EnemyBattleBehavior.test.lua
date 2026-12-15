Game = { IsMultiplayer = false }
local strength = 0
-- Minimal stand-in for HelperFunctions' AfflictionHelper surface used at load time.
AfflictionHelper = {
    GetAffStrength = function() return strength end,
    CreateLogger = function() return function() end end,
    CreateDebugLogger = function() return function() end end,
    Static = {
        HumanAIController = {},
        GameMain = {},
        Identifier = function(value) return value end,
    },
}
OrderPrefab = { Prefabs = {} }
Item = { ItemList = {} }
Timer = { GetTime = function() return 0 end, Time = 0 }
LuaUserData = {
    RegisterType = function() end,
    MakePropertyAccessible = function() end,
    CreateStatic = function() return function() return {} end end,
    CreateEnumTable = function() return {} end,
}
local update
Hook = {
    HookMethodType = { Before = 0, After = 1 },
    Add = function() end,
    Patch = function(typeName, method, callback)
        if typeName == "Barotrauma.HumanAIController" and method == "Update" then
            update = callback
        end
    end,
}
dofile("Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua")
assert(type(update) == "function")
local anim = { Crouching = true }
local controller = setmetatable({ Character = { AnimController = anim } }, {
    __index = function(_, key) error("unsupported AI controller member: " .. key) end,
})
update(controller)
assert(anim.Crouching, "ordinary crew crouching was changed")
strength = 0.2
update(controller)
assert(not anim.Crouching, "resistant enemy did not stand up")
update(controller)
assert(not anim.Crouching)
print("Enemy battle crouching compatibility check OK")
