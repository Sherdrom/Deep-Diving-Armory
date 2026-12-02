# 战场残骸清理（尸体/敌人抑制）实施计划

## 摘要

用 Lua 让 `wreckTags="deep_meet_on_the_battleground"` 的残骸不再生成原版尸体与敌人。
答案：**可行**。残骸的"尸体"与"敌人"全部来自两处原版机制，均有公共可 patch 的单一入口：

1. **尸体**：`Level.SpawnCorpses()`（[Level.cs#L5336](file:///E:/trae/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/Map/Levels/Level.cs#L5336)）——每个残骸按 `MinCorpseCount~MaxCorpseCount` 在 `SpawnType.Corpse`/`Human` 舱点生成尸体，并按 `HuskProbability` 概率将其变为**装死 husk**（`TurnIntoHusk(playDead: true)`，L5406-5410，这是残骸内"敌人"的主要来源：靠近会复活攻击）
2. **残骸核心（Thalamus）**：残骸含 thalamus 物品且概率触发时 `CreateWreckAI()`（[Level.cs#L4260-L4271](...)）→ 生成脑体、操控炮塔、生成怪物。`WreckAI.Create` 返回 null 时原版自动走 `DisableWreckAI()` 移除 thalamus 物品（[Level.cs#L4262-L4271](...)）——**原版自带清理路径，补丁只需让 Create 失败**

## 现状分析（源码依据）

| 事实 | 出处 |
|---|---|
| 尸体生成入口为 `public void SpawnCorpses()`，服务端执行（客户端 L5338 早退），逐 `Level.Wrecks` 遍历 | [Level.cs#L5336-L5346](...) |
| 尸体 = 人类角色（TeamID None），`Kill` 后按概率 `TurnIntoHusk(playDead:true)`；husk 装死者**不是 IsDead**（husk 分支无 Kill），必须按"残骸内所有人类"清理而非按死亡状态 | [Level.cs#L5400-L5413](...)、[Character.cs#L5489-L5505](...) |
| `WreckAI.Create(Submarine wreck)` 为 `public static`（参数名 `wreck`），失败返回 null → `CreateWreckAI()` 为 false → `DisableWreckAI()` 移除 thalamus 物品 | [WreckAI.cs#L115-L120](...)、[Level.cs#L4262-L4271](...) |
| 任务 wreckTags 与残骸的匹配依据是 sub 文件的 `ExtraSubmarineInfo.MissionTags`（`HashSet<Identifier>`，实例创建时从原件复制） | [SalvageMission.cs#L616/L775-L782](...)、[ExtraSubmarineInfo.cs#L14/L50-L52](...) |
| `Submarine.DespawnNow(createNetworkEvents, force)` 为公共同步移除 API（处理物品背包转移 + 网络事件） | [Character.cs#L4357-L4365](...) |
| 残骸 sub 为二进制压缩格式（无法直接 grep）；无论其是否含 thalamus/舱点，方案在两种情况下行为均正确 | filelist.xml L330-331 注册 `deep_meet_on_the_battleground.sub` 与 `deep_meet_on_the_battleground1.sub` |
| 事件守军（`spawnlocation="Wreck" spawnpointtag="deep_enemy_spawn"`）由 TriggerEvent 在开轮约 3 秒后生成，晚于 SpawnCorpses 时点 | Missions.xml L450、GameSession.cs L905 |

## 方案设计

### 新建 `Lua/Scripts/PeachTechnology/BattlefieldWreckCleaner.lua`（服务端）

```lua
if not SERVER and Game.IsMultiplayer then return end

local WATCHED_WRECK_TAGS = { Identifier("deep_meet_on_the_battleground") }

-- 残骸身份判定: sub 文件 ExtraSubmarineInfo.MissionTags 含受控标签
local function IsWatchedWreck(sub)
    if sub == nil or sub.Info == nil or sub.Info.GetExtraSubmarineInfo == nil then
        return false
    end
    local extra = sub.Info:GetExtraSubmarineInfo()
    if extra == nil or extra.MissionTags == nil then
        return false
    end
    for _, tag in ipairs(WATCHED_WRECK_TAGS) do
        if extra.MissionTags.Contains(tag) then
            return true
        end
    end
    return false
end

-- 1) 抑制残骸核心: Create 返回 null -> 原版 DisableWreckAI 自动移除 thalamus 物品
--    (static 方法, 兼容 LuaCs 仅传 ptable 的调用形态)
Hook.Patch("Barotrauma.WreckAI", "Create", function(instance, ptable)
    if type(instance) == "table" then
        ptable = instance
    end
    if IsWatchedWreck(ptable["wreck"]) then
        ptable.PreventExecution = true
        return nil
    end
end, Hook.HookMethodType.Before)

-- 2) 抑制尸体(含装死husk): SpawnCorpses 完成后清空受控残骸内的全部人类
--    此时事件守军尚未生成, 残骸内人类 = 原版尸体 + 装死husk, 全部 DespawnNow
Hook.Patch("Barotrauma.Level", "SpawnCorpses", function()
    if Level.Loaded == nil then return end
    for _, submarine in pairs(Submarine.SubmarineList) do
        if submarine.Info ~= nil and submarine.Info.IsWreck and IsWatchedWreck(submarine) then
            for _, character in pairs(Character.CharacterList) do
                if character ~= nil and not character.Removed and character.IsHuman
                    and (character.Submarine == submarine
                        or (character.CurrentHull ~= nil and character.CurrentHull.Submarine == submarine)) then
                    character:DespawnNow(true, true)
                end
            end
        end
    end
end, Hook.HookMethodType.After)
```

设计要点：
- **按 wreckTags 作用域**：读取生成实例的 `MissionTags` 判定，与任务的 `wreckTags` 匹配逻辑同源（SalvageMission.cs L616 同款）；两个任务（`deep_meet_on_the_battleground_separatists` / `_coalition`）共享该 wreckTags，均生效；其他残骸任务零影响
- **husk 正确处理**：装死 husk 不是 IsDead，必须按"残骸内全部人类"清理；时点在 SpawnCorpses 之后、事件守军生成之前，不存在误伤
- **Thalamus 借原版清理路径**：`WreckAI.Create` 返回 null → `CreateWreckAI()` false → `DisableWreckAI()` 移除 thalamus 物品，无残留脑体/炮塔；若 sub 本无 thalamus 物品则该补丁自然不触发
- 补丁均为低频调用（每次开轮各一次），零常驻开销；无状态、无跨巡回残留
- `WreckAI.Create` 为 static：LuaCs 可能仅传 ptable，用 `type(instance) == "table"` 兼容两种形态
- 无 pcall、无表情符号、服务端加载（init.lua 服务端守卫块）

### 注册 `Lua/Autorun/init.lua`

服务端守卫块（`if SERVER or not Game.IsMultiplayer` 内）追加：

```lua
dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/BattlefieldWreckCleaner.lua")--战场残骸不生成尸体/装死husk/残骸核心(服务端)
```

## 假设与决策

| 项 | 决策 |
|---|---|
| "敌人"的定义 | 原版机制生成物：装死 husk 尸体 + 残骸核心（Thalamus 脑体/炮塔/怪物）；**事件生成的守军保留**（任务核心玩法，由 `deep_enemy_spawn` 舱点生成） |
| 作用范围 | 按 wreckTags 值匹配，两个新任务（分离/联盟版）同时生效；配置数组可扩展更多标签 |
| 移除 API | `DespawnNow(true, true)` 同步移除并广播网络事件，多人安全 |
| 替代方案否决 | 改 sub 文件删除舱点（需改二进制 sub 且会破坏事件出生点）；改 GenerationParams（影响全游戏残骸）；patch 后重实现 SpawnCorpses 循环（脆弱） |

## 验证步骤

1. **加载**：debug 模式启动，确认无 Lua 报错（重点 `WreckAI.Create` static 补丁注册）。
2. **分离版**：触发 `deep_meet_on_the_battleground_separatists`，进残骸确认：无尸体、无装死 husk、无 thalamus 脑体/炮塔激活；约 3 秒后分离守军正常生成（WreckEnemyPatrol 巡逻/索敌照常）。
3. **联盟版**：同样验证 `deep_meet_on_the_battleground_coalition`。
4. **回归**：任意普通残骸打捞任务（非战场 wreckTags）尸体/装死 husk/thalamus 照常生成。
5. **多人**：host + client 同巡回验证尸体移除同步（客户端本就不执行 SpawnCorpses，依赖服务端网络事件）。
