-- ============================================================
-- SpinningBarrels.lua  手持加特林旋转枪管（纯客户端视觉）
-- ============================================================
-- 背景：SpinningBarrelSprite 是 Turret 组件专属元素，RangedWeapon
-- 不解析也不绘制该元素，因此无法通过 XML 直接给手持武器加旋转枪管。
--
-- 实现方式（移植客户端 Turret 的伪 3D 枪管算法）：
--   1. Hook.Patch Item.Draw（After，6 参完整重载）：对目标物品手动绘制
--      N 根枪管。绘制算法 1:1 移植自
--      ClientSource/Items/Components/Turret.cs L415-438
--      （圆周相位 SmoothStep 位移 + 黑灰明暗 + 前后半圈深度差）。
--      patch 带存在性门控动态装卸：场景内无目标物品时卸载，
--      避免"每个可见物品每帧一次"的 Lua 互操作开销（见文件尾部）。
--      注意：必须挂 6 参完整重载而非 3 参便捷重载。3 参重载方法体只有
--      一行转发调用，JIT 分层编译 tier-up 后会把它内联进
--      Submarine.DrawBack 等调用点，内联后的代码直接调用 6 参实现，
--      绕过 3 参的 Harmony detour，表现为"patch 已挂载但回调从不触发、
--      枪管概率性不绘制"。6 参实现方法体巨大不可能被内联，detour 稳定命中。
--      6 参重载同时被阴影黑图(overrideColor=Black)、高亮模糊
--      (highlightBlurDistance)、放置预览(overrideDepth)等特殊批次调用，
--      回调内必须只放行参数全为 nil 的主世界批次。
--   2. 手持态深度：复刻 ClientSource/Items/Item.cs L468-502 的
--      GetHeldItemDepth 局部函数（右上臂贴图深度 + AnimController
--      深度偏移 + 手部偏移 + 穿戴物与头部约束），并复刻 L451-466
--      的分支条件（body.Enabled / Wearable 激活 / back 参数 /
--      左右手槽位判定）。非手持态用 GetDrawDepth()。
--   3. Hook.Patch Item.Use（Before）：扣住扳机期间 Use 每帧被调用
--      （Character.cs tryUseItem L2528-2533），以此驱动枪管升速；
--      松开扳机后按减速度惯性降速。
--   4. 周期对账兜底：think 钩子每 RECONCILE_INTERVAL 秒全量扫描一次
--      ItemList，把计数校正为真实值并同步 patch 挂载状态。多人入服
--      批量同步、回合切换边界、Lua 热重载（计数归零而场景内物品仍在）
--      等任意原因造成的计数漂移均在周期内自愈（见文件尾部）。
--   5. identifier 判定：Identifier 在 LuaCs 中为 userdata，且
--      LuaConverters 未注册其 Clr->Script 自动转换，与 Lua 字符串直接
--      == / ~= 按引用比较恒为不等（MoonSharp 语义），曾导致两个 patch
--      回调永远提前返回、枪管永不绘制。统一走 IsTargetItem 访问
--      Identifier.Value 后比较（同 armorMain.lua 已验证写法）。
--
-- 坐标约定（关键）：
--   - 手持物品经 PhysicsBody.Draw 渲染：屏幕位置 (DrawPos.X, -DrawPos.Y)，
--     屏幕旋转角 = -DrawRotation，body.Dir < 0 时水平镜像。
--     参考 RangedWeapon.Use L288（Dir=-1 时射向为 Rotation - Pi）。
--   - 枪管条 Sprite 竖直放置（旋转 0 时枪口朝屏幕上方），故条带旋转角
--     需在物品屏幕角基础上加 Pi/2（同 Turret 的 Rotation + PiOver2）。
--   - 伪 3D 位移方向始终取屏幕"上方"一侧（左右镜像不改变上下），
--     与 Turret 原版在未翻转时的表现一致。
--
-- 多人同步：纯客户端绘制，不产生网络事件，各客户端独立表现，
-- 物品 ID 在各客户端一致，无状态同步需求。
-- ============================================================

if not CLIENT then return end

-- ==================== 配置区 ====================

