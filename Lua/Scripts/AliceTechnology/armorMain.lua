-- 已全量迁移并重构为原生 C# 插件：
--   SharedProject/SharedSource/DeepArmor/DeepArmor.cs
--   SharedProject/SharedSource/DeepArmor/DeepArmorRules.cs
--   SharedProject/SharedSource/DeepArmor/DeepArmorPatch.cs
-- 全部护甲配置已迁入各物品 XML 的 <DeepArmor ... /> 子元素。本脚本保留作历史参考，不再执行。
do return end

-- 移植自 VCE Legacy(Lua/Scripts/armorMain.lua), 核心逻辑与原版一致。
-- 移植时加固(用户规则 nil 防御, 不改变正常路径行为):
-- 1. isHelmet 分支对 LightComponent 缺失做 nil 防御(原版直接 .IsOn 会报错)
-- 2. getArmor 对 protectionarea 缺失做 nil 防御
-- 3. DamageLimb 中 clothdata 为 nil(外衣未配置)时不再崩溃, 视为非有效插板载体
-- 依赖: VCEFramework.lua 提供的 VCE/VCE.HF/VCE.ArmorConfigs/VCE.ArmorSystem。
-- 仅在 SERVER 或单机加载(见 init.lua)。

-- Limb convertion stuff
local limbtoslot = {
    [LimbType.Head] = {InvSlotType.Head,0},
    [LimbType.Torso] = {InvSlotType.OuterClothes,0},
    [LimbType.Waist] = {InvSlotType.OuterClothes,0},
    [LimbType.LeftArm] = {InvSlotType.OuterClothes,1},
    [LimbType.LeftForearm] = {InvSlotType.OuterClothes,1},
    [LimbType.LeftHand] = {InvSlotType.OuterClothes,1},
    [LimbType.RightArm] = {InvSlotType.OuterClothes,1},
    [LimbType.RightForearm] = {InvSlotType.OuterClothes,1},
    [LimbType.RightHand] = {InvSlotType.OuterClothes,1},
    [LimbType.LeftThigh] = {InvSlotType.OuterClothes,2},
    [LimbType.LeftLeg] = {InvSlotType.OuterClothes,nil},
    [LimbType.LeftFoot] = {InvSlotType.OuterClothes,nil},
    [LimbType.RightThigh] = {InvSlotType.OuterClothes,2},
    [LimbType.RightLeg] = {InvSlotType.OuterClothes,nil},
    [LimbType.RightFoot] = {InvSlotType.OuterClothes,nil},
}

--Functions
function VCE.ArmorSystem.getArmor(character,targetlimb)
    if character == nil or targetlimb == nil then return nil,nil end
    local characterInv = character.Inventory                                    --Get character inv
    if characterInv == nil then return nil,nil end
    local targetinv = limbtoslot[targetlimb.type]                               --Get corresponding limb and its slot

    if targetlimb.type == LimbType.Head then
        if characterInv.GetItemInLimbSlot(InvSlotType.OuterClothes) ~= nil then --2025/9/15 Update: Fixed an issue with bodyarmor covering head
            local item = characterInv.GetItemInLimbSlot(InvSlotType.OuterClothes)
            local clothdata = VCE.ArmorConfigs[item.Prefab.Identifier.Value]
            if clothdata ~= nil and clothdata.protectionarea ~= nil
                and clothdata.protectionarea[LimbType.Head] then
                targetinv = limbtoslot[LimbType.Torso]
            end
        end
    end

    if targetinv == nil then return nil,nil end
    local outeritem = characterInv.GetItemInLimbSlot(targetinv[1])              --Get outer cloth(item)
    if outeritem == nil then return nil,nil end
    if outeritem.OwnInventory == nil or targetinv[2] == nil then return outeritem,nil end
    local inneritem = outeritem.OwnInventory.GetItemAt(targetinv[2])            --Get contained plate(item)
    return outeritem,inneritem                                                  --Return armor(item)
end

local function CaculateCeramicDamage(item,affliction,data)
    local condition = item.Condition
    condition = condition - VCE.HF.clamp(affliction.Strength / 20,1,math.huge) * (data.maxcondition / condition) * (data.maxcondition / data.maxhits)
    return condition
end

local function CaculateCompositeDamage(item,affliction,data)
    local condition = item.Condition
    condition = condition - VCE.HF.clamp(affliction.Strength / 20,1,math.huge) * (data.maxcondition / data.maxhits)
    return condition
end

local function CaculateMetalDamage(item,affliction,data)
    local condition = item.Condition
    condition = condition - (data.maxcondition / data.maxhits)
    return condition
end

-- 未击穿/跳弹通知已由 C# 插件 DeepHitmarker.HitmarkerSync 通过 Character.DamageLimb 后置哨兵值
-- （damageMultiplier = -1.0 未击穿 / -2.0 跳弹 / -3.0 未击穿+跳弹）接管，单人同帧直达、多人由原生 C# 网络单播给攻击者。


