# Deep-Diving Armory 自定义 XML 属性

> **本文件是 DDA 所有自定义 XML 属性的唯一登记处。**
> 以后新增或修改任何自定义 XML 属性，必须在同一次改动里更新本文件：属性名、作用元素、取值、语义、示例、失败策略和验收记录。不要只写在代码注释、提交信息或聊天记录里。
>
> 最后更新：2026-12-12

## 1. 通用约定

- 属性名**大小写不敏感**；推荐全部小写，和原版 XML 风格一致。
- 多值属性用英文逗号分隔，允许空格，例如 `Human, Mudraptor`。
- 属性缺省 = 该维度不限制；属性存在但值无法解析（空列表、未知 `LimbType`）= **fail-closed**（该 affliction 不生效，并在控制台报错），避免配置笔误把致命伤害放到预期外的角色或肢体上。未知 species 不报错，但永远不会匹配，效果等同拦截。
- 规则在内容加载/重载完成后由 C# 插件缓存；改 XML 后需要重载内容包或重开进程，只重开回合不一定重新读取 XML。

## 2. Affliction 限制：`onlyaffectcharacter` / `onlyaffectlimbs`

实现模块：`SharedProject/SharedSource/AfflictionRestriction/`

### 2.1 `onlyaffectcharacter`

| 项 | 内容 |
|---|---|
| 作用元素 | 任意 affliction 定义元素，例如 `<Affliction>`、`<InternalDamage>`、`<AfflictionBleeding>` 等（`Afflictions/*.xml`，含本包和其他内容包） |
| 取值 | 逗号分隔的 species 名，按 `Character.SpeciesName` 匹配，如 `Human`、`Human,Mudraptor`；`*` / `any` / `all` = 不限制 |
| 缺省 | 不限制 species |
| 匹配方式 | 精确匹配、大小写不敏感；**不是**按 `CharacterPrefab.Group` 匹配 |
| 失败策略 | 空值（如 `onlyaffectcharacter=""`）→ 该 affliction 整体拦截并报错；写了不存在的 species 不报错，但永远不会匹配，效果等同于拦截 |

### 2.2 `onlyaffectlimbs`

| 项 | 内容 |
|---|---|
| 作用元素 | 同 `onlyaffectcharacter` |
| 取值 | 逗号分隔的 `LimbType`，如 `Head`、`Head,None`；`None` 表示允许全身应用（`limb == null`）；`*` / `any` / `all` = 不限制 |
| 缺省 | 不限制肢体（全身应用也允许） |
| 匹配方式 | 精确匹配 `Limb.type`；`limb == null` 按 `LimbType.None` 处理 |
| 失败策略 | 空值或未知 `LimbType` → 该 affliction 整体拦截并报错 |

### 2.3 示例

只允许人类头部：

```xml
<InternalDamage name="head shot" identifier="deep_headshot_deadly"
               onlyaffectcharacter="Human" onlyaffectlimbs="Head">
```

允许多个 species 和多个肢体（`None` = 也允许全身应用）：

```xml
<Affliction identifier="example"
            onlyaffectcharacter="Human, Mudraptor"
            onlyaffectlimbs="Head, Torso, None">
```

显式取消限制（等价于不写这两个属性）：

```xml
onlyaffectcharacter="*" onlyaffectlimbs="any"
```

### 2.4 行为与验收

- 钩子：`CharacterHealth.AddLimbAffliction(LimbHealth, Limb, Affliction, bool, bool)`（5 参，私有）。
  - 该重载同时覆盖肢体应用和全身应用（全身时 `limb == null`）。
  - 旧版本找不到 5 参时回退 4 参 `AddLimbAffliction(Limb, Affliction, bool, bool)`；回退模式下全身应用无法限制。
- 生效点：affliction 真正加入角色健康表之前。被拦截时不会添加 affliction，也不会移除角色身上已有的同名 affliction。
- 双端：客户端和专服从同一份内容包各自解析规则；专服是权威端。
- 日志：
  - 安装：`[AfflictionRestriction] affliction restrictions are driven by affliction XML attributes.`
  - 加载后：`[AfflictionRestriction] N XML rule(s): ... chars=[Human] limbs=[Head]`
  - 非法值：`[AfflictionRestriction] affliction "..." has an invalid ...`
- 2026-12-12 验收（专服沙盒 + 客户端）：

| 用例 | 结果 |
|---|---|
| 人类头部 `deep_headshot_deadly` | `1`（允许） |
| 人类躯干 | `0`（拦截） |
| 人类全身 `ApplyAffliction(nil, ...)` | `0`（拦截） |
| Mudraptor 头部 | `0`（拦截） |
| 人类头部 `deep_headshot_deadly_irresistible` | `1`（允许） |
| 未配置的 `gunshotwound` | `5`（不受影响） |

