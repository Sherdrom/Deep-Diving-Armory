-- 已重写并迁移至 C# 插件：
--   SharedProject/SharedSource/DeepHitmarker/HitmarkerSync.cs
--   ClientProject/ClientSource/DeepHitmarker/HitmarkerHud.cs
-- 本脚本保留作历史参考，不再执行。
do return end

local HIT_HINT_SIZE = 10
local KILL_HINT_SIZE = 30
local CROSSHAIR_DISTANCE = 12
local HIT_HINT_DURATION = 0.25
local KILL_HINT_DURATION = 0.5

-- 多人模式下客户端命中瞬间拿不到服务端的权威死亡状态，
-- 命中后在此窗口内观察目标 IsDead，服务端死亡同步到达时补显示击杀框。
local KILL_CONFIRM_DURATION = 1.0

local GameMain = AfflictionHelper.Static.GameMain

local DEBUG_MODE = false

local function DebugLog(...)
    if DEBUG_MODE then
        print("[DeepHitmarker]", ...)
    end
end

-- 纯客户端脚本：服务器不注册任何钩子、不发送任何网络消息。
-- 多人模式下客户端本地弹道仍会执行碰撞/射线判定（DamageRollbackFix 只跳过伤害结算），
-- 因此命中反馈完全可由本地预测事件与服务端已有事件驱动，服务器零开销。
if not CLIENT then return end

DebugLog("load CLIENT=true MP=" .. tostring(Game.IsMultiplayer))

local HitHintTimer = 0
local KillHintTimer = 0
local BlockedHintTimer = 0
local BlockedKillTimer = 0
local IsHeadshot = false
local lastThinkTime = Timer.Time

-- 待确认击杀：characterId -> 过期时间
local pendingKills = {}

local function ConfirmHit(character, isHeadshot)
    HitHintTimer = HIT_HINT_DURATION
    IsHeadshot = isHeadshot == true
    if character.IsDead then
        KillHintTimer = KILL_HINT_DURATION
    elseif character.ID ~= nil then
        pendingKills[character.ID] = Timer.GetTime() + KILL_CONFIRM_DURATION
    end
end

local function UpdatePendingKills()
    if next(pendingKills) == nil then return end
    local now = Timer.GetTime()
    for id, expire in pairs(pendingKills) do
        if now >= expire then
            pendingKills[id] = nil
        else
            local entity = Entity.FindEntityByID(id)
            if entity == nil or entity.Removed then
                pendingKills[id] = nil
            elseif entity.IsDead then
                pendingKills[id] = nil
                if KillHintTimer < KILL_HINT_DURATION then
                    KillHintTimer = KILL_HINT_DURATION
                end
            end
        end
    end
end

local function IsOutOfScreen(position)
    local screen = Screen.Selected
    if screen == nil or screen.Cam == nil then return true end
    local view = screen.Cam.WorldView
    return position.X < view.X
        or position.X > view.Right
        or position.Y > view.Y
        or position.Y < view.Y - view.Height
end

local function IsDefaultAttackResult(result)
    return result.Damage == 0
        and result.Afflictions == nil
        and result.HitLimb == nil
        and result.AppliedDamageModifiers == nil
end

-- Inventory.Owner 指向拥有该物品栏的实体：容器物品栏为物品本身，角色物品栏为角色。
local function ResolveContainerItem(inventory)
    if inventory == nil then return nil end
    local owner = inventory.Owner
    if owner == nil or not LuaUserData.IsTargetType(owner, "Barotrauma.Item") then return nil end
    return owner
end

-- 判断 VCE 虚拟弹丸命中的开火武器是否由本地玩家持有/操作。
-- 虚拟弹丸命中时仍装在弹匣内：弹丸 -> 弹匣 -> 武器/炮塔，沿原版物品容器链上溯即可，
-- 无需在 Lua 沙盒下访问或挂钩 VCE 类型。
local function IsLocalPlayerVirtualShot(item)
    if item == nil then return false end

    local magazine = ResolveContainerItem(item.ParentInventory)
    if magazine == nil then return false end
    if not magazine.HasTag("deep_virtualmagazine") and not magazine.HasTag("VCE_VirtualizedMagazine") then
        return false
    end

    local weapon = ResolveContainerItem(magazine.ParentInventory)
    if weapon == nil then return false end

    local controlled = Character.Controlled
    if controlled == nil then return false end

    -- 手持：武器位于本地玩家的装备栏
    local holder = weapon.ParentInventory
    if holder ~= nil and holder.Owner ~= nil and holder.Owner.ID == controlled.ID then
        return true
    end

    -- 炮塔：直接选中或经潜望镜等控制器操作
    if controlled.SelectedItem ~= nil and controlled.SelectedItem.ID == weapon.ID then
        return true
    end
    local viewTarget = controlled.ViewTarget
    return viewTarget ~= nil and viewTarget.ID == weapon.ID
