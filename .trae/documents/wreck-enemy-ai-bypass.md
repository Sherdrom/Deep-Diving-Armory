# 残骸敌人 AI 检测绕过（Lua）实施计划

## 摘要

让残骸内的人类敌人 NPC 获得与哨站敌人一致的 AI 行为：全船巡逻 + 看到玩家立即开战。
方案为纯 Lua（Hook.Patch + think 钩子），绕过游戏源码中对残骸（`SubmarineInfo.IsWreck`）的两处硬编码排除；C# Harmony 补丁仅作为 LuaCs 反射不可用时的备选（默认不实施）。

## 现状分析（源码依据）

### 阻断点 1：残骸内不巡逻

[AIObjectiveIdle.cs#L486](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Characters/AI/Objectives/AIObjectiveIdle.cs#L486)，`FindTargetHulls()`（private 方法）：

```csharp
if (hull.Submarine.Info.IsRuin || hull.Submarine.Info.IsWreck) { continue; }
```

巡逻由 `AIObjectiveIdle` 收集可用舱室（`targetHulls`/`hullWeights` 两个 private 字段）驱动。残骸船体被排除 → 列表永远为空 → NPC 原地站立。
后续流程（`Act()` L253-280 选舱室寻路）无需绕过，只要列表被填充即自动恢复。

可行性已验证：残骸潜艇 `TeamID` 默认 `CharacterTeamType.None`（[Submarine.cs#L28](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Map/Submarine.cs#L28)），敌对 NPC 也是 None，`IsOnFriendlyTeam(None, None)` 返回 true（[Character.cs#L6754](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Characters/Character.cs#L6754)），`Act()` 中的 `IsSuitableSubmarine` 复检（同潜艇分支）可通过。

### 阻断点 2：残骸内不主动索敌

[HumanAIController.cs#L510-L519](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Characters/AI/HumanAIController.cs#L510-L519)，`Update()` 内联门禁：

```csharp
if (Character.Submarine != null && (...) && !Character.Submarine.Info.IsWreck)
{ ReportProblems(); }
```

`ReportProblems()`（protected，无参数）承担：遍历可见舱室发现入侵者 → `AddCombatObjective`（立即开战，[L1176-L1184](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Characters/AI/HumanAIController.cs#L1176-L1184)）+ `AddTargets<AIObjectiveFightIntruders>`（上报目标）。
`AIObjectiveFightIntruders` 的自动扫描受 `RequireReports` 限制（[AIObjectiveLoop.cs#L204-L209](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Characters/AI/Objectives/AIObjectiveLoop.cs#L204-L209)），非命令目标必须先被 ReportProblems 上报。mod 的敌人 job `deep_securityofficer_enemy` 已自带 `fightintruders` 自治目标（[deep_jobs.xml#L17-L19](file:///e:/SteamLibrary/steamapps/common/Barotrauma/LocalMods/Deep-Diving-Armory/NPC/deep_jobs.xml#L17-L19)），所以只要 ReportProblems 恢复运行，索敌链路完整闭合——这正是哨站 ghost 正常工作的原因。
`ReportProblems()` 自包含（不依赖 Update 上下文/timer），可在 think 钩子中直接调用；原版调用节奏 `reportProblemsInterval = 1.0f`（[HumanAIController.cs#L84](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Characters/AI/HumanAIController.cs#L84)）。

### LuaCs 可行性先例（[EnemyBattleBehavior.lua](file:///e:/SteamLibrary/steamapps/common/Barotrauma/LocalMods/Deep-Diving-Armory/Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua)）

- Hook.Patch private 方法：`AIObjectiveCombat.UseWeapon`（L220-273）
- 反射读 private 字段：`instance.character`（L233）
- `LuaUserData.MakePropertyAccessible`（L114-115）
- think 钩子 1 秒扫描（L84-110）、枚举全局使用（`CombatMode.Offensive` L303）
- 直接调用 private 方法：`instance:AddCombatObjective(...)`（L303）

## 方案设计

### 变更 1：新建 `Lua/Scripts/PeachTechnology/WreckEnemyPatrol.lua`

作用域（两处共用，提前返回式判断）：`SERVER` 且角色满足
`IsHuman` + `TeamID == CharacterTeamType.None`（敌对）+ `not IsOnPlayerTeam` + `Submarine.Info.IsWreck`。
不限定具体任务/事件，所有残骸内敌对人类一律生效；玩家船员（Team1）、护航 FriendlyNPC 均不受影响。

#### Part A：索敌恢复（think 钩子，1 秒节流 = 原版节奏）

```lua
if not SERVER and Game.IsMultiplayer then return end

local HUMAN_AI = LuaUserData.RegisterType("Barotrauma.HumanAIController")
LuaUserData.MakeMethodAccessible(HUMAN_AI, "ReportProblems")

local CHECK_INTERVAL = 1.0  -- 对齐原版 reportProblemsInterval
local lastCheckTime = 0

Hook.Add("think", "WreckEnemyReportProblems", function()
    local now = Timer.GetTime()
    if now - lastCheckTime < CHECK_INTERVAL then return end
    lastCheckTime = now

    for _, character in pairs(Character.CharacterList) do
        if character ~= nil and not character.Removed
            and character.IsHuman
            and character.TeamID == CharacterTeamType.None
            and not character.IsOnPlayerTeam
            and character.AIController ~= nil then
            local sub = character.Submarine
            if sub ~= nil and sub.Info ~= nil and sub.Info.IsWreck then
                character.AIController:ReportProblems()
            end
        end
    end
end)
```

#### Part B：残骸巡逻恢复（IsWreck 窗口 spoof，实施修订版）

> 实施修订：原方案（After 补丁回填 `targetHulls`）运行时报 `attempt to compare nil with number`——MoonSharp 会把未注册的 `List<T>` 自动转换为 Lua 表（1 基索引），`.Count` 为 nil、`.Add` 不存在，且修改 Lua 表无法写回 C# 字段（同 [SpinningBarrels.lua#L128](file:///e:/SteamLibrary/steamapps/common/Barotrauma/LocalMods/Deep-Diving-Armory/Lua/Scripts/PeachTechnology/SpinningBarrels.lua#L128) 既有先例）。

现行方案：三补丁配合，让**原版逻辑自行填充**列表，零反射写回：

```lua
local BYPASS_WRECK_CHECK = false

-- 窗口期内所有 IsWreck 查询返回 false -> 原版 FindTargetHulls (L486) 不再排除残骸船体
Hook.Patch("Barotrauma.SubmarineInfo", "get_IsWreck", function(instance, ptable)
    if BYPASS_WRECK_CHECK then
        ptable.PreventExecution = true
        return false
    end
end, Hook.HookMethodType.Before)

-- 仅对身处残骸的敌对NPC开启窗口
Hook.Patch("Barotrauma.AIObjectiveIdle", "FindTargetHulls", function(instance)
    if IsWreckHostile(instance.character) then
        BYPASS_WRECK_CHECK = true
    end
end, Hook.HookMethodType.Before)

Hook.Patch("Barotrauma.AIObjectiveIdle", "FindTargetHulls", function()
    BYPASS_WRECK_CHECK = false
end, Hook.HookMethodType.After)
```

设计说明：
- `IsWreck` 是表达式属性（[SubmarineInfo.cs#L184](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Map/SubmarineInfo.cs#L184)，`Type == SubmarineType.Wreck`），编译为 `get_IsWreck()` 可 patch；`PreventExecution + return false` 覆写 bool 返回值为已验证模式（EnemyBattleBehavior.lua L117-131）。
- 标记仅在 `FindTargetHulls` 的 C# 执行期间为 true：该函数同步调用、无递归，After 补丁保证每次调用后必然复位，无跨巡回泄漏。
- 窗口外的所有 `IsWreck` 消费点（SpawnAction 任务残骸定位、打捞任务、声纳等）完全不受影响。
- 选房/寻路/权重（远距偏好、水面系数、天花板过滤、UnsafeHulls）全部走原版代码，行为与哨站巡逻完全一致。
- 无 pcall、无表情符号、调试信息纯文本（遵循项目规则）。

### 变更 2：注册脚本 `Lua/Autorun/init.lua`

在文件末尾"桃子科技"区的服务端守卫块（L129-135 风格）追加：

```lua
if SERVER or not Game.IsMultiplayer then
    dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/WreckEnemyPatrol.lua")--残骸内敌对NPC巡逻与索敌恢复(服务端)
end
```

## 决策与假设

| 决策点 | 结论 | 依据 |
|---|---|---|
| 作用域 | 所有残骸内敌对人类（TeamID None），不做事件级标记 | 用户诉求是"跳过残骸检测"通用能力；与 ghost 哨站行为对齐 |
| 索敌方案 | Lua 恢复 ReportProblems，而非 event.xml 打 `deep_hunting_order_detect` | Lua 为用户指定优先；且该 affliction 依赖 EnemyBattleBehavior 顺序链，本方案直接复用原版链路 |
| 巡逻方案 | IsWreck 窗口 spoof（实施修订），让原版自行填充目标列表 | MoonSharp 自动转换 List<T> 为 Lua 表，无法写回私有字段；窗口 spoof 零反射、行为与哨站巡逻完全一致 |
| 上轮讨论的 event.xml 索敌标记 | 不实施（可选增强，不在本次范围） | ReportProblems 恢复后原版链路已完整 |
| C# 备选 | 仅当验证阶段 LuaCs 反射失败时提供 Harmony 插件源码 | 用户指示"实在不行就cs" |

## 验证步骤

1. **加载**：debug 模式启动游戏，确认服务器日志无 Lua 报错（重点：`MakeMethodAccessible` 与 `get_IsWreck` 补丁是否注册成功）。
2. **巡逻**：单人战役接 `deep_meet_on_the_battleground`（兵戎相见）任务，抵达残骸后等待 30 秒以上，观察分离主义敌人是否在舱室间移动（不再原地站立）。
3. **索敌**：玩家进入残骸（有舱室覆盖区域），敌人应在视野内直接开火/上报入侵者；`deep_securityofficer_enemy` 职业敌人应持续追击。
4. **调试片段**（F3 控制台执行，验证列表填充）：
   ```lua
   for _,c in pairs(Character.CharacterList) do
     if c.IsHuman and c.Submarine and c.Submarine.Info.IsWreck and c.AIController then
       local idle = c.AIController.ObjectiveManager:GetObjective(Barotrauma.AIObjectiveIdle)
       print(c.Name, idle and idle.targetHulls.Count or "no-idle")
     end
   end
   ```
5. **回归**：哨站强化事件（ghost/联盟）敌人行为不变；残骸内玩家船员 bot（Team1）行为不变；残骸打捞任务的船员 bot 巡逻/报修逻辑不变。
6. **多人**：开本地服务器 + 客户端进入同一巡回，重复步骤 2-3；换巡回后再验证一次（无持久状态，预期天然正常）。

## C# 备选方案（仅验证失败时实施）

若 `MakeFieldAccessible`/`MakeMethodAccessible` 在当前 LuaCs 版本不可用，提供 BepInEx + Harmony 插件源码（不编译直接交付）：

- `[HarmonyPatch(typeof(AIObjectiveIdle), "FindTargetHulls")]` postfix：与 Part B 相同逻辑，直接写 `__instance.targetHulls/hullWeights`。
- `[HarmonyPatch(typeof(HumanAIController), "Update")]` 或等价 think 替代：与 Part A 相同逻辑，直接调用 `__instance.ReportProblems()`。