local ITEM_IDENTIFIER    = "deep_hs3000"  -- 目标物品 identifier
local BARREL_COUNT       = 6              -- 枪管数量

-- 枪管贴图：mod 内文件用 Deep_Lua.Path 拼相对路径（同 Gunsmith 配置
-- 约定，Path 由 Autorun/init.lua 注入）；本体素材可直接写 "Content/..."
local TEXTURE_PATH       = Deep_Lua.Path .. "/weapon/machinegun/machinegun_tun/Sprite/HS_3000.png"
-- 竖向枪管条实测区域（透明像素包围盒：x=986..1010, y=807..1095）
local SOURCE_RECT        = { x = 986, y = 807, w = 24, h = 288 }
-- origin 相对值：x 必须对准条带矩形内的枪管线。chaingun 的 Loaders
-- 条带右侧带透明留白（枪管线在 0.1 处）；HS_3000 条带为透明像素紧密
-- 裁切，枪管线在矩形正中，取 0.5。y 含义同 chaingun：1.4 = pivot 在
-- 条带近端外侧 0.4h 处
local ORIGIN_RELATIVE    = { 0.5, 1.4 }
-- 条带内枪口朝向：true = 枪口在条带顶端（原版 Loaders 条带如此）；
-- false = 枪口在底端（HS_3000 条带如此），绘制时垂直翻转条带使远端
-- 成为枪口方向。注意 Turret 的位移向量与条带旋转角必须使用同一角度
-- （配对使用），不可通过取反旋转角换向，否则瞄准角非零时指向发散
local STRIP_MUZZLE_AT_TOP = false

-- 枪管簇轴心：相对物品 Sprite 原点的像素偏移（物品贴图坐标系）
--   x: 贴图枪口方向为正；y: 图像向下为正。需按 deep_hs3000 贴图微调
local BARREL_PIVOT_X     = -140.0
local BARREL_PIVOT_Y     = 15.0

local SPIN_DISTANCE      = 45.0    -- 枪管伪 3D 摆动幅度（同 chaingun spinningbarreldistance，实际乘物品 Scale）
local BARREL_DEPTH_DELTA = 0.000   -- 枪管相对枪体最终绘制深度的偏移（正值浮于枪体之上）
local MAX_SPIN_SPEED     = 1800.0  -- 满转速（度/秒），1800 = 每秒 5 转
local SPIN_UP_ACCEL      = 2700.0  -- 升速加速度（度/秒^2），约 0.67 秒升满
local SPIN_DOWN_ACCEL    = 900.0   -- 松开扳机后的减速度（度/秒^2），2 秒停转
local TRIGGER_TIMEOUT    = 0.1     -- 判定"扣住扳机"的最大 Use 调用间隔（秒）
local DRAW_FRAME_CLAMP   = 0.1     -- 单帧相位推进上限（秒），防止卡顿跳变
local RECONCILE_INTERVAL = 3.0     -- think 对账周期（秒），计数漂移自愈上限

local DEBUG_MODE         = false    -- 开启后输出加载/挂载/对账诊断信息

-- ==================== 枚举表 ====================
-- 复刻 GetHeldItemDepth 需要的肢体与槽位枚举（CreateEnumTable 与
-- 类型注册无关，直接反射枚举值，不影响其他脚本的类型注册状态）

local LIMB = LuaUserData.CreateEnumTable("Barotrauma.LimbType")
local SLOT = LuaUserData.CreateEnumTable("Barotrauma.InvSlotType")

-- ==================== 内部状态 ====================
-- 按物品 ID 键控；roundEnd 时清空，避免跨回合残留

local spinPhase       = {}  -- 当前旋转相位（度，0-360）
local spinSpeed       = {}  -- 当前转速（度/秒）
local lastTriggerTime = {}  -- 最近一次扣扳机时刻（Timer.Time）
local lastDrawTime    = {}  -- 最近一次绘制时刻（用于计算帧间隔）
local componentCache  = {}  -- [id] = { holdable=..., wearable=... } 组件按物品缓存

local function WipeTable(t)
    for k in pairs(t) do t[k] = nil end
end

-- ==================== 枪管 Sprite ====================