客户端与专服启动日志都确认加载了 2 条规则。

### 2.5 注意

- **不是原版 `targets` 的别名**：原版 `targets` 在 `CharacterHealth` 更早的位置按 species 检查，而且不能限制肢体；本组属性额外支持肢体限制，并作用在最终 add 点。需要 species + 肢体组合限制时用本组属性；只写 `targets` 不会限制肢体。
- 规则只对**配置了属性的 affliction** 生效。移除属性即恢复无限制；唯一的例外是读取 `AfflictionPrefab.configElement` 整体失败时，插件会安全回退到“两个致命爆头仅限人类头部”的硬编码规则，并报错提示。
- 如果同时写 `onlyaffectcharacter` 和 `onlyaffectlimbs`，两个条件必须**同时满足**才会放行。

## 3. Holdable 碰撞：`nocollisionholdable`

实现模块：`SharedProject/SharedSource/NoCollisionHoldable/`

原 Lua `NoCollisionHoldable.lua` 对所有 holdable 生效；现在改成按物品开关，未标注的物品保持原版碰撞（不写 = 不改行为）。

### 3.1 属性

| 项 | 内容 |
|---|---|
| 作用元素 | `<Item>` 下的 `<Holdable>`、`<MeleeWeapon>`、`<Throwable>`（后两者继承 `Holdable`，会把同一个元素交给 `Holdable` 构造函数）；写在别的组件元素上会告警并忽略 |
| 取值 | `true` / `false`，缺省 `false` |
| 缺省 | 原版行为：持有时把角色推开，子弹被挡 |
| 前置条件 | 同一元素必须同时写 `blocksplayers="true"`，否则没有碰撞体可用 |
| 效果 | pusher 碰撞体不再与**角色**碰撞（人类和怪物一视同仁），与**弹丸**的碰撞保留 |
| 解析失败 | 值不是 `true` / `false` → 加载时告警，按 `false` 处理（原版行为），不中断加载 |

### 3.2 为什么必须同时有 `blocksplayers="true"`

`Holdable` 的阻挡碰撞来自构造函数里 `blocksplayers` 分支创建的 `Pusher` 刚体
（`Physics.CollisionItemBlocking`，对 `CollisionCharacter | CollisionProjectile`）。
没有这个刚体就没有 `OnPusherCollision` 回调，本属性无从生效。

实测（2026-12-12）：`blocksplayers="true"` 时子弹会被挡住；`blocksplayers="false"` 时不创建
pusher 体，子弹直接穿过。所以「挡子弹但不推人」必须保留 `blocksplayers="true"`，再用本属性只关掉角色碰撞。

### 3.3 示例

```xml
<Holdable slots="RightHand+LeftHand" msg="ItemMsgPickUpSelect"
          aimpos="50,-30" holdpos="35,-30" handle1="-20,-8" handle2="-20,-8"
          controlpose="true" blocksplayers="true" nocollisionholdable="true">
```

显式关闭（等价于不写）：

```xml
<Holdable slots="RightHand+LeftHand" blocksplayers="true" nocollisionholdable="false">
```

### 3.4 行为与验收

- 钩子：`Holdable.OnPusherCollision(Fixture sender, Fixture other, Contact contact)`（私有）。
- 前缀只在「物品配置了属性」且「`other.Body.UserData` 是 `Character`」时返回 `false`（不碰撞）；
  其余情况返回 `true`，交回原版判断（原版对非角色一律返回 `true`）。
- 双端：客户端与专服各自解析同一份 XML；碰撞是本地物理，两端都会走前缀。
- 日志：
  - 安装：`[NoCollisionHoldable] items with nocollisionholdable no longer push characters.`
  - 加载后：`[NoCollisionHoldable] N item(s) with nocollisionholdable: <identifier 列表>`
  - 写了属性但没有 `blocksplayers`：逐条告警。
- 2026-12-12 专服验收（沙盒回合）：

| 用例 | 结果 |
|---|---|
| 启动日志（内容加载完） | `[NoCollisionHoldable] 4 item(s) with nocollisionholdable: deep_SCAR-H_shield, deep_double_handed_shield_heavy, deep_single_handed_shield, deep_mobile_shield` |
| 回合开始日志 | `[NoCollisionHoldable] 5 item(s) with nocollisionholdable: … , deep_wuchuan`（Support-Pack 的物品这时才进缓存） |
| `list_harmony_patches OnPusherCollision` | 前缀 owner = `Deep-Diving-ArmoryServer, Version=0.5.197.0` |
| `deep_mobile_shield` / `deep_wuchuan` 的 `Holdable.Pusher` | 均为非 null（`blocksplayers` 前置条件成立，回调会真正触发） |
| `deep_flash_handed_shield` / `deep_riotshield` | 属性已写，但这两个文件不在 `filelist.xml` 里，运行时 prefab 不存在（`inspect_prefab` 返回空），故不参与 |