function VCE.ArmorSystem.PlateMain(data,item,penlevel,damagemultiplier,affliction,char,limb,attacker,playSound)
    local continue = true
    if data.isHelmet then                                                        --If target is a masked helmet
        local light = item.GetComponentString("LightComponent")
        if light ~= nil and light.IsOn then                                      --mask was raised, no protection
            return damagemultiplier, penlevel, continue, 0
        end
    end

    -- 耐久为 0 的插板/护甲不再参与跳弹判定，避免破损护甲仍触发蓝色未击穿反馈；
    -- 非物理打击类 StatusEffect（playSound == false，如 HS-3000 开火手部后坐力）、自身伤害（attacker == char）
    -- 以及纯钝伤（blunttrauma）不触发跳弹与 ricochet.ogg，仅走常规防弹等级减免/格挡判定。
    local affId = (affliction ~= nil and affliction.identifier ~= nil) and affliction.identifier.Value or nil
    local canRicochet = item.Condition > 0
        and playSound ~= false
        and (attacker == nil or attacker ~= char)
        and affId ~= "blunttrauma"
    local ricochet = canRicochet and VCE.HF.DoChance(data.ricochetchance)        --Roll the dice

    -- correction 仅在未击穿(跳弹/未破防)时施加；击穿时不施加
    local function ApplyCorrection()
        if data.enablecorrection == true and data.correctionaffliction ~= nil then
            local prefab = AfflictionPrefab.Prefabs[data.correctionaffliction]
            if prefab ~= nil then
                local strength = affliction.Strength * data.correctionmultiplier * damagemultiplier * char.MaxVitality / 100
                local correctaffliction = prefab.Instantiate(strength, nil)
                char.CharacterHealth.ApplyAffliction(limb,correctaffliction,true,false,false)
                -- ApplyAffliction 绕过 Character.DamageLimb 的攻击通知管线(OnAttacked/声望)，
                -- 导致 correction 扣血但敌人不把攻击者加入目标。这里按引擎的虚拟伤害接口补发一次被攻击通知。
                if attacker ~= nil and attacker ~= char and not attacker.Removed then
                    local correctionDamage = correctaffliction.GetVitalityDecrease(char.CharacterHealth)
                    if correctionDamage > 0 then
                        char:ApplyKarmaChangeFromSource(attacker, -correctionDamage)
                    end
                end
            end
        end
    end

    if data.forcepenoverride ~= nil then
        if penlevel - data.level >= data.forcepenoverride then ricochet = false end
    else
        if penlevel - data.level >= 2 then ricochet = false end                  --Overwhelming pen, no ricochet :)
    end

    if ricochet then                                                             --Jackpot
        continue = false
        ApplyCorrection()                                                        --未击穿(跳弹)，施加 correction
        if Game.IsMultiplayer then
            local message = Networking.Start("PlayRicochetSound")
            message.WriteString(item.Prefab.Identifier)
            message.WriteDouble(item.WorldPosition.X)
            message.WriteDouble(item.WorldPosition.Y)
            local client = Util.FindClientCharacter(char)
            if client then
                Networking.Send(message, client.Connection)
            end
        end
        if not Game.IsMultiplayer and VCE.ArmorConfigs[item.Prefab.Identifier.Value].PlaySound ~= false then
            local RicochetSound = VCE.LoadedSounds[item.Prefab.Identifier.Value] or VCE.LoadedSounds.DefaultSound
            local Range = VCE.ArmorConfigs[item.Prefab.Identifier.Value].SoundRange or 1000
            SoundPlayer.PlaySound(RicochetSound, Vector2(item.WorldPosition.X, item.WorldPosition.Y), 1, Range, 1)
        end
        local isNonPen = penlevel < data.level
        return 0, 0, continue, (isNonPen and 3 or 2)
    end

    --Plate damage stuff
    if not data.ignoredamage and penlevel ~= 0 then
        if data.type == "ceramic" then
            item.Condition = CaculateCeramicDamage(item,affliction,data)
        elseif data.type == "composite" then
            item.Condition = CaculateCompositeDamage(item,affliction,data)
        elseif data.type == "metal" then
            item.Condition = CaculateMetalDamage(item,affliction,data)
        else
            item.Condition = data.customexpression(item,affliction,data)         --Require custom expression
        end
    end

    if penlevel < data.level and item.Condition > 0 then                         --No Pen, good condition
        continue = false
        ApplyCorrection()                                                        --未击穿(未破防)，施加 correction
        return 0, 0, continue, 1
    end

    if item.Condition > 0 then
        penlevel = penlevel - math.floor(data.level * data.penresistance)        --Reamining pen
                                                                                 --Note: This is not an issue, the remain pen is caculated as shown.
        damagemultiplier = damagemultiplier * data.aftereffectmultiplier
    end


    return damagemultiplier,penlevel,continue,0                                  --Damage caculation thing, work after everything is done
end

local function checkid(input, required)                                          --2025/7/21 qol update
    if type(required) == "string" then                                           --Legacy:
        if input == required then                                                --Old define method, compare against strings
            return true
        else
            return false
        end
    end

    if type(required) == "table" then                                            --Standard:
        if required[input] then                                                  --New define method, checks if "greenlight table" contains input
            return true
        else
            return false
        end
    end