local barrelSprite = Sprite(
    TEXTURE_PATH,
    Rectangle(SOURCE_RECT.x, SOURCE_RECT.y, SOURCE_RECT.w, SOURCE_RECT.h)
)
-- origin 属性为绝对像素：相对值乘以源矩形尺寸，x 对准枪管线，y 使
-- pivot 位于条带近端外侧 0.4h（同原版 chaingun 几何关系）
barrelSprite.Origin = Vector2(ORIGIN_RELATIVE[1] * SOURCE_RECT.w, ORIGIN_RELATIVE[2] * SOURCE_RECT.h)
-- 枪口在条带底端时垂直翻转条带，朝向约定即与原版 Loaders 条带一致。
-- SpriteEffects 用数值传递（None=0, FlipVertically=2）：MonoGame 程序集
-- 的类型名无法经 CreateEnumTable 解析；Draw 第 6 参重载即该枚举，
-- 数值由 MoonSharp 自动转换为枚举值（此前传 0 已验证走此重载）
local barrelEffects = STRIP_MUZZLE_AT_TOP and 0 or 2

-- ==================== 手持深度复刻 ====================
-- 1:1 复刻 Item.cs L468-502 GetHeldItemDepth（局部静态函数，无法直接调用）
-- 返回值语义同原版：条件不满足时返回传入的 fallbackDepth

local LIMB_DEPTH_OFFSET = 0.000001  -- Item.cs L472 常量

local function ComputeHeldDepth(picker, isRightHand, fallbackDepth)
    local anim = picker.AnimController
    if anim == nil then return fallbackDepth end

    local depthOffset = anim.GetDepthOffset()
    -- 用上臂做参考，保证枪绘制在整条手臂之前/之后（Item.cs L474-475）
    local holdLimb = anim.GetLimb(isRightHand and LIMB.RightArm or LIMB.LeftArm)
    if holdLimb == nil or holdLimb.ActiveSprite == nil then return fallbackDepth end

    -- 右手持枪略微靠后于右手，左手持枪略微靠前于左手（Item.cs L471, L478-481）
    local depth = holdLimb.ActiveSprite.Depth + depthOffset
        + LIMB_DEPTH_OFFSET * 2.0 * (isRightHand and 1.0 or -1.0)

    -- 手臂上的穿戴物深度约束（Item.cs L482-491）
    -- 注意：MoonSharp 将未注册的 List<WearableSprite> 自动转换为 Lua 表（1 基索引），
    -- 因此用 ipairs 迭代，不能访问 .Count（同 pairs(Item.ItemList) 的既有先例）
    local wearingItems = holdLimb.WearingItems
    if wearingItems ~= nil then
        for _, ws in ipairs(wearingItems) do
            if ws ~= nil and not ws.InheritLimbDepth and ws.Sprite ~= nil then
                if isRightHand then
                    local d = ws.Sprite.Depth + LIMB_DEPTH_OFFSET
                    if d > depth then depth = d end
                else
                    local d = ws.Sprite.Depth - LIMB_DEPTH_OFFSET
                    if d < depth then depth = d end
                end
            end
        end
    end

    -- 保证枪始终绘制在头部之前（Item.cs L492-500）
    local head = anim.GetLimb(LIMB.Head)
    if head ~= nil and head.Sprite ~= nil then
        if isRightHand then
            local d = head.Sprite.Depth + depthOffset - LIMB_DEPTH_OFFSET
            if d < depth then depth = d end
        else
            local d = head.Sprite.Depth + depthOffset + LIMB_DEPTH_OFFSET
            if d > depth then depth = d end
        end
    end

    return depth
end

-- ==================== 绘制 ====================

local HALF_PI = math.pi * 0.5

local function GetComponents(item, id)
    local cached = componentCache[id]
    if cached == nil then
        cached = {
            holdable = item.GetComponentString("Holdable"),
            wearable = item.GetComponentString("Wearable")
        }
        componentCache[id] = cached
    end
    return cached
end