- **缓存时机**：`OnContentLoaded()` 是**按内容包**触发的，本包（DDA）加载完时，后加载的包（如 Support-Pack）里的 item prefab 还不存在。
  所以插件在每次 `RoundStarted()` 也会重建一次缓存；日志只在数量变化时打印，避免每回合刷屏。

**验收边界**：碰撞由 Farseer 物理回调驱动，探针只能证明「规则缓存建起来 + 补丁挂对方法 + pusher 体存在」；
「角色确实不再被推开」需要在实机手持行走时观察，没有可断言的 API。

### 3.5 注意

- 本属性**不替代** `blocksplayers`：想「挡子弹但不推人」= 两个都写；想「什么都不挡」= `blocksplayers="false"`（或干脆没有 pusher 体）。
- 只影响与**角色**的碰撞。子弹、掉落物、地形照旧按原版处理——这是为了不把盾牌变成穿甲板。
- 已标注的物品：DDA 的 4 面盾（`deep_mobile_shield`、`deep_single_handed_shield`、`deep_double_handed_shield_heavy`、`deep_SCAR-H_shield`）
  + Support-Pack 的 `deep_wuchuan`（写在它的 `<MeleeWeapon>` 上）。
- 其他内容包（deepeuropawar / ek ar）里也有 `blocksplayers="true"` 的持具，目前**没有**加本属性，
  所以它们回到原版行为（会推人）；需要时在各自元素上加一行即可。

## 4. NPC 抗性穿透：`<ResistanceLimit>` / `<targetaffliction>`

实现模块：`SharedProject/SharedSource/ResistanceLimit/`

原 Lua 版本把「哪些敌人穿透抗性」和「每条 affliction 的上限」都硬编码在脚本里（两个 enemy job + 全局
`gunshotwound = 0.8`）。现在两者都写在 NPC 定义上，且**只有写了块的 NPC 才生效**。

### 4.1 结构与取值

作用元素：`<npc>`（`NPC/**/*.xml` 的 NPC set：`<npcsets><npcset><npc ...>`），表示**作为攻击者**的那个 NPC。

| 元素 / 属性 | 内容 |
|---|---|
| `<ResistanceLimit>` | `<npc>` 的直接子元素；同一 `<npc>` 只取第一个 |
| `<targetaffliction>` | `<ResistanceLimit>` 的子元素，可写多条 |
| `target`（必填） | 逗号分隔，匹配 **affliction identifier 或 affliction type**（大小写不敏感），如 `gunshotwound`、`bleeding,deep_gunwound` |
| `limitmax`（必填） | 0–1 的小数。该 NPC 攻击期间，目标对这些 affliction 的 `GetResistance` 结果被压到不超过该值；`1` 基本等于不限制 |

语义：

- 同一行的多个 `target` **共用**这个 `limitmax`。
- 同一 affliction 命中多条（多行、或 id 与 type 同时命中）→ 取**最小**上限。
- 只在攻击者的 `Character.ApplyAttack` 窗口内生效（prefix 开启，postfix / finalizer 关闭）；嵌套攻击保留外层的规则。
- 目标没有抗性（`GetResistance` 返回 0）时直接跳过，与 Lua 版一致。
- 只对 NPC 生效：运行时用 `attacker.HumanPrefab` 定位规则，玩家角色没有 `HumanPrefab`，永远不会命中。

### 4.2 失败策略

| 情形 | 行为 |
|---|---|
| `<npc>` 没有 `<ResistanceLimit>` | 完全原版：不穿透抗性（这是「删块即关闭」的开关） |
| `target` 缺失 / 空 | `DebugConsole.ThrowError`，该条忽略（不会退化成「对所有 affliction 生效」） |
| `limitmax` 缺失 / 非数字 / NaN / 负数 | `ThrowError` + 忽略该条 |
| `limitmax` > 1 | 告警但接受（抗性是 0–1 比例，实际 clamp 不到任何值） |
| `target` 匹配不到任何 affliction | 只在所有内容包加载完（回合开始）后告警，避免跨包加载顺序造成误报 |
| `<ResistanceLimit/>` 里没有任何可用条目 | 回合开始时告警 |

### 4.3 示例

单个 affliction：

```xml
<npc identifier="deep_co_soldier" job="deep_medicaldoctor_enemy" ...>
    <ResistanceLimit>
        <targetaffliction target="gunshotwound" limitmax="0.8" />
    </ResistanceLimit>
    <ItemSet commonness="0.5"> ... </ItemSet>
</npc>
```

