-- 已完整移植并重构为 C# 原生插件（SharedProject/SharedSource/EnemyBattleBehavior/）：
--   - 职业规则改由 <Job> XML 属性驱动（deep_attackdistancelimit/deep_canreport/deep_forceoffensive/deep_spotenemiesinterval/deep_nocrouch 等）；
--   - 指令伤病改由 <Affliction deep_aiorder/deep_aiforceorder> 事件驱动（零全服定时轮询）；
--   - 手雷逃离改由 <Item deep_aifleerange/deep_aifleethreshold> 增量追踪；后脑勺视野与随机换武器同步迁移并零分配优化。
-- 此文件保留作历史参考，不再执行。
do return end

if not SERVER and Game.IsMultiplayer then return end

local AH = AfflictionHelper

local LimbType_Head = 11
local LimbType_Torso = 12
local LimbType_RightThigh = 15
local LimbType_LeftThigh = 16
local LimbType_LeftLeg = 7
local LimbType_RightLeg = 8
local LimbType_Legs = 14

local function SetAimTarget(target, limb)
    if target == nil or limb == nil then
        return false
    end

    target.CursorPosition = limb.WorldPosition

    if target.Submarine ~= nil then
        target.CursorPosition = target.CursorPosition - target.Submarine.Position
    end

    return true
end

Hook.Patch("Barotrauma.HumanAIController", "Update", function(instance)
    local animController = instance.Character.AnimController
    if animController.Crouching then
        if AH.GetAffStrength(instance.Character, "deep_enemy_affliction_resistance") > 0.1 then
            animController.Crouching = false
        end
    end
end, Hook.HookMethodType.After)

Hook.Patch("Barotrauma.AIObjectiveCombat", "Attack", {"System.Single"}, function(instance)
    local enemy = instance.Enemy
    local target = instance.character

    if enemy == nil or target == nil then
        return
    end

    local animController = enemy.AnimController
    if animController == nil then
        return
    end

    local targetLimb = nil

    if AH.GetAffStrength(instance.character, "deep_aim_head_detect") > 0.1 then
        targetLimb = animController.GetLimb(LimbType_Head)
    elseif AH.GetAffStrength(instance.character, "deep_aim_thigh_detect") > 0.1 then
        targetLimb = animController.GetLimb(LimbType_RightThigh)
        if targetLimb == nil then
            targetLimb = animController.GetLimb(LimbType_LeftThigh)
        end
        if targetLimb == nil then
            targetLimb = animController.GetLimb(LimbType_Legs)
        end
    elseif AH.GetAffStrength(instance.character, "deep_aim_legs_detect") > 0.1 then
        targetLimb = animController.GetLimb(LimbType_RightLeg)
        if targetLimb == nil then
            targetLimb = animController.GetLimb(LimbType_LeftLeg)
        end
        if targetLimb == nil then
            targetLimb = animController.GetLimb(LimbType_Legs)
        end
    else
        targetLimb = animController.GetLimb(LimbType_Torso)
    end

    SetAimTarget(target, targetLimb)
end, Hook.HookMethodType.After)

local TARGET_AFFLICTION_CANCEL = "deep_cancel_order_detect"
local TARGET_AFFLICTION_HUNTING = "deep_hunting_order_detect"
local CHECK_INTERVAL = 1
local lastCheckTime = 0

local DismissalOrderPrefab = OrderPrefab.Dismissal
local FightIntrudersOrderPrefab = OrderPrefab.Prefabs["fightintruders"]

Hook.Add("think", "EnemyBattleBehaviorOrders", function()
    local currentTime = Timer.GetTime()

    if currentTime - lastCheckTime < CHECK_INTERVAL then
        return
    end

    lastCheckTime = currentTime

    for _, character in pairs(Character.CharacterList) do
        if character.IsHuman then
            if AH.GetAffStrength(character, TARGET_AFFLICTION_CANCEL) > 0.5 then
                local dismissalOrder = DismissalOrderPrefab.CreateInstance(OrderPrefab.OrderTargetType.Entity, character)
                character.SetOrder(dismissalOrder, true, false)
            end

            if AH.GetAffStrength(character, TARGET_AFFLICTION_HUNTING) > 0.5 and FightIntrudersOrderPrefab then
                local fightOrder = FightIntrudersOrderPrefab.CreateInstance(OrderPrefab.OrderTargetType.Entity, character)
                character.SetOrder(fightOrder, true, false, true)

                if character.AIController then
                    character.AIController.SetForcedOrder(fightOrder)
                end
            end
        end
    end
end)

local AFFLICTION_ID = "deep_execute_detect"

local AIObjectiveDescriptor = LuaUserData.RegisterType("Barotrauma.AIObjective")
LuaUserData.MakePropertyAccessible(AIObjectiveDescriptor, "Priority")

Hook.Patch(
    "Barotrauma.AIObjectiveCombat",
    "CheckObjectiveState",
    function(instance, ptable)
        local enemy = instance.Enemy
        if enemy == nil then return end
        if not enemy.IsPlayer then return end
        if enemy.IsDead then return end

        if AH.GetAffStrength(instance.character, AFFLICTION_ID) <= 0 then return end

        ptable.PreventExecution = true
        return false
    end,
    Hook.HookMethodType.Before
)