end

local function DrawHint(spriteBatch, position)
    if HitHintTimer <= 0 and KillHintTimer <= 0 and BlockedKillTimer <= 0 then return end

    local hintAlpha = HitHintTimer > 0 and 255 or 0
    local hintColor
    if BlockedHintTimer > 0 then
        hintColor = Color(0, 150, 255, hintAlpha)                                --护甲未击穿：蓝色
    else
        local baseColor = IsHeadshot and Color.Red or Color.White
        hintColor = Color(baseColor.R, baseColor.G, baseColor.B, hintAlpha)
    end
    local distance = CROSSHAIR_DISTANCE

    GUI.DrawLine(spriteBatch,
        Vector2(position.X + distance, position.Y + distance),
        Vector2(position.X + distance + HIT_HINT_SIZE, position.Y + distance + HIT_HINT_SIZE),
        hintColor, 0, 4)
    GUI.DrawLine(spriteBatch,
        Vector2(position.X - distance, position.Y + distance),
        Vector2(position.X - distance - HIT_HINT_SIZE, position.Y + distance + HIT_HINT_SIZE),
        hintColor, 0, 4)
    GUI.DrawLine(spriteBatch,
        Vector2(position.X + distance, position.Y - distance),
        Vector2(position.X + distance + HIT_HINT_SIZE, position.Y - distance - HIT_HINT_SIZE),
        hintColor, 0, 4)
    GUI.DrawLine(spriteBatch,
        Vector2(position.X - distance, position.Y - distance),
        Vector2(position.X - distance - HIT_HINT_SIZE, position.Y - distance - HIT_HINT_SIZE),
        hintColor, 0, 4)

    if KillHintTimer > 0 then
        local alpha = KillHintTimer / KILL_HINT_DURATION
        local killAlpha = alpha > 1.0 and 255 or math.floor(alpha * 255)
        local killColor = Color(255, 0, 0, killAlpha)
        GUI.DrawRectangle(spriteBatch,
            position, KILL_HINT_SIZE * 2, KILL_HINT_SIZE * 2,
            math.pi / 4, killColor, 0, 2)
    end
    if BlockedKillTimer > 0 then
        local alpha = BlockedKillTimer / KILL_HINT_DURATION
        local killAlpha = alpha > 1.0 and 255 or math.floor(alpha * 255)
        local killColor = Color(0, 150, 255, killAlpha)                          --跳弹：蓝色击杀框
        GUI.DrawRectangle(spriteBatch,
            position, KILL_HINT_SIZE * 2, KILL_HINT_SIZE * 2,
            math.pi / 4, killColor, 0, 2)
    end
end

local function GetCrosshairPosition(instance)
    if instance == nil or instance.item == nil then
        return PlayerInput.MousePosition
    end
    local item = instance.item
    if item.body == nil then
        return PlayerInput.MousePosition
    end
    local screen = Screen.Selected
    if screen == nil or screen.Cam == nil then
        return PlayerInput.MousePosition
    end

    local barrelWorldPos = item.WorldPosition + ConvertUnits.ToDisplayUnits(instance.TransformedBarrelPos)
    local barrelScreenPos = screen.Cam.WorldToScreen(barrelWorldPos)

    local rotation = item.body.TransformedRotation
    local barrelDir = Vector2(math.cos(rotation), -math.sin(rotation))

    local mouseDist = Vector2.Distance(barrelScreenPos, PlayerInput.MousePosition)

    local rawPos = Vector2(
        barrelScreenPos.X + barrelDir.X * mouseDist,
        barrelScreenPos.Y + barrelDir.Y * mouseDist
    )

    return Vector2(
        rawPos.X < 0 and 0 or rawPos.X > GameMain.GraphicsWidth and GameMain.GraphicsWidth or rawPos.X,
        rawPos.Y < 0 and 0 or rawPos.Y > GameMain.GraphicsHeight and GameMain.GraphicsHeight or rawPos.Y
    )
end

