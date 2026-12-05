# 计划：禁止占领 deep_outpost_fight 地点

## Summary

在模组 `map/LocationTypes.xml` 的 `deep_outpost_fight` 地点类型上添加 `disallowlocationtypechanges="true"` 属性，利用游戏官方预留的开关阻止"任务完成后地点类型变为普通 Outpost"（即玩家占领）。纯 XML 单行修改，多人同步安全，无需 Lua 脚本。

## Current State Analysis（源码分析结论）

**"占领"机制链（已从游戏源码确认）：**

1. 模组 `Missions/Missions.xml` 中 8 个 `OutpostDestroyMission`（deep_destory_pirate_base_easy/normal/hard、deep_destory_separatist_base_normal/hard、deep_destory_coalition_base_hard、deep_destory_ghost_base_hard、deep_destory_grizzlies_base_hard）各定义了：
   `<LocationTypeChange from="deep_outpost_fight" to="Outpost" requireddurationrange="0,1" cooldownafterchange="2" />`
2. 解析为 `MissionPrefab.LocationTypeChangeOnCompleted`（MissionPrefab.cs L633-636）。
3. 任务成功结束时 `Mission.End()` 检查该字段并调用 `Mission.ChangeLocationType()`（Mission.cs L851-854 → L1266-1295）。`requireddurationrange="0,1"` 使变更立即生效。
4. `Mission.ChangeLocationType` 在 L1283 检查 `location.LocationTypeChangesBlocked`，为 true 则直接 return，不执行类型变更。
5. `Location.LocationTypeChangesBlocked`（Location.cs L135-138）= 位置级 `DisallowLocationTypeChanges` || **类型级 `Type.DisallowLocationTypeChanges`** || 有未完成任务标记 `blocklocationtypechanges`。
6. 类型级属性来自 LocationType XML 属性 `disallowlocationtypechanges`（LocationType.cs L457），默认 false。

**已确认的副作用（用户已知情并接受）：**

`Map.ChangeLocationType`（Map.cs L1597）同样检查该标志，因此 `deep_outpost_fight` 在 LocationTypes.xml 中定义的 `ChangeTo → None` 自然演变也会被一并禁止——打完的战斗前哨将永久保留为 `deep_outpost_fight` 类型。

## Proposed Changes

### 文件 1: `map/LocationTypes.xml`（唯一需要修改的文件）

- **What**: 给 L22 的 `deep_outpost_fight` 元素添加属性 `disallowlocationtypechanges="true"`。
- **Why**: 该属性是游戏官方预留的开关，注释明确说明其作用为 "the type of the location can never be changed (e.g. by missions, events, or a player claiming the outpost)"（LocationType.cs L61-64）。设置后 `LocationTypeChangesBlocked` 为 true，任务完成时 `Mission.ChangeLocationType` 直接跳过，玩家无法通过完成任务占领该地点。
- **How**: 修改前：
  ```xml
  <deep_outpost_fight identifier="deep_outpost_fight" nameidentifiers="alien" commonnessperzone="..." mincountperzone="..." missiontags="deep_outpost_fight" hideentitysubcategories="abandonedhuman,abandonedmonster" outpostteam="None" IsAnyOutpost="false" AllowAsBiomeGate="false">
  ```
  修改后（追加属性）：
  ```xml
  <deep_outpost_fight identifier="deep_outpost_fight" nameidentifiers="alien" commonnessperzone="..." mincountperzone="..." missiontags="deep_outpost_fight" hideentitysubcategories="abandonedhuman,abandonedmonster" outpostteam="None" IsAnyOutpost="false" AllowAsBiomeGate="false" disallowlocationtypechanges="true">
  ```

### 不修改的部分（明确排除）

- `Missions/Missions.xml` 的 8 处 `<LocationTypeChange>` 保留不动：类型级开关会使其失效，无需删除，保留可读性且日后想恢复占领只需删掉一个属性。
- 不写任何 Lua 脚本：XML 方案无跨回合多人失效风险。

## Assumptions & Decisions

- 用户选择"仅禁任务占领"方案（接受 `ChangeTo → None` 自然演变同时被禁止的副作用）。
- 修改基于模组当前文件（Override 块内已有 `deep_outpost_fight` 定义），直接在该元素上加属性即可，无需新建 Override。

## Verification

1. 启动 Barotrauma（开启 debug 模式），加载模组进入新战役，确认控制台无 LocationTypes.xml 解析报错（属性拼写错误时游戏会静默忽略为 false，需检查无 "Error in location type" 警告）。
2. 前往一个 `deep_outpost_fight` 地点完成摧毁任务，返回地图界面确认：地点图标/类型仍为战斗前哨，未变为普通 `Outpost`，且未收到地点类型变更通知。
3. 多人验证：服务器与客户端加载相同模组版本，完成任务后双方地图上地点类型一致（内容包由服务器自动分发，XML 修改天然同步）。
