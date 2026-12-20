-- The old entry points must stay inert even when loaded directly by an older init.lua.
local function unexpected() error("reload hooks now belong to the C# plugin") end
DDAControlHub = { RegisterControl = unexpected }
Hook = { Add = unexpected, Patch = unexpected }
for _, server in ipairs({ false, true }) do
    SERVER = server
    dofile("Lua/Scripts/BenzeneTechnology/reloadPatch.lua")
    dofile("Lua/Scripts/BenzeneTechnology/VirtualMagazineReload.lua")
end

-- Keep the former test's separate guard against registering VCE on a sandboxed client.
local function registration(server, multiplayer, enabled, installed)
    SERVER, Game, CSActive = server, { IsMultiplayer = multiplayer }, enabled
    Deep_Lua = {}
    local calls = 0
    LuaUserData = { RegisterType = function(name)
        calls = calls + 1
        assert(name == "VCE_VirtualizedMagazine.VirtualizedMagazine")
        if not installed then error("type does not exist") end
    end }
    dofile("Lua/Scripts/AliceTechnology/HelpFunctions.lua")
    assert(calls == (enabled and (server or not multiplayer) and 1 or 0))
    assert((Deep_Lua.HF.VirtualMagazineType ~= nil) == (calls == 1 and installed))
end
registration(false, true, false, false)
registration(false, true, true, true)
registration(false, false, false, false)
registration(false, false, true, false)
registration(true, true, true, true)
print("ok: legacy reload hooks disabled, VCE registration respects the client sandbox")
