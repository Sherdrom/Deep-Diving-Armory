# 武器指定肢体伤害倍率脚本计划 (LimbDamageMultiplier)

## Summary

新建一个配置驱动的 Lua 脚本：按武器 ID（如 `deep_mac10`）配置指定肢体（左/右大腿、左/右小腿、左/右脚）的伤害倍率（+65% => x1.65），命中这些肢体时放大 `gunshotwound`（枪伤）强度，护甲抗性照常减免。在 `init.lua` 注册，服务端加载。

## Current State Analysis

### 已验证事实（来自 Phase 1 探索）

1. **`attack.SourceItem` 是弹丸物品而非枪械**：`deep_headshot_*` 标签全在弹丸（round）物品上（如 `weapon/ammo/NewAmmoRound/9x19.xml`），而已验证的 HeadShotMultiplier.lua 从 `attack.SourceItem.Tags` 读到这些标签，证明 SourceItem 指向弹丸。因此按武器 ID 匹配必须先回溯枪械。
2. **回溯方法已有验证实现**：[ChipBodyshotPenetration.lua L42-L54](file:///e:/SteamLibrary/steamapps/common/Barotrauma/LocalMods/Deep-Diving-Armory/Lua/Scripts/PeachTechnology/ChipBodyshotPenetration.lua) 的 `findSourceGun`：弹丸 `GetComponentString("Projectile")` → `projectile.Launcher` 取枪械；直射类攻击回退检查 `SwitchableRangedWeapon` / `RangedWeapon` 组件（本模组枪械多为 SwitchableRangedWeapon，优先检查）。
3. **pending 三段式模式已验证**：[HeadShotMultiplier.lua](file:///e:/SteamLibrary/steamapps/common/Barotrauma/LocalMods/Deep-Diving-Armory/Lua/Scripts/PeachTechnology/HeadShotMultiplier.lua)：
   - `Character.ApplyAttack` (Before)：从 `ptable["attack"]`、`ptable["targetLimb"]` 取上下文，记录 per-character pending 表
   - `CharacterHealth.AddLimbAffliction` (Before，四参数签名 `Limb/Affliction/Boolean/Boolean`)：`instance.Character` 取角色，`p["limb"]`、`p["newAffliction"]` 取肢体与 affliction，修改 `affliction.Strength`
   - `Character.ApplyAttack` (After)：清理 pending（同时兼容 DamageRollbackFix 等 Prefix 跳过 ApplyAttack 的多人场景，见 DeepHitmarker.lua L201 注释）
4. **伤害时序**：抗性在 AddLimbAffliction 之后的 ApplyAffliction 阶段才除以 `(1-resistance)`（HeadShotMultiplier 的补偿逻辑反证），故 AddLimbAffliction(Before) 直接乘倍率即得 `原始伤害 x 倍率 x (1-抗性)`，护甲照常生效，无需补偿。
5. **肢体枚举**：`LimbType.LeftThigh/RightThigh/LeftLeg/RightLeg/LeftFoot/RightFoot` 与 armorconfigs.lua L2477-L2482 一致。
6. **多人安全性**：伤害计算服务端权威，客户端 ApplyAttack 不执行；pending 生命周期限定在单次 ApplyAttack 调用栈内，无跨巡回持久状态，不存在跨巡回失效风险。
7. **通用 Patch 写法**：`Hook.Patch(名称, "Barotrauma.Character", "ApplyAttack", fn, Hook.HookMethodType.Before)` 通用形式已被 ChipBodyshotPenetration.lua / ResistanceLimit.lua 验证。

## Proposed Changes

### 1. 新建 `Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua`

配置表（文件顶部，与 DamageFallOffAll.lua 风格一致）：

```lua
local CONFIG = {
    ["deep_mac10"] = {
        multiplier = 1.65, -- 增加65% => x1.65，低于1表示减伤
        limbs = {
            [LimbType.LeftThigh] = true,
            [LimbType.RightThigh] = true,
            [LimbType.LeftLeg] = true,
            [LimbType.RightLeg] = true,
            [LimbType.LeftFoot] = true,
            [LimbType.RightFoot] = true,
        },
        afflictions = {
            ["gunshotwound"] = true, -- 枪伤；可按需追加其他 affliction id
        },
    },
}
```

实现要点：

- `DEBUG = false` 开关 + `logDebug`（无表情等特殊字符，纯文本）
- `findSourceGun(source)`：照搬 ChipBodyshotPenetration.lua 已验证实现（Projectile → Launcher → SwitchableRangedWeapon/RangedWeapon 回退）
- Hook 1：`Hook.Patch("LimbDamageMultiplier_ApplyAttack", "Barotrauma.Character", "ApplyAttack", fn, Before)`
  - 先 `pending[instance] = nil` 清残留
  - 全程 nil 防御：`attack`、`attack.SourceItem`、`source.Removed`、`gunItem`、`Prefab` 逐级判空
  - `tostring(gunItem.Prefab.Identifier)` 匹配 `CONFIG`；未命中直接返回（热路径仅一次哈希查找，性能最佳）
  - `ptable["targetLimb"]` 判空后校验 `profile.limbs[targetLimb.type]`
  - 命中则 `pending[instance] = { multiplier = profile.multiplier, afflictions = 复制的afflictions表 }`（复制表供逐条消费）
- Hook 2：`Character.ApplyAttack` After → `pending[instance] = nil` 清理（兼容 ApplyAttack 被 Prefix 跳过的多人场景）
- Hook 3：`Hook.Patch("LimbDamageMultiplier_AddLimbAffliction", "Barotrauma.CharacterHealth", "AddLimbAffliction", fn, Before)`，显式四参数签名 `{"Barotrauma.Limb","Barotrauma.Affliction","System.Boolean","System.Boolean"}`
  - `data = pending[instance.Character]`，nil 直接返回
  - `p["limb"]`、`p["newAffliction"]` 判空；`tostring(affliction.Prefab.Identifier)` 匹配 `data.afflictions`
  - 命中后逐条消费（`data.afflictions[affId] = nil`，消费完清 pending），再 `affliction.Strength = affliction.Strength * data.multiplier`——不补偿抗性，护甲照常减免
- 调试命令：`Hook.Add("chatMessage", ...)` 提供 `/limbdmg` 命令（`debug` 切换调试输出、`status` 查看配置概要），便于多人环境运行时排障，参照 DamageFallOffAll.lua 的命令模式
- 无 pcall；文件头注释说明功能、Hook 链路与抗性行为；中文注释

### 2. 修改 `Lua/Autorun/init.lua`

在桃子科技区块 `HeadShotMultiplier.lua` 注册行（L127）附近追加：

```lua
if SERVER or not Game.IsMultiplayer then
    dofile(Deep_Lua.Path .. "/Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua")--武器对指定肢体的枪伤倍率(服务端)
end
```

伤害计算服务端权威，客户端无需注册 Hook（与 armorMain.lua 的加载守卫一致）。

## Assumptions & Decisions

| 决策点 | 结论 | 来源 |
|---|---|---|
| 护甲抗性 | 照常减免，最终伤害 = 原始 x 1.65 x (1-抗性)，不做抗性补偿 | 用户已确认 |
| 生效 affliction | 仅 `gunshotwound`，bleeding 不放大 | 用户已确认 |
| 倍率语义 | 配置 `multiplier = 1.65` 表示 +65%，支持 <1 减伤 | 设计选择 |
| 文件归属 | PeachTechnology（与爆头倍率、伤害衰减同域），命名 `LimbDamageMultiplier.lua` | 依据模组分区惯例 |
| 加载方式 | 服务端守卫 `if SERVER or not Game.IsMultiplayer` | 多人同步优先 |
| AI/玩家 | 同等生效（凡持该武器攻击均命中同一 Hook 路径） | 默认行为 |

## Verification

1. **加载检查**：启动游戏（单机或服务器），控制台无 Lua 报错，`/limbdmg status` 返回配置概要。
2. **debug 验证（开启 `DEBUG` 或 `/limbdmg debug`）**：
   - 用 `deep_mac10` 射击目标左腿/右脚：日志出现武器识别、肢体命中、gunshotwound 倍率应用记录，伤口强度为原始值 x1.65（护甲减免前后按抗性系数验证）
   - 射击头部/躯干/手臂：无倍率日志，伤害不受影响
   - 用其他枪械（非配置表武器）射击腿部：无倍率日志（验证 findSourceGun 回溯正确、不误伤）
3. **多人验证**：客户端持 `deep_mac10` 射击其他玩家腿部，服务端日志确认倍率生效，双方伤害数值一致；重开巡回（跨巡回）后再测一轮确认状态无残留。
4. **性能**：关闭 debug 后常规射击无额外控制台输出；热路径（未命中配置武器）仅一次哈希查找即返回。