end

--Main stuff
Hook.Patch("Kilo","Barotrauma.Character", "DamageLimb", function(instance, ptable)
    local targetlimb = ptable["hitLimb"]
    if targetlimb == nil then return end
    local afflictions = ptable["afflictions"]
    local attacker = ptable["attacker"]

    -- if something already put something into it, which will change the type of it
    -- then just return because we assume something had done something on that already.
    if type(ptable["penetration"]) ~= "number" then return end

    local PEN = ptable["penetration"]

    local penetrationlevel = math.floor((ptable["penetration"]+0.00001)*10)
    local targetcharacter = targetlimb.character
    local outercloth,innerplate = VCE.ArmorSystem.getArmor(targetcharacter,targetlimb)
    local outertargetid,innertargetid
    local clothdata, platedata = nil,nil
    --find plate carrier data, if any
    if outercloth ~= nil then
        clothdata = VCE.ArmorConfigs[outercloth.Prefab.Identifier.Value]
        if clothdata ~= nil then
            outertargetid = clothdata.targetidentifier
        else
            return                                                              --Not valid. Bye.
        end
    end
    --find plate data, if any
    if innerplate ~= nil then
        platedata = VCE.ArmorConfigs[innerplate.Prefab.Identifier.Value]
        if platedata ~= nil then
            innertargetid = platedata.targetidentifier
        end
    end

    if outertargetid == nil and innertargetid == nil then return end

    local executecloth = false
    local executeplate = false

    local clothaffliction = {Strength = 0}
    local plateaffliction = {Strength = 0}

    if outertargetid == "Any" then executecloth = true end                       --Force override in "Any" case
    if innertargetid == "Any" then executeplate = true end

    --let's find out if it is a valid attack
    for i in afflictions do
        if clothdata ~= nil and not executecloth and (checkid(i.identifier.Value, outertargetid) or checkid(i.Prefab.AfflictionType.Value, outertargetid)) then
            if i.Strength > clothaffliction.Strength then clothaffliction = i end
            executecloth = true
        end
        if platedata~= nil and not executeplate and (checkid(i.identifier.Value, innertargetid) or checkid(i.Prefab.AfflictionType.Value, innertargetid)) then
            if i.Strength > plateaffliction.Strength then plateaffliction = i end
            executeplate = true
        end
        if clothdata ~= nil and outertargetid == "Any" then                      --Here we add up all strength for "Any" case
            clothaffliction.Strength = clothaffliction.Strength + i.Strength     --We actually trick our own codes. Makesure
            executecloth = true
        end                                                                      --you wont use anything else than Strength
        if platedata ~= nil and innertargetid == "Any" then                      --in "Any" case. This var only contains
            plateaffliction.Strength = plateaffliction.Strength + i.Strength     --Strength in that case.
            executeplate = true
        end
    end

    --Not a valid carrier, dont execute plate (clothdata nil: outer cloth not configured, original version would crash here)
    if executeplate and (clothdata == nil or not clothdata.isPlateCarrier) then executeplate = false end

    if not executecloth and not executeplate then return end                     --Did u mean run even if unnecessary?

    if clothdata ~= nil and clothdata.clamppen then
        PEN = math.clamp(ptable["penetration"],0,1)
        penetrationlevel = math.clamp(penetrationlevel,0,10)
    end
    if platedata ~= nil then
        if platedata.clamppen then
            PEN = math.clamp(ptable["penetration"],0,1)
            penetrationlevel = math.clamp(penetrationlevel,0,10)
        end
    end

    local damagemultiplier = 1.0
    local continue = true
    local blockCode = 0
    local playSound = ptable["playSound"]
    if executeplate then
        damagemultiplier,penetrationlevel,continue,blockCode = VCE.ArmorSystem.PlateMain(platedata,innerplate,penetrationlevel,damagemultiplier,plateaffliction,targetcharacter,targetlimb,attacker,playSound)
        ptable.PreventExecution = not continue
        if not continue then
            ptable["damageMultiplier"] = Single(-(blockCode or 1))
            return
        end
    end
    --Note: Basically we are doing what we did again.
    if executecloth and clothdata.protectionarea ~= nil and clothdata.protectionarea[targetlimb.type] then
        damagemultiplier,penetrationlevel,continue,blockCode = VCE.ArmorSystem.PlateMain(clothdata,outercloth,penetrationlevel,damagemultiplier,clothaffliction,targetcharacter,targetlimb,attacker,playSound)
        ptable.PreventExecution = not continue
        if not continue then
            ptable["damageMultiplier"] = Single(-(blockCode or 1))
            return
        end
    end

    --Damage stuffs

    local decreasedpen = PEN - (penetrationlevel / 10)
    ptable["penetration"] = Single(PEN + 0.00001 - decreasedpen)
    ptable["damageMultiplier"] = Single(ptable["damageMultiplier"] * damagemultiplier)

end, Hook.HookMethodType.Before)