-- 判定本地玩家是否正在操作炮塔：经潜望镜等控制器注视带 Turret 组件的设备（ViewTarget），
-- 或直接选中带 Turret 组件的物品（SelectedItem）。
-- 操作炮塔时，手持武器仍会经原版装备栏循环触发 RangedWeapon.DrawHUD（原版内部守卫只是提前 return，
-- 本脚本的 After 钩子照常执行），其提示画在手持武器的固定位置而非炮塔准星，需抑制以避免双重命中反馈。
local function IsOperatingTurret()
    local controlled = Character.Controlled
    if controlled == nil then return false end

    local viewTarget = controlled.ViewTarget
    if viewTarget ~= nil
        and LuaUserData.IsTargetType(viewTarget, "Barotrauma.Item")
        and viewTarget.GetComponentString("Turret") ~= nil then
        return true
    end

    local selectedItem = controlled.SelectedItem
    if selectedItem ~= nil and selectedItem.GetComponentString("Turret") ~= nil then
        return true
    end

    return false
end

Hook.Patch("Barotrauma.Items.Components.RangedWeapon", "DrawHUD",
    { "Microsoft.Xna.Framework.Graphics.SpriteBatch", "Barotrauma.Character" },
    function(instance, ptable)
        if IsOperatingTurret() then return end
        local position = GetCrosshairPosition(instance)
        if position == nil then return end
        DrawHint(ptable["spriteBatch"], position)
    end,
    Hook.HookMethodType.After)

-- 炮塔支持：操作炮塔（直接选中或经潜望镜）时游戏走 Turret.DrawHUD，不会调用 RangedWeapon.DrawHUD，
-- 因此命中提示需要单独的绘制入口。坐标公式逐行复刻原版 Turret.UpdateHUDComponentSpecific
-- （准星 = 炮塔屏幕坐标沿炮管方向偏移鼠标距离），保证提示与原版准星贴图重合。
local function GetTurretCrosshairPosition(instance)
    if instance == nil or instance.item == nil then
        return PlayerInput.MousePosition
    end
    local screen = Screen.Selected
    if screen == nil or screen.Cam == nil then
        return PlayerInput.MousePosition
    end

    local itemPos = screen.Cam.WorldToScreen(instance.item.WorldPosition)
    local rotation = instance.BarrelRotation
    -- 屏幕系 Y 向下，与原版一致使用 (cos, sin)，勿沿用世界系旋转的 -sin
    local turretDir = Vector2(math.cos(rotation), math.sin(rotation))
    local mouseDist = Vector2.Distance(itemPos, PlayerInput.MousePosition)

    return Vector2(
        itemPos.X + turretDir.X * mouseDist,
        itemPos.Y + turretDir.Y * mouseDist
    )
end

Hook.Patch("Barotrauma.Items.Components.Turret", "DrawHUD",
    { "Microsoft.Xna.Framework.Graphics.SpriteBatch", "Barotrauma.Character" },
    function(instance, ptable)
        local position = GetTurretCrosshairPosition(instance)
        if position == nil then return end
        DrawHint(ptable["spriteBatch"], position)
    end,
    Hook.HookMethodType.After)

-- 近战/客户端预测伤害命中：多人模式下客户端预测近战时 ApplyAttack 仍会执行（弹道伤害被 DamageRollbackFix 跳过），
-- 单机模式全部伤害路径都会经过这里。
Hook.Patch("Barotrauma.Character", "ApplyAttack",
    { "Barotrauma.Character", "Microsoft.Xna.Framework.Vector2", "Barotrauma.Attack",
      "System.Single", "Microsoft.Xna.Framework.Vector2", "System.Boolean",
      "Barotrauma.Limb", "System.Single" },
    function(instance, ptable)
        local attacker = ptable["attacker"]
        if instance == nil or attacker == nil then return end

        local result = ptable.ReturnValue
        if DEBUG_MODE then
            DebugLog("[CL] ApplyAttack attacker=" .. tostring(attacker.Name) .. " target=" .. tostring(instance.Name) .. " result=" .. tostring(result ~= nil))
        end
        if result == nil or IsDefaultAttackResult(result) then return end
        if attacker ~= Character.Controlled then return end
        if IsOutOfScreen(instance.WorldPosition) then return end

        local hitLimb = result.HitLimb
        ConfirmHit(instance, hitLimb ~= nil and hitLimb.type == LimbType.Head)
    end,
    Hook.HookMethodType.After)