-- ==================== 守卫追踪（诊断概率性失效用） ====================
-- DEBUG_MODE 下在每个提前返回点与成功绘制点输出节流日志：
-- 同一物品的同一原因最多 1 秒打印一次。
-- 注意：enter 与 draw-ok 在同一次调用内先后触发，若按"当前原因"
-- 节流会因原因每次切换而失效、退化为每帧两条日志刷屏；因此按
-- (id, 原因) 维度分别记录时间。
-- traceState 由 roundEnd 清空。detail 传函数延迟构造字符串，
-- 未打印时零分配；调用点先判 DEBUG_MODE，关闭时完全零开销。
local traceState = {}  -- [id] = { [reason] = lastPrintTime }

local function TraceGuard(id, reason, detailFn)
    if not DEBUG_MODE then return end
    local now = Timer.Time
    local st = traceState[id]
    if st == nil then
        st = {}
        traceState[id] = st
    end
    local last = st[reason]
    if last == nil or now - last >= 1.0 then
        st[reason] = now
        print("[SpinningBarrels] trace item=" .. id .. " " .. reason
            .. (detailFn ~= nil and (" | " .. detailFn()) or ""))
    end
end

local function DrawSpinningBarrels(item, spriteBatch, back)
    local id = item.ID
    local now = Timer.Time

    if DEBUG_MODE then
        TraceGuard(id, "enter", function()
            return "back=" .. tostring(back)
        end)
    end

    -- 1. 相位推进（帧间隔取自绘制节奏；Timer.Time 基于 Timing.TotalTime，
    --    游戏暂停时不走表，转速自然冻结）
    local lastT = lastDrawTime[id]
    local dt = 0.0
    if lastT ~= nil and now > lastT then
        dt = now - lastT
        if dt > DRAW_FRAME_CLAMP then dt = DRAW_FRAME_CLAMP end
    end
    lastDrawTime[id] = now

    local speed = spinSpeed[id] or 0.0
    local target = (now - (lastTriggerTime[id] or -1e9) < TRIGGER_TIMEOUT) and MAX_SPIN_SPEED or 0.0
    if speed < target then
        speed = math.min(target, speed + SPIN_UP_ACCEL * dt)
    elseif speed > target then
        speed = math.max(target, speed - SPIN_DOWN_ACCEL * dt)
    end
    spinSpeed[id] = speed

    local phase = spinPhase[id] or 0.0
    if speed > 0.0 then
        phase = (phase + speed * dt) % 360.0
        spinPhase[id] = phase
    end

    -- 2. 深度与朝向（复刻 Item.cs L395-451 的分支结构）
    local scale = item.Scale
    local baseDepth, baseColor, posX, posY, theta, flip
    local body = item.body
    local isHeld = false
    local isRightHand = false

    if body ~= nil then
        if not body.Enabled then  -- C# 动态分支条件（Item.cs L451）
            if DEBUG_MODE then
                TraceGuard(id, "body-disabled", function()
                    return "bodyType=" .. tostring(body.BodyType) .. " dir=" .. tostring(body.Dir)
                end)
            end
            return
        end

        local comps = GetComponents(item, id)
        local holdable = comps.holdable
        local picker = holdable ~= nil and holdable.Picker or nil
        if picker ~= nil and picker.AnimController ~= nil then
            -- 作为穿戴物激活时不按手持绘制（Item.cs L457）
            if comps.wearable ~= nil and comps.wearable.IsActive then
                if DEBUG_MODE then TraceGuard(id, "wearable-active") end
                return
            end
            -- 手持物品在 back=false 批次不绘制（Item.cs L458）
            if not back then
                if DEBUG_MODE then TraceGuard(id, "not-back") end
                return
            end

            -- 左右手槽位判定（Item.cs L459-466）
            local inventory = picker.Inventory
            if inventory ~= nil then
                if inventory.GetItemInLimbSlot(SLOT.RightHand) == item then
                    isHeld = true
                    isRightHand = true
                elseif inventory.GetItemInLimbSlot(SLOT.LeftHand) == item then
                    isHeld = true
                end
            end
            if not isHeld then
                if DEBUG_MODE then TraceGuard(id, "slot-miss") end
            end

            if isHeld then
                baseDepth = ComputeHeldDepth(picker, isRightHand, item.GetDrawDepth())
            else
                baseDepth = item.GetDrawDepth()
            end
        else
            baseDepth = item.GetDrawDepth()
        end

        local drawPos = body.DrawPosition
        posX = drawPos.X
        posY = -drawPos.Y
        theta = body.DrawRotation
        flip = body.Dir < 0
    else
        -- 无物理体物品的静态回退：C# 静态分支以 +RotationRad 直接绘制（Item.cs L435）
        if DEBUG_MODE then TraceGuard(id, "static-fallback") end
        baseDepth = item.GetDrawDepth()
        local drawPos = item.DrawPosition
        posX = drawPos.X
        posY = -drawPos.Y
        theta = item.RotationRad
        flip = false
    end

    -- 颜色基准同 Turret 原版（Turret.cs L432：overrideColor ?? item.SpriteColor）
    baseColor = item.SpriteColor
    if baseColor == nil then
        if DEBUG_MODE then TraceGuard(id, "no-color") end
        return
    end

    -- 3. 枪管簇轴心（贴图偏移 -> 屏幕偏移）
    --    动态：屏幕角 = -theta，先水平镜像偏移再旋转（镜像在旋转前施加）
    --    静态：屏幕角 = +theta（与 C# 静态分支一致）
    local fx = flip and -1 or 1
    local pxs = fx * BARREL_PIVOT_X * scale
    local pys = BARREL_PIVOT_Y * scale
    local cosT = math.cos(theta)
    local sinT = math.sin(theta)
    local pivotX, pivotY
    local alphaDisp, alphaStrip
    if body ~= nil then
        pivotX = posX + pxs * cosT + pys * sinT
        pivotY = posY - pxs * sinT + pys * cosT
        alphaDisp = HALF_PI - theta
        -- 左右镜像只翻转前后，不改变圆周的上下侧，故位移角不随朝向取反；
        -- 条带旋转角需补 Pi（镜像后条带朝向反向，见 RangedWeapon.Use L288）
        alphaStrip = flip and (alphaDisp + math.pi) or alphaDisp
    else
        pivotX = posX + pxs * cosT - pys * sinT
        pivotY = posY + pxs * sinT + pys * cosT
        alphaDisp = HALF_PI + theta
        alphaStrip = alphaDisp
    end
    local cosA = math.cos(alphaDisp)
    local sinA = math.sin(alphaDisp)

    if DEBUG_MODE then
        TraceGuard(id, "draw-ok", function()
            return string.format("depth=%.4f pivot=%.1f,%.1f theta=%.2f flip=%s held=%s",
                baseDepth, pivotX, pivotY, theta, tostring(flip), tostring(isHeld))
        end)
    end

    -- 4. 逐根绘制（算法移植 Turret.cs L417-438）
    local step = 360.0 / BARREL_COUNT
    for i = 0, BARREL_COUNT - 1 do
        local c = (i * step + phase) % 360.0

        -- 位移：离轴距离按 SmoothStep(|c-180|/180) 调制
        local t = math.abs(c - 180.0) / 180.0
        local mod = t * t * (3.0 - 2.0 * t)
        local d = mod * SPIN_DISTANCE * scale
        local drawX = pivotX - d * cosA
        local drawY = pivotY - d * sinA

        -- 深度：后半圈（180-360）贴枪体，前半圈（0-180）浮于其上
        local depth = baseDepth + BARREL_DEPTH_DELTA + (c > 180.0 and 0.0 or 0.001)

        -- 明暗：圆周相位偏移 90 度后映射到 黑->灰
        local bcp = c + 90.0
        if bcp >= 360.0 then bcp = bcp - 360.0 end
        local colorOffset = math.abs(bcp - 180.0) / 180.0

        -- 颜色：tint = Lerp(Black, Gray, colorOffset)；final = Lerp(枪体色, tint, 0.8)
        local tr = 128.0 * colorOffset
        local fr = baseColor.R * 0.2 + tr * 0.8
        local fg = baseColor.G * 0.2 + tr * 0.8
        local fb = baseColor.B * 0.2 + tr * 0.8
        local fa = baseColor.A * 0.2 + 255.0 * 0.8

        barrelSprite.Draw(spriteBatch,
            Vector2(drawX, drawY),
            Color(math.floor(fr + 0.5), math.floor(fg + 0.5), math.floor(fb + 0.5), math.floor(fa + 0.5)),
            alphaStrip,
            scale,
            barrelEffects,
            depth)
    end
