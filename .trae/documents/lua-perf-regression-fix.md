# Lua 启动性能回退：定位与修复计划

## 摘要

init.lua 启用后 dugong 测试场景出现明显性能回退（FPS 155→130，Draw 1.47→2.27ms，Update 1.91→2.40ms 峰值 2.90→7.32ms）。
静态分析已将根因锁定为 **4 个全局每帧 Hook.Patch 的 Lua 互操作开销**（每个可见物品/每角色/每碰撞均跨语言调用一次）。
本计划：直接实施修复 + 用户一轮实机验证；若未达标则启用备用分组消融。

## 现状与证据

### F3 对比（dugong 测试，同一场景）

| 指标 | 无lua | 有lua | 变化 |
|---|---|---|---|
| FPS | 155 | 130 | -25 |
| Draw avg / max | 1.47 / 2.10 | 2.27 / 3.68 | +0.80 / +1.58 |
| Update avg / max | 1.91 / 2.90 | 2.40 / 7.32 | +0.49 / +4.42 |
| Draw: Map | 0.99 | 1.72 | +0.73 |
| Draw: BackCharacterItems | 0.51 | 1.20 | +0.69 |
| Update: Character | 0.27 | 0.68 | +0.41 |
| Update: Items | 1.03 | 1.24 | +0.21 |

关键机理：F3 面板的分段计时会把**注入在该 C# 方法内的 Lua 互操作耗时计入对应阶段**，因此 Draw 上升必有渲染路径上的 Lua patch。

### 已排除（静态核实）

- AllSprite.lua：全部 hook 由 XML `OnUse/OnSecondaryUse` 事件触发，非常帧。
- 各 think hook（AdjustEquipmentStatvalue / ContainerConditionTransfer / NpcMagazineLoadout / DamageFallOffAll.Cleanup / HeadsetFootstepAmplifier / EnemyBattleBehavior 等）：均有间隔门控，常数开销小。
- TacticalHelmetInterface：4 个 patch 均事件驱动。

### 嫌疑链（按置信度排序）

| # | 脚本 | 热点 | 解释的指标 |
|---|---|---|---|
| S1 | SpinningBarrels.lua:347 | 全局 patch `Item.Draw`(3参重载) After，每可见物品每帧 1 次 Lua 互操作（守卫仅 prefab 比对，地板成本是互操作本身） | Draw: Map +0.73、BackCharacterItems +0.69 |
| S2 | CarriedItemSyncThrottle.lua:374-378 | patch `Item.SetTransform` Before（Character.Update 携带循环内逐物品触发）+ `Character.Update` Before/After + ItemContainer 两处 | Update: Character +Items |
| S3 | 9 处 Control 系 patch：reloadPatch.lua:39、ReloadShotGun/ServerSync.lua:505、ReloadGrenadeLauncher/M32.lua:227（`Character.Control`）；zoom.lua:84、ReloadShotGun/{supernova,M590,M870,M1887,M4_super90}.lua（`ControlLocalPlayer`） | 每帧 9 次 Lua 互操作 | Update: Character |
| S4 | NoCollisionHoldable.lua:9 | patch `Holdable.OnPusherCollision`（每碰撞接触每物理步），且每次调用 `LuaUserData.HasMember` 反射检查 | Update: Physics/Items |
| S5 | missileframework.lua:117 | patch `Item.ApplyWaterForces`（每入水物品每物理步），dugong 干舱场景命中少 | Update: Items（次要） |
| S6 | 周期扫描类（AdjustEquipmentStatvalue 动态巡扫等） | 周期性批量扫描 | Update 峰值 7.32ms |

## 修复方案

### 修复 1（S1，预期收益最大）：SpinningBarrels 缩窄 patch 范围

目标：把"每可见物品每帧 1 次互操作"降为"仅 HS3000 存在时、仅 SwitchableRangedWeapon 绘制时"。

1. **存在性门控**：新增 `deep_hs3000` 存在计数（`item.create`/`item.removed` hook + `roundStart` 全量扫描校正）。计数为 0 时动态卸载 Draw patch。
   - 实施前验证 LuaCs API：反射检查 `.Tools/Refs/Windows/LuaCsForBarotraumaPluginClient.dll` 的 `Hook` 类型是否有 `RemovePatch(identifier)`（或等价卸载手段）；有→动态装卸；无→跳过本步，仅做第 2 步。
2. **patch 缩窄**：PowerShell 反射枚举 `VanillaComponentsExpandedClient.dll` 中 `SwitchableRangedWeapon` 类型：
   - 若声明了 `Draw`（own/override）→ patch `Barotrauma.Items.Components.SwitchableRangedWeapon` 的 Draw（3参签名与现有一致），命中面从"全部物品"缩到"深潜枪械"。
   - 若未声明 → 维持 `Item.Draw` patch，仅靠第 1 步门控。
   - 守卫保留现有 prefab 比对不变（语义零变化）。
3. 文件：`Lua/Scripts/PeachTechnology/SpinningBarrels.lua`。

### 修复 2（S3）：Control 系 patch 合并为单一 dispatcher（9→2）