Hook.Patch(
    "Barotrauma.AIObjectiveCombat",
    "GetPriority",
    function(instance, ptable)
        local enemy = instance.Enemy
        if enemy == nil then return end
        if not enemy.IsPlayer then return end
        if enemy.IsDead then return end

        if AH.GetAffStrength(instance.character, AFFLICTION_ID) <= 0 then return end

        if ptable.ReturnValue ~= nil and ptable.ReturnValue <= 0 then
            instance.Priority = 91
            return 91
        end
    end,
    Hook.HookMethodType.After
)

-- ============================================================
-- Deep Diver AI Attack Distance Limiter (NFF-Compatible)
-- Patch target: AIObjectiveCombat.UseWeapon
-- Both original Attack() and NFF's copied Attack() eventually call UseWeapon(),
-- so patching here ensures compatibility regardless of NFF installation.
-- ============================================================

local JOB_CONFIGS = {
    ["deep_securityofficer_enemy"] = {
        AttackDistanceLimit = 1100,
        CanReport = false,
        ForceOffensive = true,
        BlockedByAffliction = {
            Identifier = "deep_enemy_attacked_result",
            MinStrength = 0.1,
        },
    },
    ["deep_medicaldoctor_enemy"] = {
        AttackDistanceLimit = 1100,
        CanReport = false,
        BlockedByAffliction = {
            Identifier = "deep_enemy_attacked_result",
            MinStrength = 0.1,
        },
    },
}

-- Precompute squared distances to avoid sqrt per-frame cost
for _, config in pairs(JOB_CONFIGS) do
    if config.AttackDistanceLimit ~= nil then
        config.AttackDistanceLimitSqr = config.AttackDistanceLimit * config.AttackDistanceLimit
    end
end

-- ------------------------------------------------------------
-- GetJobConfig: match character to config, check affliction block
-- ignoreBlockedByAffliction = true 时只匹配 job, 跳过 affliction 阻断.
-- 用于受击报告逻辑: 无论是否处于"刚被攻击"状态, 都不能回退到原版喊人行为.
-- ------------------------------------------------------------
local function GetJobConfig(character, ignoreBlockedByAffliction)
    if character == nil or not character.IsHuman then
        return nil
    end
    for jobId, config in pairs(JOB_CONFIGS) do
        if character:HasJob(jobId) then
            if not ignoreBlockedByAffliction then
                local block = config.BlockedByAffliction
                if block ~= nil then
                    local affliction = character.CharacterHealth:GetAffliction(block.Identifier)
                    if affliction ~= nil and affliction.Strength > block.MinStrength then
                        return nil
                    end
                end
            end
            return config
        end
    end
    return nil
end

-- ------------------------------------------------------------
-- Force offensive combat for deep security jobs
--
-- deep_securityofficer_enemy 是主动战斗 job，强制使用 Offensive。
-- deep_medicaldoctor_enemy 设计为被动防守，保持原版 Defensive 行为：
-- 发现玩家后会使用武器，但会优先退到安全舱室。
-- ------------------------------------------------------------
local FORCE_OFFENSIVE_INTERVAL = 1.0
local lastForceOffensiveTime = 0

Hook.Add("think", "EnemyBattleBehavior_ForceOffensive", function()
    local now = Timer.GetTime()
    if now - lastForceOffensiveTime < FORCE_OFFENSIVE_INTERVAL then
        return
    end
    lastForceOffensiveTime = now

    for _, character in pairs(Character.CharacterList) do
        if character.IsHuman and not character.Removed and not character.IsDead then
            local config = GetJobConfig(character, true)
            if config ~= nil and config.ForceOffensive then
                character.ForceOffensiveCombatBehavior = true
            end
        end
    end
end)

-- ------------------------------------------------------------
-- [PATCH 1] Attack Distance Limiter
-- Target: AIObjectiveCombat.UseWeapon(float deltaTime)
--
-- Why UseWeapon instead of Attack:
--   - Original AIObjectiveCombat.Attack() calls UseWeapon() to fire
--   - No Friendly Fire SIG copies Attack() logic into a Harmony Prefix,
--     which ALSO calls __instance.UseWeapon(deltaTime) internally
--   - Patching UseWeapon intercepts BOTH code paths uniformly
--   - Source: AIObjectiveCombat.cs line 1548, private void UseWeapon(float deltaTime)
-- ------------------------------------------------------------

Hook.Patch(
    "AttackDistanceLimit_UseWeapon",
    "Barotrauma.AIObjectiveCombat",
    "UseWeapon",
    { "System.Single" },
    function(instance, ptable)
        -- instance = AIObjectiveCombat instance
        -- Accessible fields (verified against source):
        --   instance.character       : Character (private field, LuaCs exposes via reflection)
        --   instance.Enemy           : Character (public property)
        --   instance.Weapon          : Item      (public field)
        --   instance.WeaponComponent : ItemComponent (public property)

        local character = instance.character
        local config = GetJobConfig(character)
        if config == nil then
            return
        end

        local limitSqr = config.AttackDistanceLimitSqr
        if limitSqr == nil then
            return
        end

        local enemy = instance.Enemy
        if enemy == nil or enemy.Removed then
            return
        end

        local weapon = instance.Weapon
        if weapon == nil then
            return
        end

        -- Only apply distance limit to ranged weapons.
        -- Melee weapons have engine-level collision constraints and do not need this check.
        local rc = weapon:GetComponentString("RangedWeapon")
            or weapon:GetComponentString("SwitchableRangedWeapon")
        if rc == nil then
            return
        end

        -- Squared distance comparison (avoids math.sqrt overhead)
        local charPos = character.WorldPosition
        local enemyPos = enemy.WorldPosition
        local dx = charPos.X - enemyPos.X
        local dy = charPos.Y - enemyPos.Y

        if dx * dx + dy * dy > limitSqr then
            ptable.PreventExecution = true
        end
    end,
    Hook.HookMethodType.Before
)