end

-- ==================== 目标物品判定 ====================
-- Identifier 为 userdata 且无 Clr->Script 自动转换，与 Lua 字符串直接比较
-- 恒为不等；必须访问 Identifier.Value 取字符串后再比较（.Value 为内部
-- 字段直读，无 tostring 的字符串分配，热路径安全）

local function IsTargetItem(item)
    local prefab = item.Prefab
    return prefab ~= nil and prefab.Identifier.Value == ITEM_IDENTIFIER
end

-- ==================== Hook 注册 ====================

-- 扳机检测：扣住射击键期间 Item.Use 每帧被调用（Character.cs L2528-2533
-- -> Item.cs L3371）。挂 Item.Use 而非 RangedWeapon.Use：物品定义可能
-- 使用裸 Projectile 等组件开火（无 RangedWeapon 时后者不在调用链上），
-- Item.Use 是所有开火路径的通用入口；签名
-- Use(float, Character, Limb, Entity, Character)，hints 必须完整匹配。
Hook.Patch(
    "Barotrauma.Item", "Use",
    { "System.Single", "Barotrauma.Character", "Barotrauma.Limb", "Barotrauma.Entity", "Barotrauma.Character" },
    function(instance, ptable)
        if not IsTargetItem(instance) then return end
        if DEBUG_MODE and lastTriggerTime[instance.ID] == nil then
            print("[SpinningBarrels] trigger detected on item " .. tostring(instance.ID))
        end
        lastTriggerTime[instance.ID] = Timer.Time
    end,
    Hook.HookMethodType.Before
)

