local activeCooldown = {}
local roundToken = 0

local function syncLightPulse(item, light, amount, frequency)
    if light == nil then return end
    light.PulseAmount = amount
    light.PulseFrequency = frequency
    if SERVER then
        local pulseAmount = light.SerializableProperties[Identifier("PulseAmount")]
        local pulseFrequency = light.SerializableProperties[Identifier("PulseFrequency")]
        if pulseAmount then
            Networking.CreateEntityEvent(item, Item.ChangePropertyEventData(pulseAmount, light))
        end
        if pulseFrequency then
            Networking.CreateEntityEvent(item, Item.ChangePropertyEventData(pulseFrequency, light))
        end
    end
end

Hook.Add("DEEP_APS_USE", "DEEP_APS_USE", function(effect, deltaTime, item, targets, worldPosition)
    if Game.IsMultiplayer and not SERVER then return end
    if item == nil or item.Removed then return end
    if activeCooldown[item] then return end

    local token = roundToken
    activeCooldown[item] = true

    local light = item.GetComponentString("LightComponent")
    syncLightPulse(item, light, 1.0, 2.5)

    Timer.Wait(function()
        if token ~= roundToken or item.Removed then
            activeCooldown[item] = nil
            return
        end
        item.Condition = 0
        syncLightPulse(item, light, 0.0, 0.0)
    end, 5000)

    Timer.Wait(function()
        if token ~= roundToken then return end
        activeCooldown[item] = nil
        if item.Removed then return end
        item.Condition = item.MaxCondition
    end, 20000)
end)

Hook.Add("roundEnd", "DEEP_APS_ROUND_END", function()
    roundToken = roundToken + 1
    activeCooldown = {}
end)