-- ------------------------------------------------------------
-- [PATCH 2] Disable Attack Reporting + Force Immediate Counterattack
-- Target: HumanAIController.RespondToAttack(Character, AttackResult, AttackResult?)
-- Not affected by NFF (NFF does not patch RespondToAttack)
-- CanReport 与 BlockedByAffliction 解耦: 受击方永远不喊人/不报告,
-- affliction 只保留解除攻击距离限制的作用 (见 PATCH 1), 两者互不干扰.
-- ------------------------------------------------------------

Hook.Patch(
    "AttackDistanceLimit_NoReport",
    "Barotrauma.HumanAIController",
    "RespondToAttack",
    function(instance, ptable)
        local config = GetJobConfig(instance.Character, true)
        if config == nil then
            return
        end

        if config.CanReport ~= false then
            return
        end

        local attacker = ptable["attacker"]
        if attacker ~= nil and instance:IsFriendly(attacker) then
            return
        end

        ptable.PreventExecution = true

        if instance.Character.IsBot and attacker ~= nil then
            instance:AddCombatObjective(CombatMode.Offensive, attacker, 0)
        end
    end,
    Hook.HookMethodType.Before
)

-- ------------------------------------------------------------
-- [PATCH 3] 保留 ReportProblems
--
-- 不能对 deep_securityofficer_enemy / deep_medicaldoctor_enemy 跳过此方法：
-- ReportProblems 同时负责同舱室入侵者检测，会立即调用
-- AIObjectiveFightIntruders.IsValidTarget 并添加战斗目标。
-- 跳过它会导致敌方 AI 在自家潜艇内看到玩家却不主动攻击，
-- 只进入 Defensive/Patrol 状态远离目标。
-- ------------------------------------------------------------

-- ------------------------------------------------------------
-- [PATCH 4] Combat-only job: lower AIObjectiveFightIntruders target scan rate
-- Target: AIObjectiveFightIntruders.get_TargetUpdateTimeMultiplier
--
-- 原版 AIObjectiveFightIntruders.TargetUpdateTimeMultiplier = 0.2,
-- 配合 job 的 prioritymodifier=100 后, 目标扫描间隔为 0.2 秒 (5 次/秒),
-- 每次都会遍历 Character.CharacterList.
-- 对这两个 deep job 返回 1.0, 将间隔降到 1 秒 (1 次/秒), 减少 80% 扫描.
-- 索敌仍由 SpotEnemies / RespondToAttack 以及已上报的目标驱动.
-- ------------------------------------------------------------
Hook.Patch(
    "CombatJobPerformance_TargetUpdateMultiplier",
    "Barotrauma.AIObjectiveFightIntruders",
    "get_TargetUpdateTimeMultiplier",
    function(instance, ptable)
        local config = GetJobConfig(instance.character, true)
        if config ~= nil then
            return 1.0
        end
        return ptable.ReturnValue
    end,
    Hook.HookMethodType.After
)

-- ------------------------------------------------------------
-- [PATCH 5] Combat-only job: throttle SpotEnemies to about 0.5s
-- Target: HumanAIController.SpotEnemies()
--
-- 原版 enemyCheckInterval = 0.2, 每 0.15~0.25 秒调用一次 SpotEnemies,
-- 每次都会遍历 Character.CharacterList 做视线/距离检测.
-- 对这两个 deep job 用 Lua 侧计时器把实际扫描间隔限制到 0.5 秒,
-- 原版调用节拍不变, 只在窗口内跳过原方法.
-- 注意: 原版调用节拍有 0.75~1.25 的随机抖动, 实际间隔约 0.5~0.65 秒.
-- ------------------------------------------------------------
local SPOT_ENEMIES_INTERVAL = 0.5
local spotEnemiesLastTime = {}

Hook.Patch(
    "CombatJobPerformance_SpotEnemiesThrottle",
    "Barotrauma.HumanAIController",
    "SpotEnemies",
    function(instance, ptable)
        local character = instance.Character
        local config = GetJobConfig(character, true)
        if config == nil then
            return
        end
        local now = Timer.Time
        local last = spotEnemiesLastTime[character.ID]
        if last ~= nil and now - last < SPOT_ENEMIES_INTERVAL then
            ptable.PreventExecution = true
            return
        end
        spotEnemiesLastTime[character.ID] = now
    end,
    Hook.HookMethodType.Before
)

Hook.Add("roundStart", "EnemyBattleBehavior.ResetSpotEnemiesThrottle", function()
    spotEnemiesLastTime = {}
end)

