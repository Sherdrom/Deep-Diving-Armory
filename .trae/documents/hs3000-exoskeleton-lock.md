# HS-3000 外骨骼持握限制脚本

## Summary

新建 Lua 脚本：只有当角色 OuterClothes 槽位装备 `deep_exoskeleton_ast_rivet` 时才允许将 `deep_hs3000` 装入手部槽位；一旦外骨骼不在身上（脱下/被换掉/被销毁/被夺走），手上已持握的 `deep_hs3000` 立即掉落到地面。采用双 Hook.Patch 方案（准入拦截 + 卸装强制掉落），无轮询，多人服务器安全。

## Current State Analysis

- `deep_hs3000`：定义于 SupporterPack `SupporterPack/Weapon/machinegun/machinegun_tun/hs3000.xml`，`SwitchableRangedWeapon`，Holdable `slots="RightHand"`，另有 Bag 穿戴形态（本脚本只限制手部槽位，不影响背包携带）。
- `deep_exoskeleton_ast_rivet`：定义于 SupporterPack `SupporterPack/Jobgear/exoskeleton.xml`，Wearable `slots="OuterClothes"`。
- 本模组已有成熟的 Hook.Patch 范式可参照：`BlockContainerInsertion.lua`（Before 拦截 + PreventExecution + return false 语义、双端注册、Identifier.Value 字符串比较、ID 缓存与 roundStart 清理）。
- 游戏源码关键点（E:\trae\Barotrauma）：
  - `CharacterInventory.CanBePutInSlot(Item item, int i, bool ignoreCondition, bool allowReplacingIntactLimb)`（CharacterInventory.cs L360）：角色物品栏槽位准入语义总闸。`TryPutItem`、`FindAllowedSlot`、`TrySwapping`（换槽回退路径 L888/L899）全部经过它 → 拦截此处可覆盖：玩家拖拽本地预测、服务器权威校验、AI 换装、Q 扔回手等所有动态路径。
  - `CharacterInventory.RemoveItem(Item item, bool tryEquipFromSameStack)`（CharacterInventory.cs L392）：`Inventory.PutItem`（L697 移槽/脱装必经）、`Item.Remove`（L5330 销毁必经）、`Item.Drop`（L3942 掉落必经）都会调用 → 在 After 钩子中检测外骨骼离开角色物品栏，即可覆盖：脱下、换装、拖到地上、被销毁、被他人夺走全部场景。
  - `Inventory.GetItemInLimbSlot(InvSlotType)`（CharacterInventory.cs L254）、`Inventory.Owner`（public readonly Entity，CharacterInventory 的 Owner 即 Character）、`CharacterInventory.IsHandSlot(int)`（L69 public）、`Item.Drop(Character dropper, ...)`（Item.cs L3892）均为 public，Lua 可直接调用。
  - `Identifier.Value` 返回统一小写字符串（Identifier 内部归一化），可安全做精确字符串比较，无逐帧分配。

## Proposed Changes

### 1. 新建 `Lua/Scripts/PeachTechnology/Hs3000ExoskeletonLock.lua`

结构与风格对齐 `BlockContainerInsertion.lua`（中文注释头、配置区、dbg 函数、无 pcall、无表情符号）：

- 常量：`ITEM_HS3000 = "deep_hs3000"`、`ITEM_EXO = "deep_exoskeleton_ast_rivet"`；文件头 `if not SERVER and not CLIENT then return end`。
- 辅助函数：
  - `GetPrefabIdentValue(item)`：返回 `item.Prefab.Identifier.Value`（带 nil 守卫，返回 nil 表示不可判）。
  - `HasRivetExoskeleton(character)`：`character.Inventory:GetItemInLimbSlot(InvSlotType.OuterClothes)` 非空且 Identifier.Value == ITEM_EXO。
  - `DropHeldHs3000(character)`：守卫 `character == nil or character.Removed or character.IsDead`；对 `InvSlotType.RightHand` 与 `InvSlotType.LeftHand` 分别取 `GetItemInLimbSlot`，命中 hs3000 且 `not item.Removed` 且 `item.ParentInventory == character.Inventory` 时调用 `item:Drop(character)`（MoonSharp 自动补默认可选参数），并 dbg 记录。