-- 枪管绘制：挂在 Item.Draw 的 6 参完整重载上。世界绘制的所有路径最终都
-- 汇入该实现（3 参重载被内联时直接调用它，未被内联时转发到它），
-- 每次实际绘制恰好命中一次，不会重复。
-- 性能：该 patch 是全局的，每个可见物品每帧一次 Lua 互操作，地板成本无法在
-- 回调内消除。因此做成存在性门控：场景内不存在目标物品时彻底卸载 patch
-- （LuaCs 的 patch 派发为单 detour + 注册表，RemovePatch 即时生效），
-- 由 item.created / item.removed 维护计数，roundStart 全量扫描校正。

local DRAW_PATCH_ID  = "SpinningBarrels.ItemDraw"
local DRAW_PATCH_SIG = {
    "Microsoft.Xna.Framework.Graphics.SpriteBatch",
    "System.Boolean",
    "System.Boolean",
    "System.Nullable`1[Microsoft.Xna.Framework.Color]",
    "System.Nullable`1[System.Single]",
    "System.Nullable`1[System.Single]"
}

local function OnItemDraw(instance, ptable)
    -- 只放行主世界批次：阴影黑图(overrideColor)、高亮模糊
    -- (highlightBlurDistance)、放置预览(overrideDepth)等特殊批次跳过，
    -- 否则会重复绘制或在错误批次里画出彩色枪管。
    -- 该判断为纯 Lua 字段判空，先于 IsTargetItem 执行，减少非目标物品的跨界调用。
    if ptable["overrideColor"] ~= nil
        or ptable["overrideDepth"] ~= nil
        or ptable["highlightBlurDistance"] ~= nil then
        return
    end
    if not IsTargetItem(instance) then return end
    DrawSpinningBarrels(instance, ptable["spriteBatch"], ptable["back"])
end

local targetCount = 0        -- 场景内目标物品计数（roundStart 扫描校正，事件增量维护）
local drawPatchAttached = false
local nextReconcileTime = 0.0
-- 同一次删除的去重标记: [item.ID] = true
-- 本 LuaCs fork 对 Item.Remove 挂了两个 postfix，item.removed 每次删除双触发；
-- 不去重会导致"多把枪删除其中一把"时计数被双扣而误卸载 patch
local removedSeen = {}