-- ============================================================
-- 以下模块由原 HumanAiFleeGrenade / HumanAiVision / AIRandomWeapon 合并而来
-- 仅服务端/单机加载由文件顶部统一守卫，内部不再重复判断
-- ============================================================

-- ------------------------------------------------------------
-- HumanAiFleeGrenade: AI 强制逃离已激活的威胁手雷 (deep_ai_escape 标签)
--
-- 任意人类 AI (HumanAIController) 与"已激活"的带标签威胁物品距离不超过
-- detectionRange 时, 每帧强制覆写其移动向量使其远离该物品, 优先级高于一切
-- AI 目标; 威胁消失后原版 AI 下一帧自动接管, 无状态污染。
-- 已激活判定: condition < activeThreshold (与物品自身告警阈值一致)。
--
-- 实现要点:
--   1. item.created / item.removed 增量跟踪带 deep_ai_escape 标签的实例,
--      不每帧全量遍历 Item.ItemList。
--   2. loaded / roundStart 时全扫一次重建注册表 (覆盖加载前已存在实例)。
--   3. Hook.Patch 挂在 HumanAIController.Update 之后: 该方法内部已完成本帧
--      移动决策, 补丁内写入 TargetMovement 即为该帧最终生效值。
--   4. 双节流: 全局激活列表刷新 + 每 AI 重新评估, 每帧仅 O(1) 查表。
--   5. 容器/物品栏内的手雷坐标沿 ParentInventory.Owner 链上溯到持有者。
--   6. 逃离期间通过 UseWeapon Before 补丁抑制开火, 非逃离态零动作。
-- ------------------------------------------------------------
do
    local MOD_NAME = "HumanAiFleeGrenade"

    local CONFIG = {
        -- 感知半径 (世界像素)
        detectionRange = 1300,
        -- condition < 该值视为已激活
        activeThreshold = 90,
        -- 全局激活列表刷新周期 (秒)
        refreshInterval = 0.2,
        -- 每 AI 重新评估周期 (秒, 与原版敌人检测节奏一致)
        recheckInterval = 0.2,
        -- 调试日志开关
        debug = false,
    }

    -- 目标物品标签: 携带该标签的物品均视为威胁源。
    -- 判定走 Item.HasTag(Identifier) (tags ∪ Prefab.Tags 的哈希查找, O(1) 零分配),
    -- 不使用 ItemPrefab.Tags.Contains (该成员未注册到 MoonSharp, Lua 不可访问)
    local TARGET_TAG = "deep_ai_escape"

    local Log = AfflictionHelper.CreateLogger(MOD_NAME)
    local LogDebug = AfflictionHelper.CreateDebugLogger(MOD_NAME, function() return CONFIG.debug end)

    -- 感知半径平方 (BuildConfig 中赋值)
    local sqrRange = 0.0

    -- 全局激活列表刷新计时
    local lastRefreshTime = 0.0

    -- 物品注册表: 键为带目标标签的物品实例
    local trackedGrenades = {}

    -- 目标标签的 Identifier 实例
    local targetTagId = nil

    -- 激活列表: 数组, 元素为复用的坐标缓存 { x, y, holder }
    local activeGrenades = {}

    -- 每 AI 逃离状态: 弱键表, 元素 { fleeing, fleeX, fleeY, nextRecheck }
    local aiState = setmetatable({}, { __mode = "k" })

    -- 朝向枚举: Barotrauma.Direction 不在 LuaCs 默认枚举表内, 需自行创建
    local Direction = nil

    local function BuildConfig()
        if type(CONFIG.detectionRange) ~= "number" or CONFIG.detectionRange <= 0 then
            CONFIG.detectionRange = 1200
            Log("Invalid detectionRange, reset to 1200")
        end
        if type(CONFIG.activeThreshold) ~= "number" then
            CONFIG.activeThreshold = 90
            Log("Invalid activeThreshold, reset to 90")
        end
        if type(CONFIG.refreshInterval) ~= "number" or CONFIG.refreshInterval <= 0 then
            CONFIG.refreshInterval = 0.2
            Log("Invalid refreshInterval, reset to 0.2")
        end
        if type(CONFIG.recheckInterval) ~= "number" or CONFIG.recheckInterval <= 0 then
            CONFIG.recheckInterval = 0.2
            Log("Invalid recheckInterval, reset to 0.2")
        end
        sqrRange = CONFIG.detectionRange * CONFIG.detectionRange
    end

    -- 解析激活手雷的世界坐标与归属角色 (归属角色用于自持守卫, 防止逃离自身造成零向量)
    local function ResolvePosition(item)
        local current = item
        while current.ParentInventory ~= nil do
            local invOwner = current.ParentInventory.Owner
            if invOwner == nil then break end
            if LuaUserData.IsTargetType(invOwner, "Barotrauma.Character") then
                local pos = invOwner.WorldPosition
                return pos.X, pos.Y, invOwner
            end
            current = invOwner
        end
        local pos = current.WorldPosition
        return pos.X, pos.Y, nil
    end

    -- 重建激活列表: 仅收录 condition 低于阈值的存活实例, 坐标缓存复用避免每周期分配
    local function RefreshActiveGrenades()
        local count = 0
        for item in pairs(trackedGrenades) do
            if item.Removed then
                -- 安全网: item.removed 未触发时清理残留项
                trackedGrenades[item] = nil
            elseif item.Condition < CONFIG.activeThreshold then
                count = count + 1
                local entry = activeGrenades[count]
                if entry == nil then
                    entry = {}
                    activeGrenades[count] = entry
                end
                entry.x, entry.y, entry.holder = ResolvePosition(item)
            end
        end
        for i = #activeGrenades, count + 1, -1 do
            activeGrenades[i] = nil
        end
    end

    -- 重新评估单个 AI 的逃离向量: 汇总感知范围内全部威胁的加权方向, 归一化后乘奔跑速度
    local function RecheckCharacter(character, state)
        local pos = character.WorldPosition
        local px, py = pos.X, pos.Y
        local dirX, dirY = 0.0, 0.0
        local threat = false

        for i = 1, #activeGrenades do
            local entry = activeGrenades[i]
            if entry.holder ~= character then
                local dx, dy = px - entry.x, py - entry.y
                local distSq = dx * dx + dy * dy
                if distSq <= sqrRange then
                    threat = true
                    local dist = math.sqrt(distSq)
                    -- 距离越近权重越高 (1 - dist/range); 零距离时方向退化, 跳过累加
                    if dist > 0.001 then
                        local weight = 1.0 - dist / CONFIG.detectionRange
                        dirX = dirX + (dx / dist) * weight
                        dirY = dirY + (dy / dist) * weight
                    end
                end
            end
        end

        if not threat then
            if state.fleeing then
                state.fleeing = false
                LogDebug("Flee end: " .. character.Name)
            end
            return
        end

        local lenSq = dirX * dirX + dirY * dirY
        -- 方向完全退化 (如威胁相互抵消) 时保持上一次向量, 不做切换
        if lenSq < 1e-6 then return end

        local len = math.sqrt(lenSq)
        local speed = character.AnimController:GetCurrentSpeed(true)
        state.fleeX = dirX / len * speed
        state.fleeY = dirY / len * speed
        if not state.fleeing then
            state.fleeing = true
            LogDebug("Flee start: " .. character.Name)
        end
    end

    -- 每帧覆写移动向量与朝向: 面向威胁方向倒退撤离
    local function ApplyFlee(character, state)
        local anim = character.AnimController
        anim.TargetMovement = Vector2(state.fleeX, state.fleeY)
        anim.TargetDir = state.fleeX < 0 and Direction.Right or Direction.Left
    end

    local function TrackItem(item)
        if trackedGrenades[item] ~= nil then return end
        if not item:HasTag(targetTagId) then return end
        trackedGrenades[item] = true
    end

    -- 初始扫描/回合重建: 清空注册表与全部运行时状态后全扫一次 Item.ItemList
    local function ScanExistingItems()
        for item in pairs(trackedGrenades) do
            trackedGrenades[item] = nil
        end
        for character in pairs(aiState) do
            aiState[character] = nil
        end
        for i = #activeGrenades, 1, -1 do
            activeGrenades[i] = nil
        end
        lastRefreshTime = 0.0
        for _, item in pairs(Item.ItemList) do
            TrackItem(item)
        end
    end

    local HumanAIControllerStatic = AfflictionHelper.Static.HumanAIController
    Direction = LuaUserData.CreateEnumTable("Barotrauma.Direction")
    local IdentifierStatic = AfflictionHelper.Static.Identifier
    targetTagId = IdentifierStatic(TARGET_TAG)

    -- 增量跟踪: 覆盖回合内新产出的目标实例
    Hook.Add("item.created", MOD_NAME .. ".TrackItem", function(item)
        TrackItem(item)
    end)

    Hook.Add("item.removed", MOD_NAME .. ".UntrackItem", function(item)
        trackedGrenades[item] = nil
    end)

    Hook.Add("loaded", MOD_NAME .. ".ScanLoaded", function()
        ScanExistingItems()
    end)

    Hook.Add("roundStart", MOD_NAME .. ".ScanRoundStart", function()
        ScanExistingItems()
    end)

    -- 开火抑制补丁: 逃离期间禁止武器使用 (与上方 EnemyBattleBehavior 的
    -- UseWeapon 限射补丁互不干扰, 非逃离态直接放行)
    Hook.Patch(MOD_NAME .. ".SuppressFire", "Barotrauma.AIObjectiveCombat", "UseWeapon", { "System.Single" },
    function(instance, ptable)
        local character = instance.character
        local state = character ~= nil and aiState[character] or nil
        if state ~= nil and state.fleeing then
            ptable.PreventExecution = true
        end
    end, Hook.HookMethodType.Before)

    -- 主补丁: 在 HumanAIController.Update 之后执行, 覆写结果为该帧最终生效移动
    -- 参数类型必须显式给出 (Update(Single)), 空表会被解析为无参 Update() 而找不到方法
    Hook.Patch(MOD_NAME .. ".ForceFlee", "Barotrauma.HumanAIController", "Update", { "System.Single" },
    function(instance, ptable)
        local character = instance.Character
        -- 镜像原版 Update 顶部守卫: 移除/死亡/失能/禁用 AI 的角色不处理
        if HumanAIControllerStatic.DisableCrewAI
            or character == nil
            or character.Removed
            or character.IsDead
            or character.IsIncapacitated then
            return
        end

        -- 全局激活列表刷新 (节流)
        local now = Timer.GetTime()
        if now - lastRefreshTime >= CONFIG.refreshInterval then
            lastRefreshTime = now
            RefreshActiveGrenades()
        end

        local state = aiState[character]
        if state == nil then
            state = { fleeing = false, fleeX = 0.0, fleeY = 0.0, nextRecheck = 0.0 }
            aiState[character] = state
        end

        -- 快速路径: 无激活手雷且未在逃离, 零开销返回
        if #activeGrenades == 0 and not state.fleeing then
            return
        end

        -- 节流重评逃离向量
        if now >= state.nextRecheck then
            state.nextRecheck = now + CONFIG.recheckInterval
            RecheckCharacter(character, state)
        end

        -- 每帧覆写 (逃离中)
        if state.fleeing then
            ApplyFlee(character, state)
        end
    end, Hook.HookMethodType.After)

    BuildConfig()
    Log("Initialized | Range=" .. CONFIG.detectionRange
        .. " | ActiveThreshold=" .. CONFIG.activeThreshold
        .. " | Tag=" .. TARGET_TAG)