-- 原版弹道命中检测：在碰撞级别捕获本地预测命中，不依赖 ApplyAttack。
-- 多人模式下 DamageRollbackFix 会跳过客户端伤害结算，但 HandleProjectileCollision 照常执行并返回命中结果。
Hook.Patch("Barotrauma.Items.Components.Projectile", "HandleProjectileCollision",
    { "FarseerPhysics.Dynamics.Fixture", "Microsoft.Xna.Framework.Vector2", "Microsoft.Xna.Framework.Vector2" },
    function(instance, ptable)
        -- 返回 false 表示该碰撞被忽略（友军、断肢、护盾手臂判定等），不应显示命中
        if ptable.ReturnValue ~= true then return end

        local user = instance.User
        if user == nil or user ~= Character.Controlled then return end

        local target = ptable["target"]
        if target == nil then return end
        local body = target.Body
        if body == nil or body.UserData == nil then return end

        if not LuaUserData.IsTargetType(body.UserData, "Barotrauma.Limb") then return end
        local limb = body.UserData

        local character = limb.character
        if character == nil or character.Removed then return end
        if limb.IsSevered then return end
        if not instance.FriendlyFire and character.IsFriendly(user) then return end
        if IsOutOfScreen(character.WorldPosition) then return end

        ConfirmHit(character, limb.type == LimbType.Head)
    end,
    Hook.HookMethodType.After)

-- VCE 虚拟弹丸命中（多人权威路径）：VCE 在服务端结算命中后把 Impact 广播给所有客户端，
-- 客户端在 VirtualizedProjectile.ApplyImpact 中逐个应用 OnImpact 状态效果并最终调用 Item.ApplyStatusEffect。
-- Lua 沙盒禁止挂钩 VCE 类型，因此这里只挂原版 Item.ApplyStatusEffect，再用容器链确认该命中的
-- 开火武器由本地玩家持有/操作。命中结果仍来自服务端，且不产生任何服务器 Lua 开销。
-- 单机模式下虚拟弹丸命中会直接经过 Character.ApplyAttack，无需重复注册。
if Game.IsMultiplayer then
    Hook.Patch("DeepHitmarker_VirtualProjectileImpact", "Barotrauma.Item", "ApplyStatusEffect",
        { "Barotrauma.StatusEffect", "Barotrauma.ActionType", "System.Single", "Barotrauma.Character",
          "Barotrauma.Limb", "Barotrauma.Entity", "System.Boolean", "System.Boolean",
          "Microsoft.Xna.Framework.Vector2" },
        function(instance, ptable)
            local character = ptable["character"]
            if character == nil or character.Removed then return end
            local limb = ptable["limb"]
            if limb == nil or limb.character == nil or limb.character.ID ~= character.ID or limb.IsSevered then return end
            if not IsLocalPlayerVirtualShot(instance) then return end
            if IsOutOfScreen(character.WorldPosition) then return end

            ConfirmHit(character, limb.type == LimbType.Head)
        end,
        Hook.HookMethodType.After)
end

-- 护甲未击穿反馈：多人由服务器在格挡判定时通知，单机由 armorMain 直接置共享标记
Networking.Receive("DDAArmorBlocked", function(message)
    local isRicochet = message.ReadBoolean()
    BlockedHintTimer = HIT_HINT_DURATION
    if HitHintTimer < HIT_HINT_DURATION then HitHintTimer = HIT_HINT_DURATION end
    if isRicochet then
        BlockedKillTimer = KILL_HINT_DURATION
    end
end)

Hook.Add("think", "DeepHitMarkerUpdate", function()
    local now = Timer.Time
    local dt = now - lastThinkTime
    lastThinkTime = now
    if dt > 0.1 then dt = 0.1 end

    if Deep_Lua ~= nil and Deep_Lua.ArmorBlockedHit then
        Deep_Lua.ArmorBlockedHit = nil
        BlockedHintTimer = HIT_HINT_DURATION
        if HitHintTimer < HIT_HINT_DURATION then HitHintTimer = HIT_HINT_DURATION end
    end
    if Deep_Lua ~= nil and Deep_Lua.ArmorBlockedRicochet then
        Deep_Lua.ArmorBlockedRicochet = nil
        BlockedKillTimer = KILL_HINT_DURATION
    end

    if HitHintTimer > 0 then
        HitHintTimer = HitHintTimer > dt and HitHintTimer - dt or 0
    end
    if KillHintTimer > 0 then
        KillHintTimer = KillHintTimer > dt and KillHintTimer - dt or 0
    end
    if BlockedHintTimer > 0 then
        BlockedHintTimer = BlockedHintTimer > dt and BlockedHintTimer - dt or 0
    end
    if BlockedKillTimer > 0 then
        BlockedKillTimer = BlockedKillTimer > dt and BlockedKillTimer - dt or 0
    end

    UpdatePendingKills()
end)
