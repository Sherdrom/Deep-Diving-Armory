# 信标站按选中门控 (GateBeaconStation) 实现计划

## Summary

新建 Lua 脚本 `Lua/Scripts/PeachTechnology/GateBeaconStation.lua`：让 DDA 的信标任务（`deep_beacon_fight_pirate_normal` / `deep_beacon_fight_pirate_hard`）只有在**玩家已选中**时才强制连接生成信标站；取消选中后恢复该连接的原始信标状态（快照恢复，保留原版随机信标）。修复现有 bug：任务解锁（NPC 对话选选项）瞬间信标站就被强制刷新到地图上，取消任务后不消失。

## Current State Analysis（源码探索结论）

Bug 根因（全部基于游戏源码 E:\trae\Barotrauma 实读）：

1. `BeaconMission.AdjustLevelData`（BeaconMission.cs L187-205）无条件执行
   `levelData.HasBeaconStation = true` 并按 `beaconTags` 随机选定 `levelData.ForceBeaconStation`。
2. 该方法在任务**解锁/实例化时**就被调用，与"选中"无关：
   - 解锁路径：`MissionAction.Update` → `Location.UnlockMissionByIdentifier` → `InstantiateMission(prefab, connection)` → `mission.AdjustLevelData(connection.LevelData)`（Location.cs L1832-1838）。
   - 存档加载路径：`Location.InstantiateLoadedMissions`（Location.cs L1864-1897），此时已选任务**先加入 SelectedMissions 再调用** AdjustLevelData。
   - 关卡随机生成路径：`LevelData.CreateRandom`（LevelData.cs L326-332），仅对**激活中**任务（GameMode.Missions）调用。
3. `Location.DeselectMission`（Location.cs L952-955）只从 selectedMissions 移除，不回滚 LevelData → 信标图标（CampaignUI.cs L324 读取 `connection.LevelData.HasBeaconStation`）不消失，进关仍生成信标站（Level.cs `CreateBeaconStation` L5098 判定）。
4. 选中入口（全部确认）：
   - 勾选/取消勾选：CampaignUI.cs L463/L467 直接调 `Location.SelectMission` / `Location.DeselectMission`（单人在权威进程内生效）。
   - 多人服务器：客户端请求 → `Map.SelectMission(indices)`（Map.cs L1312）→ `Location.SetSelectedMissionIndices`（Location.cs L971，整表替换，不会逐个调 DeselectMission）→ Map.cs L1334 目的地不符时内部调 `DeselectMission`。
   - 原版自动选：CampaignMode.cs L514/L648 调 `Location.SelectMission`。
5. `deep_clear_husk_beacon` 是 EliminateTargetsMission（requireBeaconStation=true），不写 beaconTags、不重写 AdjustLevelData，选中才要求信标站，**不在修复范围**。
6. API 可见性均已验证 public：`Location.LevelData`(L150)、`Location.Connections`(L71)、`LocationConnection.OtherLocation`(L82)、`Mission.Locations`(Mission.cs L228, LuaCs CLR 数组 0 起始索引，已由模组内已验证脚本证实)、`CampaignMode.Missions`(CampaignMode.cs L133, IEnumerable)、`LevelData.HasBeaconStation` / `ForceBeaconStation`(LevelData.cs L31/L38, public 字段)。
7. 多人同步：`NetFlags.MapAndMissions` 增量不含 LevelData（MultiPlayerCampaign.cs L751-790 只发任务列表+选中索引+商店），客户端地图信标图标依赖整档传送，在下一次存档同步（回合结束/世界步进）后刷新——与原版 `IsBeaconActive` 变更的同步时机一致，属已知限制，权威端改动仍需触发 MapAndMissions 以同步任务列表。

## Proposed Changes

仅新增 1 个文件：`Lua/Scripts/PeachTechnology/GateBeaconStation.lua`（不动 XML、不动现有脚本；与 AvoidMissionConflicts.lua 天然互补——互斥组自动取消走 `Location.DeselectMission`，本脚本 After 钩子随即恢复快照）。

### 脚本结构（参照 AvoidMissionConflicts.lua 的风格与约束）

1. **头部守卫**：`if not SERVER and Game.IsMultiplayer then return end`（仅权威端执行）。
2. **配置区**：
   ```lua
   local WatchedMissions = {
       "deep_beacon_fight_pirate_normal",
       "deep_beacon_fight_pirate_hard",
   }
   ```
   小写建索引表 `WatchIndex`；后续新增 BeaconMission 任务只需追加此表。
3. **状态表**（弱键，任务对象被移除后自动回收）：
   ```lua
   local snapshots = setmetatable({}, { __mode = "k" })  -- mission -> { has=bool, force=SubmarineInfo|nil }
   local forced    = setmetatable({}, { __mode = "k" })  -- mission -> true
   ```