多个 affliction 共用上限 + 另一条单独配置（同一 affliction 取最小值）：

```xml
<ResistanceLimit>
    <targetaffliction target="gunshotwound,bleeding" limitmax="0.8" />
    <targetaffliction target="gunshotwound" limitmax="0.6" />   <!-- 最终 gunshotwound = 0.6 -->
</ResistanceLimit>
```

### 4.4 行为与验收

- 钩子：`Character.ApplyAttack(...)`（8 参）前缀 / 后缀 / finalizer 维护「该目标正处于穿透窗口」的深度；
  `CharacterHealth.GetResistance(AfflictionPrefab, LimbType)` 后缀用 `ref float __result` 压上限。
- 缓存时机：`Install()`（best effort）→ `OnContentLoaded()` → 每回合 `RoundStarted()`（最后一次传 `contentFinal: true`，
  此时所有内容包的 NPC set 都已加载完，才会报「target 匹配不到 affliction」）。
- 日志：`[ResistanceLimit] 137 NPC(s) with resistance limits: gunshotwound <= 0.8`（DDA 72 + Supporter-Pack 65）
- 2026-12-12 专服验收（沙盒回合）：

| 用例 | 结果 |
|---|---|
| 启动/回合日志 | 启动时 `72 NPC(s)`（DDA 包加载完）；回合开始时 `137 NPC(s)`（+Support-Pack 的 65 个 Pigcat NPC） |
| `list_harmony_patches` | `Character.ApplyAttack` 有 prefix/postfix/finalizer，`CharacterHealth.GetResistance` 有 postfix，owner = `Deep-Diving-ArmoryServer` |
| 生成的 NPC 的 `HumanPrefab` | `spawnnpc deep_co deep_co_soldier` 生成 ID 3247：`HumanPrefab.Identifier.Value = deep_co_soldier`、`JobIdentifier = deep_medicaldoctor_enemy`（运行时 key 与 XML 一致） |

**验收边界**：clamp 只在「目标对 gunshotwound 的抗性 > 0.8」时可见，而本包现有没有这种配置
（最高是 `chip_headshot_effect_weak` 的 0.8，等于上限，不会变化），所以没有做数值断言；
「压上限」靠窗口逻辑 + 注册表取证，真实数值需要在目标带 >0.8 抗性时观察。

### 4.5 注意

- 原 Lua 的 job 白名单已删除，**「哪些 NPC 生效」完全由 XML 决定**。使用 `deep_medicaldoctor_enemy` /
  `deep_securityofficer_enemy` 的 NPC 都已补上同样的块（保持改造前行为）：
  - DDA 主包 72 个（Coalition / Separatists 各难度 / Pirate / Ghost / Grizzlies，普通+精英，`NPC/**/*.xml`，Tab 缩进）；
  - Supporter-Pack 65 个（`SupporterPack/NPC/Pigcat/Pigcat1.xml` 50 + `Pigcat2.xml` 15，4 空格缩进）。
  两处都只是「配置来源变成 XML」，数值与改造前一致。
- 想给某个 NPC 不同上限：改它的 `limitmax` / 增加 `target`；想关掉某个 NPC：删掉它的 `<ResistanceLimit>`。
- `<ResistanceLimit>` 只是普通自定义元素，游戏原版解析器会忽略它，不会报未知元素。

## 5. 属性登记表

以后新增属性先在下面登记一行，再补一节详细说明。

| 属性 | 作用元素 | 取值 | 语义 | 实现模块 |
|---|---|---|---|---|
| `onlyaffectcharacter` | affliction 定义元素 | species 逗号列表 / `*` / `any` / `all` | 限制 affliction 能作用于哪些 species | `AfflictionRestriction` |
| `onlyaffectlimbs` | affliction 定义元素 | `LimbType` 逗号列表 / `*` / `any` / `all` | 限制 affliction 能作用于哪些肢体；`None` = 允许全身 | `AfflictionRestriction` |
| `nocollisionholdable` | `<Item>` 下的 `<Holdable>` / `<MeleeWeapon>` / `<Throwable>` | `true` / `false` | 持具的 pusher 碰撞体不与角色碰撞（仍挡子弹）；需同时 `blocksplayers="true"` | `NoCollisionHoldable` |
| `<ResistanceLimit>` | `<npc>` | 子元素集合 | 声明该 NPC 攻击时穿透目标抗性；不写 = 不穿透 | `ResistanceLimit` |
| `targetaffliction` | `<ResistanceLimit>` 子元素 | `target`（affliction id/type 逗号列表）+ `limitmax`（0–1） | 该 NPC 攻击期间把目标这些 affliction 的抗性压到 `limitmax`（多条取最小） | `ResistanceLimit` |