local function UpdateDrawPatch()
    if targetCount > 0 and not drawPatchAttached then
        Hook.Patch(DRAW_PATCH_ID, "Barotrauma.Item", "Draw", DRAW_PATCH_SIG, OnItemDraw, Hook.HookMethodType.After)
        drawPatchAttached = true
        if DEBUG_MODE then
            print("[SpinningBarrels] draw patch attached, targetCount=" .. targetCount)
        end
    elseif targetCount == 0 and drawPatchAttached then
        Hook.RemovePatch(DRAW_PATCH_ID, "Barotrauma.Item", "Draw", DRAW_PATCH_SIG, Hook.HookMethodType.After)
        drawPatchAttached = false
        if DEBUG_MODE then
            print("[SpinningBarrels] draw patch detached, targetCount=" .. targetCount)
        end
    end
end

-- 全量扫描：Item.ItemList 访问会整表转换为 Lua 表（回合开局与周期对账各一次，成本可接受）
local function CountTargetItems()
    local count = 0
    for _, item in pairs(Item.ItemList) do
        if IsTargetItem(item) then
            count = count + 1
        end
    end
    return count
end

Hook.Add("item.created", "SpinningBarrels.CountCreate", function(item)
    if IsTargetItem(item) then
        removedSeen[item.ID] = nil  -- ID 跨回合复用防护：新建物品清掉旧的删除标记
        targetCount = targetCount + 1
        UpdateDrawPatch()
    end
end)

Hook.Add("item.removed", "SpinningBarrels.CountRemove", function(item)
    if IsTargetItem(item) then
        local id = item.ID
        if removedSeen[id] then return end  -- 同一次删除的双发事件只扣一次
        removedSeen[id] = true
        if targetCount > 0 then targetCount = targetCount - 1 end
        UpdateDrawPatch()
    end
end)

Hook.Add("roundStart", "SpinningBarrels.CountResync", function()
    -- 回合开局以全量扫描为准，校正上一回合可能的事件漂移
    for k in pairs(removedSeen) do removedSeen[k] = nil end
    targetCount = CountTargetItems()
    UpdateDrawPatch()
end)

-- 回合结束清理状态，防止物品 ID 跨回合复用导致相位串扰
Hook.Add("roundEnd", "SpinningBarrels.Reset", function()
    WipeTable(spinPhase)
    WipeTable(spinSpeed)
    WipeTable(lastTriggerTime)
    WipeTable(lastDrawTime)
    WipeTable(componentCache)
    WipeTable(removedSeen)
    WipeTable(traceState)
    targetCount = 0
    nextReconcileTime = 0.0  -- 立刻允许下一次对账，回合边界状态从零重建
    UpdateDrawPatch()
end)

-- ==================== 周期对账兜底 ====================
-- item.created/item.removed 事件驱动计数存在概率性漂移场景：多人入服时
-- 批量物品同步的事件时序、回合切换边界、Lua 脚本热重载（重载后计数归零
-- 而场景内目标物品仍在）等，任一漏计都会让 patch 停在卸载态且无人纠正。
-- 以 think 钩子按固定周期做一次全量扫描对账，把计数校正为真实值并同步
-- 挂载状态：无论漂移原因是什么，最多 RECONCILE_INTERVAL 秒内自愈。
-- 成本：每周期一次 ItemList 整表转换（数千物品约 2-5ms，摊平后可忽略），
-- 状态一致时 UpdateDrawPatch 仅做两次条件判断即返回。

Hook.Add("think", "SpinningBarrels.Reconcile", function()
    if Timer.Time < nextReconcileTime then return end
    nextReconcileTime = Timer.Time + RECONCILE_INTERVAL
    local actual = CountTargetItems()
    if actual ~= targetCount then
        if DEBUG_MODE then
            print("[SpinningBarrels] reconcile drift: count " .. targetCount .. " -> " .. actual)
        end
        targetCount = actual
    end
    UpdateDrawPatch()
end)

if DEBUG_MODE then
    print("[SpinningBarrels] loaded, item=" .. ITEM_IDENTIFIER .. ", barrels=" .. BARREL_COUNT)
end