4. **判定函数**：
   - `IsWatched(mission)`：Prefab.Identifier 小写命中 WatchIndex。
   - `IsSelectedOrActive(mission)`：遍历 `mission.Locations[0].SelectedMissions` 含该任务，**或** `Game.GameSession.Campaign.Missions`（GameMode.Missions, IEnumerable）含该任务（覆盖存档加载与激活中两条路径）。
   - `GetLevelData(location, mission)`：`dest = mission.Locations[1]`；`dest == nil 或 dest == location` 时返回 `location.LevelData`；否则遍历 `location.Connections` 找 `connection.OtherLocation(location) == dest` 返回 `connection.LevelData`，找不到返回 nil。
5. **钩子 1 —— BeaconMission.AdjustLevelData Prefix**（唯一收口点，覆盖解锁/加载/生成三条路径）：
   - 非 Watched 任务：直接放行（原版信标任务、其他内容包不受影响）。
   - Watched 且已选中/激活：若 `snapshots[mission] == nil` 则在原版执行**前**快照 `ld.HasBeaconStation` 与 `ld.ForceBeaconStation`；置 `forced[mission] = true`；放行原版（含 beaconTags 随机选信标 + 找不到时 ThrowError 报错提示）。
   - Watched 且未选中：`return false` 跳过原版，不写任何 LevelData 字段。
6. **钩子 2/3/4 —— Location.SelectMission / DeselectMission / SetSelectedMissionIndices 的 After**：
   统一调 `Reconcile(location)`：
   ```lua
   遍历 location.AvailableMissions:
       若非 Watched 则 continue
       ld = GetLevelData(location, mission); ld == nil 则 continue
       若 mission ∈ location.SelectedMissions:
           若 snapshots[mission] == nil: 快照当前 ld 状态
           mission:AdjustLevelData(ld)   -- 调原版公开方法强制, Prefix 内会放行并记 forced
       否则:
           若 forced[mission] 且 snapshots[mission] ~= nil:
               ld.HasBeaconStation   = snapshot.has
               ld.ForceBeaconStation = snapshot.force
               清 forced[mission]
   ```
   - `SelectMission` After 覆盖 UI 勾选与原版自动选；`DeselectMission` After 覆盖 UI 取消、Map.cs L1334 内部取消、AvoidMissionConflicts 冲突取消、CampaignMode L526/L1549 取消；`SetSelectedMissionIndices` After 覆盖多人服务器整表替换路径。三个入口幂等，重复触发无副作用。
   - 多人收尾：Reconcile 内记录"本次是否有变更"，有变更且 `Game.IsMultiplayer` 时调 `campaign.IncrementLastUpdateIdForFlag(2)`（NetFlags.MapAndMissions，数值 2，与 AvoidMissionConflicts.lua L64 同款）刷新客户端任务列表。
7. **调试**：`DEBUG` 开关（默认 false）输出关键节点（跳过/放行/快照/恢复），纯文本无特殊符号。

### 关键决策与假设

- **快照语义**（用户已确认）：取消后恢复原始状态，保留原版随机信标。快照在"本任务首次真正施加强制前"捕获；同一连接先后被两个 Watched 任务选中的极端场景下，后者的快照可能含前者的遗留强制（原版完成/失败信标本就保留），视为符合"信标激活过"的合理语义。
- 跳过路径不写 `IsBeaconActive`：原版构造器已置 false（LevelData.cs L265），`CreateRandom` 路径只会命中"激活中任务"（放行），无需处理。
- 存档一致性：Reconcile 保证选改事件后 LevelData 与选中状态一致，存档随之一致；加载时已选任务走放行路径重施加、未选任务走跳过路径不覆盖，旧存档遗留的脏强制不做追溯清理（无法还原自然值，属一次性历史遗留）。
- 客户端不加载任何逻辑（权威端 only），遵守"多人优先"约束；客户端图标刷新时机与原版 IsBeaconActive 一致。
- 不引入 pcall；Hook.Patch 优先；调试信息无表情符号。

## Verification

1. **单人快速验证**（debug 模式启动）：
   - 新开巡回 → 触发合约房 NPC 对话选海盗信标任务选项 → 地图上目标连接**不出现**信标图标（修复点 1）。
   - 打开地图勾选该任务 → 图标立即出现 → 取消勾选 → 图标消失且原版随机信标状态未被误清（修复点 2）。
   - 保持勾选出发 → 关卡内生成海盗信标站（deep_close_combat_pirate），任务正常进行、完成后信标激活。
2. **互斥联动**：勾选海盗信标任务后再勾 `deep_clear_husk_beacon` 触发 AvoidMissionConflicts 取消 → 信标图标同步消失。
3. **多人验证**：服务器开巡回，客户端勾选/取消勾选 → 服务器权威端生效，客户端任务列表经 MapAndMissions 刷新；存档同步后客户端地图图标一致。
4. **回归**：原版/其他内容包 BeaconMission（未列入 WatchedMissions）行为不变；`deep_clear_husk_beacon` 选中时仍能正常要求信标站。
