-- Moved to C#: SharedProject/SharedSource/CorpseRemover/ (CorpseRemoverPatch).
-- Kept as a fallback reference; do not execute twice.
do return end

-- 尸体自动清除：服务器权威执行，多人下由客户端把设置同步给服务器
-- 开关来自 Config/PluginSettings.xml 的 CorpseRemoval（默认开启）

local SETTING_ID = "CorpseRemoval"
local SETTING_NET_ID = "DDACorpseRemovalSetting"

local isServerSide = SERVER or not Game.IsMultiplayer

local forceremove = false

-- 死亡后延迟清除；开关关闭期间不清除，但保留待清除队列并定时重试，
-- 重新开启后自动补清理关闭期间死亡的尸体
local REMOVAL_DELAY = 30000
local DISABLED_RETRY_DELAY = 5000

-- 多人服务器持有的权威开关；单机直接实时读取本地设置
local corpseRemovalEnabled = true

-- 读取官方插件设置（与 KillNotification 相同的解析方式）
local pluginSetting = nil
local function ResolveSetting()
    if pluginSetting ~= nil then return pluginSetting end
    local ok, found = pcall(function()
        local desc = LuaUserData.RegisterType("Barotrauma.PluginData")
        LuaUserData.MakeFieldAccessible(desc, "SettingsServices")
        local pluginData = LuaUserData.CreateStatic("Barotrauma.PluginData")
        local services = pluginData and pluginData.SettingsServices
        if not services then return nil end
        for svc in services do
            if svc and svc.ContentPackage and svc.ContentPackage.Name == "Deep-Diving-Armory" then
                for s in svc.RegisteredSettings do
                    if s and tostring(s.Identifier) == SETTING_ID then
                        return s
                    end
                end
            end
        end
        return nil
    end)
    if ok and found ~= nil then
        pluginSetting = found
    end
    return pluginSetting
end

local function ReadLocalSetting()
    local s = ResolveSetting()
    if s == nil then return true end
    local ok, val = pcall(function() return s.Value end)
    if ok and val ~= nil then return val end
    return true
end

local function IsAutoRemovalEnabled()
    if not Game.IsMultiplayer then
        return ReadLocalSetting()
    end
    return corpseRemovalEnabled
end

if isServerSide then
    LuaUserData.MakeMethodAccessible(Descriptors["Barotrauma.Character"], "Despawn")
    LuaUserData.MakeMethodAccessible(Descriptors["Barotrauma.AICharacter"], "Despawn")

    -- 独立服务器未注册客户端设置，ReadLocalSetting 会回退为默认开启
    corpseRemovalEnabled = ReadLocalSetting()

    Game.AddCommand("EnableForceCorpseRemove", "Force ALL characters to remove after death", function()
        forceremove = true
    end, nil, false)

    Game.AddCommand("DisableForceCorpseRemove", "Only Human will remove after death", function()
        forceremove = false
    end, nil, false)

    Game.AddCommand("RemoveAllCorpses", "Force remove all corpses immediately", function()
        for _, character in pairs(Character.CharacterList) do
            if character.IsDead and not character.Removed then
                character.EnableDespawn = true
                character.Despawn()
            end
        end
    end, nil, false)

    Hook.Add("character.death", "Deep_CR", function(c)
        if c.Removed then return end
        if      (not forceremove)
            and (
                   (c.CauseOfDeath.Type == CauseOfDeathType.Disconnected and Game.GameSession.Campaign ~= nil)
                --or c.CauseOfDeath.Type == CauseOfDeathType.Unknown
                or c.IsHuskInfected
                or (not c.IsHuman)
                or (c.TeamID == CharacterTeamType.Team1 and Game.GameSession.Campaign ~= nil)
            ) then
            return
        end
        c.EnableDespawn = true
        if c.Removed then return end

        local function TryRemove()
            if c.Removed or not c.IsDead then return end
            if not IsAutoRemovalEnabled() then
                -- 开关关闭时保留尸体并稍后重试，重新开启后自动补清除
                Timer.Wait(TryRemove, DISABLED_RETRY_DELAY)
                return
            end
            c.Despawn()
        end
        Timer.Wait(TryRemove, REMOVAL_DELAY)
    end)

    -- 多人：接收有管理权限客户端的开关变更
    Networking.Receive(SETTING_NET_ID, function(message, client)
        if client == nil or not client.HasPermission(ClientPermissions.ManageSettings) then return end
        local enabled = message.ReadBoolean()
        if enabled ~= corpseRemovalEnabled then
            corpseRemovalEnabled = enabled
            print("[Deep_CR] auto corpse removal " .. (enabled and "enabled" or "disabled") .. " by " .. tostring(client.Name))
        end
    end)
else
    -- 多人客户端：设置变化后同步给服务器（服务器只接受有管理权限的客户端）
    local lastSent = nil
    local lastPollTime = 0
    Hook.Add("think", "Deep_CorpseRemovalSettingSync", function()
        local now = Timer.Time
        if now - lastPollTime < 0.5 then return end
        lastPollTime = now

        local gameClient = Game.Client
        if gameClient == nil or not gameClient.HasPermission(ClientPermissions.ManageSettings) then return end

        local enabled = ReadLocalSetting()
        if enabled == lastSent then return end
        lastSent = enabled

        local message = Networking.Start(SETTING_NET_ID)
        message.WriteBoolean(enabled)
        Networking.Send(message)
    end)
end