end

-- ------------------------------------------------------------
-- HumanAiVision: 敌对 HumanAI 只有身体朝向目标时才能发现并锁定玩家
--
-- 原版问题:
--   1) ReportProblems 遍历 Character.GetVisibleHulls, 无条件包含 CurrentHull,
--      且 AIObjectiveFightIntruders.IsValidTarget 没有朝向/视线检查, 同舱室内
--      360 度都能发现玩家。
--   2) SpotEnemies 用头部朝向锥形判定, 身体背对时头部仍可通过锥形。
--   3) 目标建立后 Attack 只校验视线, 不校验朝向。
--
-- 本模块只在"目标获取"阶段增加身体朝向门控, 不修改 CanSeeTarget 全局语义:
--   A. AIObjectiveFightIntruders.IsValidTarget Before: 覆盖同舱室/名单扫描路径。
--   B. SpotEnemies Before/After 维护调用上下文, Character.CanSeeTarget After
--      仅在该上下文内把结果置为 false。
-- 不影响: RespondToAttack (被背后射击仍会反击)、战斗瞄准、友方 AI 与友好 NPC,
--   以及对怪物/敌方 NPC 的探测。
-- ------------------------------------------------------------
do
    local MOD_NAME = "HumanAiVision"

    local CONFIG = {
        Enabled = true,
        -- 总视野角(度); 半角 = 该值的一半。180 度 = 整个前向半平面均可发现,
        -- 此时 cos²(半角) 趋近 0, 判定退化为 dx * Dir > 0 (正后方仍不可见)。
        TotalFovDegrees = 180,
        -- true 时玩家队伍 AI 也受同样限制; 默认 false, 避免削弱己方 AI。
        AffectPlayerTeamAI = false,
        Debug = false,
    }

    local COS_HALF_FOV = math.cos(math.rad(CONFIG.TotalFovDegrees * 0.5))
    local COS_HALF_SQ = COS_HALF_FOV * COS_HALF_FOV

    -- HumanAIController.IsFriendly 是 public static, 需通过静态表访问
    local HumanAIControllerStatic = AfflictionHelper.Static.HumanAIController

    local Log = AfflictionHelper.CreateLogger(MOD_NAME)

    -- SpotEnemies 调用上下文深度: 只在 SpotEnemies 执行期间收紧 CanSeeTarget。
    -- 使用计数而非 userdata 相等比较, 避免 MoonSharp 包装对象的相等语义差异。
    local spotDepth = 0
    local spotSeer

    local function IsCharacterLike(obj)
        return obj ~= nil and LuaUserData.HasMember(obj, "IsHuman")
    end

    -- 作用域: 只限制"敌对 HumanAI 对玩家队伍角色"的探测。
    -- 玩家队友 AI 默认不受限; 友好 NPC/同队角色经 IsFriendly 排除。
    local function IsScopedPair(seer, target)
        if not CONFIG.Enabled then return false end
        if not IsCharacterLike(seer) or not seer.IsHuman then return false end
        if not IsCharacterLike(target) or not target.IsHuman then return false end
        if not target.IsOnPlayerTeam then return false end
        if seer.IsOnPlayerTeam and not CONFIG.AffectPlayerTeamAI then return false end
        if HumanAIControllerStatic.IsFriendly(seer, target, false, false) then return false end
        return true
    end

    -- 身体朝向 FOV 判定(水平前向半平面 + 半角), 不使用开方。
    -- Dir 为 Ragdoll.Dir(1 或 -1), 与 PhysicsBody.TransformedRotation 的朝向定义一致。
    local function IsInBodyFov(seer, target)
        local anim = seer.AnimController
        if anim == nil then return true end
        local seerPos = seer.WorldPosition
        local targetPos = target.WorldPosition
        local dx = targetPos.X - seerPos.X
        local dy = targetPos.Y - seerPos.Y
        local forwardDot = dx * anim.Dir
        if forwardDot <= 0.0 then return false end
        return forwardDot * forwardDot >= COS_HALF_SQ * (dx * dx + dy * dy)
    end

    -- SpotEnemies 上下文进入/退出
    local function OnSpotEnemiesBefore(instance, ptable)
        local character = instance.Character
        if character == nil then return end
        spotSeer = character
        spotDepth = spotDepth + 1
    end

    local function OnSpotEnemiesAfter(instance, ptable)
        spotDepth = spotDepth - 1
        if spotDepth <= 0 then
            spotDepth = 0
            spotSeer = nil
        end
    end

    -- 仅在 SpotEnemies 内部调用 CanSeeTarget 时收紧结果, 不改变其它调用方(含战斗瞄准)。
    local function OnCanSeeTargetAfter(instance, ptable)
        if spotDepth <= 0 or spotSeer == nil then return end
        local target = ptable["target"]
        if ptable.ReturnValue == false then return end
        if not IsScopedPair(spotSeer, target) then return end
        if IsInBodyFov(spotSeer, target) then return end
        ptable.ReturnValue = false
        if CONFIG.Debug then
            Log("SpotEnemies blocked: " .. spotSeer.Name .. " -> " .. target.Name)
        end
    end

    -- 同舱室/名单扫描路径的 FOV 门控。
    -- Before 钩子需同时设置 PreventExecution 与 ReturnValue, LuaPatcherService 才会跳过原方法。
    local function OnIsValidTargetBefore(instance, ptable)
        local target = ptable["target"]
        local character = ptable["character"]
        if target == nil or character == nil then return end
        if not IsScopedPair(character, target) then return end
        if IsInBodyFov(character, target) then return end
        ptable.PreventExecution = true
        ptable.ReturnValue = false
        if CONFIG.Debug then
            Log("IsValidTarget blocked: " .. character.Name .. " -> " .. target.Name)
        end
        return false
    end

    -- SpotEnemies 无参数, 使用不带 parameterTypes 的重载注册
    Hook.Patch(MOD_NAME .. ".SpotEnemies.Before",
        "Barotrauma.HumanAIController", "SpotEnemies",
        OnSpotEnemiesBefore, Hook.HookMethodType.Before)
    Hook.Patch(MOD_NAME .. ".SpotEnemies.After",
        "Barotrauma.HumanAIController", "SpotEnemies",
        OnSpotEnemiesAfter, Hook.HookMethodType.After)

    -- CanSeeTarget 不带 parameterTypes 注册: LuaCs 类型解析器无法解析接口类型
    -- Barotrauma.ISpatialEntity (ResolveMethod 会抛 invalid parameter type);
    -- 该方法在 Character 中仅此一个重载, 按名称解析无歧义。
    Hook.Patch(MOD_NAME .. ".CanSeeTarget.After",
        "Barotrauma.Character", "CanSeeTarget",
        OnCanSeeTargetAfter, Hook.HookMethodType.After)

    Hook.Patch(MOD_NAME .. ".IsValidTarget.Before",
        "Barotrauma.AIObjectiveFightIntruders", "IsValidTarget",
        { "Barotrauma.Character", "Barotrauma.Character", "System.Boolean" },
        OnIsValidTargetBefore, Hook.HookMethodType.Before)

    Log("patches applied | FOV=" .. tostring(CONFIG.TotalFovDegrees)
        .. " | AffectPlayerTeamAI=" .. tostring(CONFIG.AffectPlayerTeamAI))
