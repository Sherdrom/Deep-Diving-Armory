local HIT_HINT_SIZE = 10
local KILL_HINT_SIZE = 30
local CROSSHAIR_DISTANCE = 12
local HIT_HINT_DURATION = 0.25
local KILL_HINT_DURATION = 0.5
local DEBUG_MODE = false

local GameMain = LuaUserData.CreateStatic("Barotrauma.GameMain")

if not CLIENT then return end

local HitHintTimer = 0
local KillHintTimer = 0
local BlockedHintTimer = 0
local BlockedKillTimer = 0
local IsHeadshot = false
local lastThinkTime = Timer.Time

local dbg
if not DEBUG_MODE then
    dbg = function() end
else
    dbg = function(...) print("[DeepHitMarker]", ...) end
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

Hook.Patch("Barotrauma.Character", "ApplyAttack",
    { "Barotrauma.Character", "Microsoft.Xna.Framework.Vector2", "Barotrauma.Attack",
      "System.Single", "Microsoft.Xna.Framework.Vector2", "System.Boolean",
      "Barotrauma.Limb", "System.Single" },
    function(instance, ptable)
        local attacker = ptable["attacker"]
        if instance == nil or attacker == nil then return end

        local result = ptable.ReturnValue
        if IsDefaultAttackResult(result) then return end
        if attacker ~= Character.Controlled then return end
        if IsOutOfScreen(instance.WorldPosition) then return end

        HitHintTimer = HIT_HINT_DURATION
        if instance.IsDead then
            KillHintTimer = KILL_HINT_DURATION
        end

        IsHeadshot = false
        local hitLimb = result.HitLimb
        if hitLimb ~= nil and hitLimb.type == LimbType.Head then
            IsHeadshot = true
        end
    end,
    Hook.HookMethodType.After)

-- 弹道命中检测：直接在碰撞级别捕获命中，不依赖 ApplyAttack 是否被调用。
-- 兼容 DamageRollbackFix（多人模式下 ApplyAttack 被 Prefix 跳过，但 HandleProjectileCollision 仍执行）。
Hook.Patch("Barotrauma.Items.Components.Projectile", "HandleProjectileCollision",
    { "FarseerPhysics.Dynamics.Fixture", "Microsoft.Xna.Framework.Vector2", "Microsoft.Xna.Framework.Vector2" },
    function(instance, ptable)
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

        HitHintTimer = HIT_HINT_DURATION
        IsHeadshot = (limb.type == LimbType.Head)
        if character.IsDead then
            KillHintTimer = KILL_HINT_DURATION
        end
    end,
    Hook.HookMethodType.After)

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
end)