- Patch A（双端注册，Before）：`Barotrauma.CharacterInventory.CanBePutInSlot`
  - 签名表：`{ "Barotrauma.Item", "System.Int32", "System.Boolean", "System.Boolean" }`。
  - 前缀逻辑（性能排序：最廉价判定在前）：
    1. `instance:IsHandSlot(ptable["i"])` 为 false → 直接放行（绝大多数调用两步返回）；
    2. 物品 Identifier.Value ~= ITEM_HS3000 → 放行；
    3. `instance.Owner` 视为 Character，`HasRivetExoskeleton(owner)` 为 false → `ptable.PreventExecution = true; return false`（跳过原方法，槽位红色高亮拒绝）。
  - 双端生效意义：客户端本地拖拽即被拒（红色边框，不产生脏状态）；服务器拦截所有客户端（含未装脚本者）与 AI，随后 corrective 网络事件自动纠正；单机/主机进程双保险。
- Patch B（注册不限端，动作仅 `SERVER or not Game.IsMultiplayer` 时执行，After）：`Barotrauma.CharacterInventory.RemoveItem`
  - 签名表：`{ "Barotrauma.Item", "System.Boolean" }`。
  - After 逻辑：`ptable["item"]` Identifier.Value == ITEM_EXO → 取 `instance.Owner` 为 character → `DropHeldHs3000(character)`。
  - 仅服务端执行掉落：服务器是权威，客户端（含未装脚本者）脱装后由服务器统一掉落并同步，避免双端双重掉落引发物品栏闪烁/分叉。
- 无状态缓存需要：两个钩子均为纯函数式判定（无 per-item 缓存表，天然免 roundStart 清理与跨巡回污染）。
- 尾部 `print("[" .. MOD_ID .. "] OK!")`。

### 2. 修改 `Lua/Autorun/init.lua`

在桃子科技区块（`DeepHitmarker.lua` 之后）追加一行 dofile：

```lua
dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/Hs3000ExoskeletonLock.lua")--HS3000需外骨骼持握
```

## Assumptions & Decisions

- 「拿」= 物品进入 LeftHand/RightHand 装备槽；背包、HS3000 自带 Bag 穿戴形态不受限（需求只约束"手上"）。
- 不拦截 `ItemContainer.CanBeContained` 等容器路径：HS3000 进容器与需求无关。
- `ForceToSlot`（后台直塞，如控制台/事件）不经过 CanBePutInSlot，属极端边界；本模组 NPC 配装不含 hs3000，不为该场景加轮询兜底（遵守"避免过度设计"）。
- 掉落时机选择 RemoveItem After 而非轮询：事件驱动零轮询开销，时序上外骨骼离开瞬间即掉；钩内再入安全（hs3000:Drop 触发的 RemoveItem 再次进入钩子时 item 非 exo，直接返回，无递归风险）。
- 单机：SERVER 与 CLIENT 同进程，Patch A 单次注册进程级生效，Patch B 动作由 `SERVER or not Game.IsMultiplayer` 放行，行为与多人主机一致。
- 支持包未装载时：两个 identifier 的实例不存在，钩子全部走快速放行路径，零影响（无需 ItemPrefab 加载期守卫）。

## Verification

1. 语法检查：脚本加载无报错，控制台出现 `[Hs3000ExoskeletonLock] OK!`。
2. 单机（debug 模式）：
   - 无外骨骼，地面拾取 HS3000 按住拖到右手槽 → 被拒（红框）；放入背包 → 允许。
   - 穿上外骨骼后 → 可正常装入右手槽并开火。
   - 穿外骨骼持枪状态下：脱下外骨骼到背包 / 拖到地上 / 直接换穿另一件外套 / 控制台销毁外骨骼 → 四种情况 HS3000 均立即掉落在角色脚下。
   - 手持 HS3000 拖一把手枪到右手槽交换 → 交换成功，枪入背包（不误伤正常换枪）。
3. 多人：服务端装脚本、一个客户端不带脚本脱下外骨骼 → 服务端仍强制掉落并同步全员；带脚本客户端拖拽 HS3000 到手部槽本地即红框拒绝。