end

-- ------------------------------------------------------------
-- AIRandomWeapon: AI 在战斗中每隔固定时间随机切换另一把武器
--
-- 实现原理:
--   Hook.Patch (After) on AIObjectiveCombat.TryArm (引擎每秒调用的武器装备方法):
--       TryArm 先按引擎逻辑赋值 instance.Weapon, After hook 再恢复随机选择。
--       - 达到 SwitchInterval 时从物品栏收集武器并随机切换
--       - TryArm 返回 false 时清除 chosenWeapons, 让引擎下次自行选择
--       - 记录武器失效(移除/不在物品栏)时清除记录
--   Weapon setter 公开, 自动清空 _weaponComponent 缓存。
--
-- 多人同步: AIObjectiveCombat 仅服务端执行, 补丁仅在服务端 AI 逻辑中触发,
--   无需额外角色扫描或客户端守卫。
-- ------------------------------------------------------------
do
    local MOD_NAME = "AIRandomWeapon"

    local Config = {
        Debug = false,
        SwitchInterval = 4,     -- 武器切换间隔(秒)
        MinWeaponCount = 2,     -- 触发切换的最少武器数
        MinWeaponPriority = 30, -- 最低武器优先级, CombatPriority低于此值的武器不会被随机到
        PriorityWeaponThreshold = 1000, -- 优先武器阈值, CombatPriority超过此值的武器优先使用, 不会切换到其他武器
        CleanupInterval = 30,   -- 清理过期记录的间隔(秒)
    }

    -- 每个角色的上次切换时间
    local switchTimers = {}

    -- 每个角色当前被选择的随机武器 (用于在 TryArm After hook 中强制恢复)
    local chosenWeapons = {}

    -- 上次清理时间
    local lastCleanupTime = 0

    -- 武器组件类型列表 (按引擎 GetWeaponComponent 优先级排序, 命中即停止遍历)
    local WEAPON_COMPONENT_TYPES = {
        "RangedWeapon",
        "MeleeWeapon",
        "RepairTool",
        "Holdable",
    }

    local Log = AfflictionHelper.CreateLogger(MOD_NAME)

    -- 从物品栏收集所有 CombatPriority > 0 的武器
    -- 返回: { {item=Item, priority=float}, ... }
    local function CollectWeapons(character)
        local result = {}
        local inventory = character.Inventory
        if inventory == nil then return result end

        for item in inventory.AllItemsMod do
            if item == nil or item.Removed then goto continue_item end

            for _, compType in ipairs(WEAPON_COMPONENT_TYPES) do
                local comp = item.GetComponentString(compType)
                if comp ~= nil then
                    local priority = comp.CombatPriority
                    if priority >= Config.MinWeaponPriority then
                        result[#result + 1] = { item = item, priority = priority }
                    end
                    break
                end
            end

            ::continue_item::
        end

        return result
    end

    -- 清理已移除/死亡角色的记录
    local function CleanupTimers(currentTime)
        if currentTime - lastCleanupTime < Config.CleanupInterval then return end
        lastCleanupTime = currentTime

        local staleKeys = {}
        for character, _ in pairs(switchTimers) do
            if character.Removed or character.IsDead then
                staleKeys[#staleKeys + 1] = character
            end
        end
        for _, key in ipairs(staleKeys) do
            switchTimers[key] = nil
            chosenWeapons[key] = nil
        end
    end

    local function ProcessCharacter(character, currentObjective, currentTime)
        if not character.IsHuman or not character.IsBot then return end
        if character.IsDead or character.Removed then return end

        local previousChoice = chosenWeapons[character]
        if previousChoice ~= nil then
            local inventory = character.Inventory
            if previousChoice.Removed or inventory == nil or not inventory.Contains(previousChoice) then
                chosenWeapons[character] = nil
                previousChoice = nil
            end
        end

        -- 检查切换冷却
        local lastTime = switchTimers[character]
        if lastTime ~= nil and currentTime - lastTime < Config.SwitchInterval then
            if previousChoice ~= nil then currentObjective.Weapon = previousChoice end
            return
        end

        -- 收集可用武器
        local weapons = CollectWeapons(character)
        if #weapons < Config.MinWeaponCount then
            if previousChoice ~= nil then currentObjective.Weapon = previousChoice end
            return
        end

        -- TryArm 已经先按引擎逻辑设置 Weapon; 若已有随机选择, 它才是实际当前武器.
        local currentWeapon = previousChoice or currentObjective.Weapon

        -- 检查是否存在优先武器 (CombatPriority > PriorityWeaponThreshold)
        -- 若存在, 则锁定该武器, 不进行随机切换
        for _, entry in ipairs(weapons) do
            if entry.priority > Config.PriorityWeaponThreshold then
                -- 锁定优先武器; 若此前随机选择的就是它, 保留记录无需清理
                currentObjective.Weapon = entry.item
                if currentWeapon ~= entry.item then
                    chosenWeapons[character] = nil
                    if Config.Debug then
                        Log(character.Name .. " locked to priority weapon " .. tostring(entry.item.Name) .. " (priority: " .. entry.priority .. ")")
                    end
                end
                return
            end
        end

        -- 从可用武器中排除当前武器, 构建候选列表
        local candidates = {}
        for _, entry in ipairs(weapons) do
            if currentWeapon == nil or entry.item ~= currentWeapon then
                candidates[#candidates + 1] = entry
            end
        end

        if #candidates == 0 then
            if previousChoice ~= nil then currentObjective.Weapon = previousChoice end
            return
        end

        -- 随机选择一把武器
        local selected = candidates[math.random(1, #candidates)]

        -- 赋值新武器 (Weapon setter 自动清空 _weaponComponent 缓存)
        currentObjective.Weapon = selected.item

        -- 记录切换时间和选择的武器
        switchTimers[character] = currentTime
        chosenWeapons[character] = selected.item

        if Config.Debug then
            Log(character.Name .. " switched to " .. tostring(selected.item.Name) .. " (priority: " .. selected.priority .. ")")
        end
    end

    -- TryArm() 无参数, 签名简单:
    --   - TryArm 返回 false (武器选择失败) 时清除 chosenWeapons 记录
    --   - 其它情况执行定时随机切换, 并在冷却期内强制恢复随机武器
    Hook.Patch(
        MOD_NAME .. ".GuardWeaponChoice",
        "Barotrauma.AIObjectiveCombat",
        "TryArm",
        {},
        function(instance, ptable)
            local currentTime = Timer.GetTime()
            CleanupTimers(currentTime)

            local character = instance.character
            if character == nil then return end

            if ptable.ReturnValue == false then
                local hadChoice = chosenWeapons[character] ~= nil
                chosenWeapons[character] = nil
                if hadChoice and Config.Debug then
                    Log("TryArm returned false, cleared choice for " .. character.Name)
                end
                return
            end

            ProcessCharacter(character, instance, currentTime)
        end,
        Hook.HookMethodType.After
    )

    Log("Initialized | SwitchInterval=" .. Config.SwitchInterval .. "s | MinWeaponCount=" .. Config.MinWeaponCount .. " | MinWeaponPriority=" .. Config.MinWeaponPriority .. " | PriorityWeaponThreshold=" .. Config.PriorityWeaponThreshold)
end