1. 新建 `Lua/Scripts/PeachTechnology/ControlHookHub.lua`，在 9 个脚本之前加载（init.lua 中置于"苯科技"段之前）。
   - API：`DDAControlHub.RegisterControl(fn)` / `RegisterControlLocalPlayer(fn, hookType)`，内部两张注册表；hub 仅挂 1 个 `Character.Control` patch + 1 个 `Character.ControlLocalPlayer` patch（Before/After 视现有个别脚本语义，逐文件核对后统一）。
   - 每帧互操作从 9 次降到 2 次；注册函数间为纯 Lua 调用。
2. 改 9 个脚本：删除各自 `Hook.Patch(Character.Control/ControlLocalPlayer, ...)`，改为启动时 `DDAControlHub.Register*` 注册原回调（回调体逻辑不动，保持各脚本守卫与语义）。
   - 注意 ServerSync/M32 的 `Character.Control` 是全角色路径，zoom/霰弹枪系是本地玩家路径，分表注册。
3. 文件：新增 ControlHookHub.lua；改 reloadPatch.lua、zoom.lua、ReloadGrenadeLauncher/M32.lua、ReloadShotGun/ServerSync.lua、ReloadShotGun/supernova.lua、ReloadShotGun/M590.lua、ReloadShotGun/M870.lua、ReloadShotGun/M1887.lua、ReloadShotGun/M4_super90.lua；init.lua 加一行 dofile。

### 修复 3（S4）：NoCollisionHoldable 反射判定缓存

- `LuaUserData.HasMember(userData, "IsHuman")` 结果按 userData 身份缓存（`seen[userData] = bool`），`roundEnd` 清空防跨回合泄漏；碰撞回调内只剩表查询。
- 语义零变化（PreventExecution 分支逻辑原样保留）。
- 文件：`Lua/Scripts/PeachTechnology/NoCollisionHoldable.lua`。

### 修复 4（S5）：missileframework ApplyWaterForces 微优化

- `Deep_Lua.MissileConfigs` 提升为 local upvalue；回调体内仅一次表查询。
- 功能保留（拦截即其本职）；若消融证明 dugong 场景仍可测出成本，再议门控。
- 文件：`Lua/Scripts/AliceTechnology/missileframework.lua`。

### 备用（S2/S6，仅在验证不达标时启用）

- init.lua 顶部加 `Deep_Lua.PerfOff = { draw=false, control=false, throttle=false, physics=false, ai=false }` 开关表，给 S2/CarriedItemSyncThrottle、S6 相关 dofile 加条件包裹，供逐组消融（每轮只需改一个布尔值）。
- S6 峰值定位：若修复 1-4 后峰值仍 >3.5ms，对 AdjustEquipmentStatvalue 的 `DYNAMIC_SWEEP_INTERVAL` 与 think 扫描做分帧/拉长间隔，并用一次消融轮确认。

## 实施顺序

1. 反射核实 LuaCs `Hook.RemovePatch` 与 `SwitchableRangedWeapon.Draw`（两次 PowerShell 查询，决定修复 1 形态）
2. 修复 1 SpinningBarrels
3. 修复 2 ControlHookHub + 9 文件改注册
4. 修复 3、4
5. init.lua 加备用消融开关（默认全功能等价）
6. 自查：lua 语法检查（luacheck 或 luajit -bl 若可用），核对多人语义未变（hub 分表、缓存清理、计数 hook 双端一致性）

## 验证协议（用户执行）

1. 重启游戏 → 同 dugong 场景静置 → F3 稳定后截图，对比基线。
   - 目标：Draw avg ≤1.7ms、Update:Character ≤0.40ms、Draw:Map ≤1.2ms、Update 峰值 ≤3.5ms、FPS ≥148。
2. 功能回归清单：
   - HS3000 持握射击时 6 管旋转视觉正常、放下/拾取后相位正常、跨回合无串扰
   - 盾牌不推人 / 非盾持物正常推人（NoCollisionHoldable 语义不变）
   - 霰弹枪逐发换弹、M32 转轮、zoom 瞄具、混装弹匣、换弹自动填充均正常
   - CarriedItemSyncThrottle 不涉及本次改动（备用消融才会动）
3. 若 Draw/Character 仍未回落 → 打开 PerfOff 对应组做 1-2 轮消融，按结果二次修复。

## 假设与决策记录

- 用户已确认：直接修复+一轮验证；允许重构挂钩方式。
- 修复不改变任何游戏语义：所有守卫条件原样保留，只减少互操作次数与反射调用。
- 深潜枪械大多为 SwitchableRangedWeapon（用户规则），patch 缩窄后仍覆盖 HS3000。
- 测试环境为单人（dugong 测试），但所有修改保持双端语义：hub 注册表与存在性计数不依赖单机假设；缓存按 roundEnd 清理，规避跨回合失效问题。
- LuaCs patch 卸载 API 与 SwitchableRangedWeapon.Draw 声明情况待实施时反射核实，两条分支均已定义。

## 风险与回退

- 动态装卸 patch 若实现有风险 → 回退为常驻缩窄 patch（仅修复 1 第 2 步）。
- hub 改注册若某脚本语义依赖 patch 优先级 → 逐文件核对回调体（均为独立早退守卫，无顺序依赖），有冲突时该脚本单独保留原 patch。
- 所有改动可通过 git/文件备份回退；init.lua 消融开关可一键关闭新路径对照。
