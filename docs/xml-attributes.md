# Deep-Diving Armory 自定义 XML 属性与元素（Deep 前缀）

> **本文件是 DDA 所有自定义 XML 属性与元素的唯一登记处。**
> 以后新增或修改任何自定义 XML 属性/元素，必须在同一次改动里更新本文件：属性名、作用元素、取值、语义、示例、失败策略和验收记录。不要只写在代码注释、提交信息或聊天记录里。
>
> 命名约定见 §1；属性登记总表见 §10。
>
> 最后更新：2026-12-21

## 1. 通用约定

- **命名约定（2026-12-21 更新）**：
  - **原版元素上的自定义属性**：一律保留 `deep_` 前缀 + 小写名（如 `<Item deep_...>`、`<Job deep_enemytier="..." ...>`、`<Affliction deep_onlyaffectcharacter="...">`、`<Mission deep_conflictteam="...">`、`<Explosion deep_ragdollseconds="...">`），防止与 Barotrauma 更新或其他 Mod 撞名。
  - **自定义 `<Deep*>` 元素及其内部子元素的属性**：一律**不带** `deep_` 前缀（如 `<DeepLimbDamage targetlimbs="..." multiplier="..." />`、`<DeepEffect source="weapon" statskey="...">`、`<DeepArmor type="metal" level="6" />`、`<DeepDamageFallOffAll falloffstartdistance="600" />`、`<DeepDownedResistance afflictions="..." delta="-1.0" />`、`<DeepNearbyResistance range="2000" cacheinterval="0.9"><DeepAffliction id="damage" matchtype="true" tiers="2:0.2, 3:0.4" /></DeepNearbyResistance>`），原版引擎不解析这些块，零冲突且更简洁美观。
  - 自定义 XML 元素一律 `Deep` 前缀 + PascalCase（如 `<DeepEquipEffects>`、`<DeepResistanceLimit>`、`<DeepSpinningBarrels>`），C# 宿主组件类名与元素一致；模块目录名、规则类名与日志前缀（`[LimbDamageMultiplier]`、`[GrenadeReload]` 等）不随元素改名。
- **2026-12-21 块内属性去前缀说明**：本次全仓移除所有 `<Deep*>` 自定义块内部属性的 `deep_` 前缀（主包与 SupporterPack 共 171 个 XML 文件 / 4035 处属性 + 11 个 C# 解析器，零旧名兼容）；挂在原版元素上的 `deep_*` 属性（1498 处）全部保留。
- **2026-12-16 改名说明**：此前定义的全部自定义属性/元素、宿主类名及日志/错误文案曾统一为 `deep_` / `Deep` 前缀；下文部分 2026-12-16 历史章节与验收记录保留旧书写，最新规则以本节与当前 XML/C# 源码为准。
- 属性名**大小写不敏感**；推荐全部小写，和原版 XML 风格一致。
- 多值属性用英文逗号分隔，允许空格，例如 `Human, Mudraptor`。
- 属性缺省 = 该维度不限制；属性存在但值无法解析（空列表、未知 `LimbType`）= **fail-closed**（该 affliction 不生效，并在控制台报错），避免配置笔误把致命伤害放到预期外的角色或肢体上。未知 species 不报错，但永远不会匹配，效果等同拦截。`deep_conflictteam`、`deep_cleanwreck`、`deep_allowclaim`、`deep_adjustpenetration` 与 `deep_fixroundspawn` 的失败策略都是忽略该条配置并报错（见 §5.2、§6.2、§7.2、§8.2、§9.2、§11.2），各属性的具体策略以对应章节为准。`<DeepLimbDamage>` 行的 `deep_targetafflictions` 是唯一例外：**缺省不是「不限制」，而是 `gunshotwound`**（保持改造前硬编码效果，见 §11.1）。
- 规则在内容加载/重载完成后由 C# 插件缓存；改 XML 后需要重载内容包或重开进程，只重开回合不一定重新读取 XML。

## 2. Affliction 限制：`deep_onlyaffectcharacter` / `deep_onlyaffectlimbs`

实现模块：`SharedProject/SharedSource/AfflictionRestriction/`

### 2.1 `deep_onlyaffectcharacter`

| 项 | 内容 |
|---|---|
| 作用元素 | 任意 affliction 定义元素，例如 `<Affliction>`、`<InternalDamage>`、`<AfflictionBleeding>` 等（`Afflictions/*.xml`，含本包和其他内容包） |
| 取值 | 逗号分隔的 species 名，按 `Character.SpeciesName` 匹配，如 `Human`、`Human,Mudraptor`；`*` / `any` / `all` = 不限制 |
| 缺省 | 不限制 species |
| 匹配方式 | 精确匹配、大小写不敏感；**不是**按 `CharacterPrefab.Group` 匹配 |
| 失败策略 | 空值（如 `deep_onlyaffectcharacter=""`）→ 该 affliction 整体拦截并报错；写了不存在的 species 不报错，但永远不会匹配，效果等同于拦截 |

### 2.2 `deep_onlyaffectlimbs`

| 项 | 内容 |
|---|---|
| 作用元素 | 同 `deep_onlyaffectcharacter` |
| 取值 | 逗号分隔的 `LimbType`，如 `Head`、`Head,None`；`None` 表示允许全身应用（`limb == null`）；`*` / `any` / `all` = 不限制 |
| 缺省 | 不限制肢体（全身应用也允许） |
| 匹配方式 | 精确匹配 `Limb.type`；`limb == null` 按 `LimbType.None` 处理 |
| 失败策略 | 空值或未知 `LimbType` → 该 affliction 整体拦截并报错 |

### 2.3 示例

只允许人类头部：

```xml
<InternalDamage name="head shot" identifier="deep_headshot_deadly"
               deep_onlyaffectcharacter="Human" deep_onlyaffectlimbs="Head">
```

允许多个 species 和多个肢体（`None` = 也允许全身应用）：

```xml
<Affliction identifier="example"
            deep_onlyaffectcharacter="Human, Mudraptor"
            deep_onlyaffectlimbs="Head, Torso, None">
```

显式取消限制（等价于不写这两个属性）：

```xml
deep_onlyaffectcharacter="*" deep_onlyaffectlimbs="any"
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
- 如果同时写 `deep_onlyaffectcharacter` 和 `deep_onlyaffectlimbs`，两个条件必须**同时满足**才会放行。

## 3. Holdable 碰撞：`deep_nocollisionholdable`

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
          controlpose="true" blocksplayers="true" deep_nocollisionholdable="true">
```

显式关闭（等价于不写）：

```xml
<Holdable slots="RightHand+LeftHand" blocksplayers="true" deep_nocollisionholdable="false">
```

### 3.4 行为与验收

- 钩子：`Holdable.OnPusherCollision(Fixture sender, Fixture other, Contact contact)`（私有）。
- 前缀只在「物品配置了属性」且「`other.Body.UserData` 是 `Character`」时返回 `false`（不碰撞）；
  其余情况返回 `true`，交回原版判断（原版对非角色一律返回 `true`）。
- 双端：客户端与专服各自解析同一份 XML；碰撞是本地物理，两端都会走前缀。
- 日志：
  - 安装：`[NoCollisionHoldable] items with deep_nocollisionholdable no longer push characters.`
  - 加载后：`[NoCollisionHoldable] N item(s) with deep_nocollisionholdable: <identifier 列表>`
  - 写了属性但没有 `blocksplayers`：逐条告警。
- 2026-12-12 专服验收（沙盒回合）：

| 用例 | 结果 |
|---|---|
| 启动日志（内容加载完） | `[NoCollisionHoldable] 4 item(s) with deep_nocollisionholdable: deep_SCAR-H_shield, deep_double_handed_shield_heavy, deep_single_handed_shield, deep_mobile_shield` |
| 回合开始日志 | `[NoCollisionHoldable] 5 item(s) with deep_nocollisionholdable: … , deep_wuchuan`（Support-Pack 的物品这时才进缓存） |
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

## 4. NPC 抗性穿透：`<DeepResistanceLimit>` / `<DeepTargetAffliction>`

实现模块：`SharedProject/SharedSource/ResistanceLimit/`

原 Lua 版本把「哪些敌人穿透抗性」和「每条 affliction 的上限」都硬编码在脚本里（两个 enemy job + 全局
`gunshotwound = 0.8`）。现在两者都写在 NPC 定义上，且**只有写了块的 NPC 才生效**。

### 4.1 结构与取值

作用元素：`<npc>`（`NPC/**/*.xml` 的 NPC set：`<npcsets><npcset><npc ...>`），表示**作为攻击者**的那个 NPC。

| 元素 / 属性 | 内容 |
|---|---|
| `<DeepResistanceLimit>` | `<npc>` 的直接子元素；同一 `<npc>` 只取第一个 |
| `<DeepTargetAffliction>` | `<DeepResistanceLimit>` 的子元素，可写多条 |
| `deep_target`（必填） | 逗号分隔，匹配 **affliction identifier 或 affliction type**（大小写不敏感），如 `gunshotwound`、`bleeding,deep_gunwound` |
| `deep_limitmax`（必填） | 0–1 的小数。该 NPC 攻击期间，目标对这些 affliction 的 `GetResistance` 结果被压到不超过该值；`1` 基本等于不限制 |

语义：

- 同一行的多个 `deep_target` **共用**这个 `deep_limitmax`。
- 同一 affliction 命中多条（多行、或 id 与 type 同时命中）→ 取**最小**上限。
- 只在攻击者的 `Character.ApplyAttack` 窗口内生效（prefix 开启，postfix / finalizer 关闭）；嵌套攻击保留外层的规则。
- 目标没有抗性（`GetResistance` 返回 0）时直接跳过，与 Lua 版一致。
- 只对 NPC 生效：运行时用 `attacker.HumanPrefab` 定位规则，玩家角色没有 `HumanPrefab`，永远不会命中。

### 4.2 失败策略

| 情形 | 行为 |
|---|---|
| `<npc>` 没有 `<DeepResistanceLimit>` | 完全原版：不穿透抗性（这是「删块即关闭」的开关） |
| `deep_target` 缺失 / 空 | `DebugConsole.ThrowError`，该条忽略（不会退化成「对所有 affliction 生效」） |
| `deep_limitmax` 缺失 / 非数字 / NaN / 负数 | `ThrowError` + 忽略该条 |
| `deep_limitmax` > 1 | 告警但接受（抗性是 0–1 比例，实际 clamp 不到任何值） |
| `deep_target` 匹配不到任何 affliction | 只在所有内容包加载完（回合开始）后告警，避免跨包加载顺序造成误报 |
| `<DeepResistanceLimit/>` 里没有任何可用条目 | 回合开始时告警 |

### 4.3 示例

单个 affliction：

```xml
<npc identifier="deep_co_soldier" commonness="0" tags="bandit" job="deep_medicaldoctor_enemy" ...>
    <DeepResistanceLimit>
        <DeepTargetAffliction deep_target="gunshotwound" deep_limitmax="0.8" />
    </DeepResistanceLimit>
    <ItemSet commonness="0.5"> ... </ItemSet>
</npc>
```

多个 affliction 共用上限 + 另一条单独配置（同一 affliction 取最小值）：

```xml
<DeepResistanceLimit>
    <DeepTargetAffliction deep_target="gunshotwound,bleeding" deep_limitmax="0.8" />
    <DeepTargetAffliction deep_target="gunshotwound" deep_limitmax="0.6" />   <!-- 最终 gunshotwound = 0.6 -->
</DeepResistanceLimit>
```

### 4.4 行为与验收

- 钩子：`Character.ApplyAttack(...)`（8 参）前缀 / 后缀 / finalizer 维护「该目标正处于穿透窗口」的深度；
  `CharacterHealth.GetResistance(AfflictionPrefab, LimbType)` 后缀用 `ref float __result` 压上限。
- 缓存时机：`Install()`（best effort）→ `OnContentLoaded()` → 每回合 `RoundStarted()`（最后一次传 `contentFinal: true`，
  此时所有内容包的 NPC set 都已加载完，才会报「deep_target 匹配不到 affliction」）。
- 日志：
  - 安装：`[ResistanceLimit] resistance limits are driven by <DeepResistanceLimit> in NPC XML.`
  - 有规则：`[ResistanceLimit] 137 NPC(s) with resistance limits: gunshotwound <= 0.8`（DDA 72 + Supporter-Pack 65）
  - 无规则：`[ResistanceLimit] no NPC defines <DeepResistanceLimit>; resistance stays vanilla.`
- 2026-12-12 专服验收（沙盒回合）：

| 用例 | 结果 |
|---|---|
| 启动/回合日志 | 启动时 `72 NPC(s)`（DDA 包加载完）；回合开始时 `137 NPC(s)`（+Support-Pack 的 65 个 Pigcat NPC） |
| `list_harmony_patches` | `Character.ApplyAttack` 有 prefix/postfix/finalizer，`CharacterHealth.GetResistance` 有 postfix，owner = `Deep-Diving-ArmoryServer` |
| 生成的 NPC 的 `HumanPrefab` | `spawnnpc deep_co deep_co_soldier` 生成 ID 3247：`HumanPrefab.Identifier.Value = deep_co_soldier`、`JobIdentifier = deep_medicaldoctor_enemy`（运行时 key 与 XML 一致） |
| Supporter-Pack NPC（跨包） | `spawnnpc deep_pigcat_team2 deep_pigcat_team2_qingning inside 2 false` → ID 2776：`HumanPrefab.Identifier = deep_pigcat_team2_qingning`、`JobIdentifier = deep_securityofficer_enemy`（后加载内容包同样命中注册表） |

**验收边界**：clamp 只在「目标对 gunshotwound 的抗性 > 0.8」时可见，而本包现有没有这种配置
（最高是 `chip_headshot_effect_weak` 的 0.8，等于上限，不会变化），所以没有做数值断言；
「压上限」靠窗口逻辑 + 注册表取证，真实数值需要在目标带 >0.8 抗性时观察。

### 4.5 注意

- 原 Lua 的 job 白名单已删除，**「哪些 NPC 生效」完全由 XML 决定**。使用 `deep_medicaldoctor_enemy` /
  `deep_securityofficer_enemy` 的 NPC 都已补上同样的块（保持改造前行为）：
  - DDA 主包 72 个（Coalition / Separatists 各难度 / Pirate / Ghost / Grizzlies，普通+精英，`NPC/**/*.xml`，Tab 缩进）；
  - Supporter-Pack 65 个（`SupporterPack/NPC/Pigcat/Pigcat1.xml` 50 + `Pigcat2.xml` 15，4 空格缩进）。
  两处都只是「配置来源变成 XML」，数值与改造前一致。
- 想给某个 NPC 不同上限：改它的 `deep_limitmax` / 增加 `deep_target`；想关掉某个 NPC：删掉它的 `<DeepResistanceLimit>`。
- `<DeepResistanceLimit>` 只是普通自定义元素，游戏原版解析器会忽略它，不会报未知元素。

## 5. 任务互斥组：`deep_conflictteam`

实现模块：`SharedProject/SharedSource/AvoidMissionConflicts/`

### 5.1 属性

| 项 | 值 |
|---|---|
| 属性名 | `deep_conflictteam` |
| 作用元素 | 任意任务定义元素（`<BeaconMission>` / `<EliminateTargetsMission>` / `<PirateMission>` 等） |
| 取值 | 组名字符串；同一任务可写多个组，用英文逗号分隔 |
| 缺省 | 不写 = 该任务不参与互斥（原版行为） |
| 语义 | 同一地点已选任务中，若某个组出现 ≥2 个任务，就把该组已选任务全部取消（任务回到可选中列表，玩家可重选） |

### 5.2 失败策略

- 属性写了但为空 / 全是逗号 → 忽略该任务的规则并 `DebugConsole.ThrowError`（不会误把任务并进别的组）。
- 组名大小写不敏感，首尾空格会被去掉。
- 组里只有 1 个任务时永远不会冲突；全部内容加载完（回合开始）后会打一条 warning 提示该组无意义。
- 只处理玩家在战役地图上的选择。任务选择有两个入口：单人地图界面的复选框直接调用 `Location.SelectMission(Mission)`，多人状态同步走 `Map.SelectMission(IEnumerable<int>)`；两个入口都挂了 postfix，行为一致。已在进行的任务不受影响。

### 5.3 示例

```xml
<BeaconMission identifier="deep_beacon_fight_pirate_normal" ... deep_conflictteam="deep_beacon_fight">
<BeaconMission identifier="deep_beacon_fight_pirate_hard" ... deep_conflictteam="deep_beacon_fight">
<EliminateTargetsMission identifier="deep_clear_husk_beacon" ... deep_conflictteam="deep_beacon_fight">
```

三个任务同属 `deep_beacon_fight` 组：同一地点只能选其中一个；选第二个时聊天栏提示
`任务冲突: 组[deep_beacon_fight]只能选一个任务, 已取消: ...`。

### 5.4 行为与验收

- 安装：`[AvoidMissionConflicts] conflict groups are driven by mission XML deep_conflictteam attributes.`
- 启动日志（当前 `Missions.xml`）：`[AvoidMissionConflicts] 5 mission(s) in 2 conflict group(s): deep_battleground_fight=[deep_meet_on_the_battleground_coalition, deep_meet_on_the_battleground_separatists]; deep_beacon_fight=[deep_beacon_fight_pirate_hard, deep_beacon_fight_pirate_normal, deep_clear_husk_beacon]`。`deep_battleground_fight` 组来自两个「兵戎相见」残骸任务上的 `deep_conflictteam` 属性（它们同时用 `deep_cleanwreck`，见 §6）。
- 启动时只统计已加载内容包的任务；后加载包的任务在回合开始时补齐（`Warm()` 在这两个时机各跑一次，和 `ResistanceLimit` 的时序一致）。
- 未写属性的任务（例如 `deep_beacon_fight_1`）不参与互斥；想让它加入，直接给对应 XML 元素加同名属性即可。
- 规则缓存按任务 prefab 的 `UintIdentifier` 建表；`MissionPrefab.Prefabs` 是普通 `PrefabCollection`，所以这里能用整数 key（与 NPC 的字符串 key 不同）。

**功能验收（2026-12-13 客户端单人战役）**：用 `ForceUnlockMission` 把任务塞进当前地点，分别触发两个真实入口：

| 用例 | 结果 |
|---|---|
| 单人 UI 路径（`Location.SelectMission` 逐个调用）：`deep_beacon_fight_pirate_normal` + `deep_clear_husk_beacon`（同组） | 第 1 个点选后 **1** 个、第 2 个点选后 **0** 个（两者都被取消） |
| 单人 UI 路径：`deep_beacon_fight_pirate_hard`（有属性）+ `deep_clear_husk_ruin`（无属性） | 1 → 仍 **2**（不误伤） |
| 同步路径（`Map.SelectMission({i1,i2})`）：两个同组任务 | 选中 2 个 → 调用后 **0 个** |

探针要点（LuaCs 客户端）：`cl_lua` 里的全局是 `Game`（不是 `GameMain`），`Game.GameSession.Campaign.Map` 可用；
`Location.GetSelectedMissionIndices()` 在 LuaCs 里返回 nil，所以直接把索引写成 Lua table：`Map.SelectMission({i1,i2})`（LuaCs 会转成 `IEnumerable<int>`）。
单人模式下 `GameMain.Client` 为 null，聊天提示不显示；多人服务端走 `SendChatMessage`（沿用改造前的代码路径）。

### 5.5 注意

- `deep_conflictteam` 是普通属性，游戏原版解析器会忽略它，不会报未知属性。
- 单人地图复选框只调用 `Location.SelectMission`（不经过 `Map.SelectMission`）；取消后补丁会主动触发 `Map.OnMissionsSelected`，否则被取消的复选框会停在勾选状态（原版只在这个事件里同步 tickbox）。
- 多人下只有权威端（专服 / 单人）执行取消；取消后通过 `MultiPlayerCampaign.IncrementLastUpdateIdForFlag(MapAndMissions)` 广播刷新地图界面。

## 6. 战场残骸清理：`deep_cleanwreck`

实现模块：`SharedProject/SharedSource/BattlefieldWreckCleaner/`

原 C# 实现把两个「兵戎相见」战场残骸任务（`deep_meet_on_the_battleground_separatists` / `deep_meet_on_the_battleground_coalition`）
硬编码在代码里；现在改由任务 XML 属性驱动，没写属性的残骸任务保持原版行为。

### 6.1 属性

| 项 | 值 |
|---|---|
| 属性名 | `deep_cleanwreck` |
| 作用元素 | 任意任务定义元素（`<SalvageMission>` / `<BeaconMission>` / `<EliminateTargetsMission>` / `<PirateMission>` 等，即 `MissionPrefab` 的配置元素本身） |
| 取值 | `true` / `false`，大小写不敏感、首尾空格忽略 |
| 缺省 | 不写 / `false` = 不清理（原版行为：残骸会生成尸体、装死 husk、残骸 AI/thalamus） |
| 语义 | `true` = 该任务选中的战场残骸**不生成尸体、不生成装死 husk、不生成残骸 AI**（thalamus 会被原版 `DisableWreckAI` 移除） |
| 判定时机 | 关卡生成期间拦截 `WreckAI.Create` 与 `Level.SpawnCorpses`，按「当前地点已选任务」判定；已生成的关卡不追溯，也不改其他残骸任务行为 |
| 规则键 | 按 `MissionPrefab.UintIdentifier` 建表（`MissionPrefab.Prefabs` 是普通 `PrefabCollection`，可用整数 key） |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次（与 `deep_conflictteam` / `ResistanceLimit` 一致；后加载内容包的任务在本次回合开始才补齐，**对之后的回合生效**） |

### 6.2 失败策略

- 值既不是 `true` 也不是 `false`（如 `deep_cleanwreck="yes"`、`deep_cleanwreck=""`）→ 忽略该任务并 `DebugConsole.ThrowError`，**不会误清理**。
- 属性名拼错（如 `deep_clean-wreck`）= 视为未写，该任务保持原版行为。
- 失败方向是「保留原版残骸」：宁可不清，也不会因为配置笔误把残骸清干净。

### 6.3 示例

```xml
<SalvageMission identifier="deep_meet_on_the_battleground_separatists" tags="deep_salvagewreck" wreckTags="deep_meet_on_the_battleground" type="SalvageWreck" difficulty="5" commonness="0" reward="12000" achievementidentifier="deep_meet_on_the_battleground_separatists" spawntype="wreck" itemidentifier="deep_separatist_confidential_information" containertag="deep_securecontainer" PickedUpMessage="missionmessage.deep_meet_on_the_battleground_separatists.pickedup" deep_conflictteam="deep_battleground_fight" deep_cleanwreck="true" deep_fixroundspawn="true" deep_allowenemypatrol="true">
```

「兵戎相见」的另一个任务 `deep_meet_on_the_battleground_coalition` 同样标了 `deep_cleanwreck="true"`（同时带 `deep_conflictteam` / `deep_fixroundspawn` / `deep_allowenemypatrol`，分别见 §5、§9、§13）；
想给别的残骸任务也清理，直接给对应的任务元素加同名属性即可。

### 6.4 行为与验收

- 钩子：`WreckAI.Create` 前缀返回 `null`（原版随后会 `DisableWreckAI`，thalamus 不生成）；`Level.SpawnCorpses` 前缀跳过生成（尸体与装死 husk 都不出现）。
- 只按「当前地点已选任务」判定：没被标记的任务、以及没选中的任务，残骸照旧生成。
- 启动日志：
  - 有规则：`[BattlefieldWreckCleaner] 2 mission(s) marked deep_cleanwreck: deep_meet_on_the_battleground_coalition, deep_meet_on_the_battleground_separatists`
  - 无规则：`[BattlefieldWreckCleaner] no mission defines deep_cleanwreck; battlefield wrecks keep corpses and wreck AI.`
  - 安装：`[BattlefieldWreckCleaner] battlefield wreck cleaning is driven by the deep_cleanwreck mission XML attribute.`
- 验收口径（2026-12-13，客户端 + 专服）：
  - 客户端与专服启动日志各出现 `2 mission(s) marked deep_cleanwreck` 一行（两条规则）；
  - `list_harmony_patches` 确认 `WreckAI.Create` / `Level.SpawnCorpses` 已挂补丁（owner = `Deep-Diving-ArmoryClient` / `Deep-Diving-ArmoryServer`）。

**验收边界**：真实战场残骸关卡需要战役推进到对应任务才会生成，沙盒回合无法端到端观察
「尸体 / husk / 残骸 AI 确实没有生成」；以上只证明规则缓存与补丁登记，**不能写成已端到端验证**。

### 6.5 注意

- `deep_cleanwreck` 是普通属性，游戏原版解析器会忽略它，不会报未知属性。
- 当前只有「兵戎相见」的两个任务标了 `deep_cleanwreck="true"`（`Missions/Missions.xml`）；其他残骸任务不写 = 原版行为。
- 判断发生在关卡生成期间，已经生成完毕的关卡不会追溯清理。
- 与 `deep_conflictteam` 写在同一个任务元素上互不影响，两个属性各管一件事。

## 7. 禁止占领前哨：`deep_allowclaim`

实现模块：`SharedProject/SharedSource/BlockOutpostClaim/`

原 C# 实现把两个地点类型 ID（`deep_outpost_fight` 交战区、`deep_mobile_city_typhoon` 移动城市）硬编码在代码里，
用于禁止 Home & Harbor DLC 的「占领前哨」提示；现在改由地点类型 XML 属性驱动，没写属性的地点类型保持原版行为。

### 7.1 属性

| 项 | 值 |
|---|---|
| 属性名 | `deep_allowclaim` |
| 作用元素 | `LocationType` 定义元素：`map/LocationTypes.xml` 里的 `<deep_mobile_city_typhoon>` / `<deep_outpost_fight>` 这类元素，即 `LocationType` prefab 的配置元素本身 |
| 取值 | `true` / `false`，大小写不敏感、首尾空格忽略 |
| 缺省 | 不写 / `true` = 允许占领（原版行为，可触发占领事件） |
| 语义 | `false` = 该地点类型的回合起始地点**禁止触发** DLC 占领提示（`outpostclaimable` / `outpostconquered` 两个事件标签）：事件不入队、不弹对话、不产生网络广播 |
| 判定时机 | `EventManager.TryTriggerEvent(Identifier, Identifier, ContentPackage)` 前缀；按「本回合起始地点类型」（`Level.Loaded.StartLocation.Type`）判定。事件标签本身仍写死在代码里，不是 XML 属性 |
| 执行端 | 只由权威端执行（专服 / 单人）；多人客户端不拦截（事件本来只由服务器入队） |
| 规则键 | 按 `LocationType.UintIdentifier` 建表（`LocationType.Prefabs` 是普通 `PrefabCollection`，`ConfigElement` 是 **public readonly** 字段） |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次；后加载内容包里的地点类型要等回合开始这次才补齐，**从下一个回合起生效**（与 §6.1 的 `deep_cleanwreck` 时序限制相同）。`RoundStarted` 钩子与 HnH 自己的回合开始占领提示谁先跑没有保证，但这两个地点类型的原版 `AllowClaimingWhenPopulationLow="false"` 已挡掉该路径 |

### 7.2 失败策略

- 值既不是 `true` 也不是 `false`（如 `deep_allowclaim="yes"`、`deep_allowclaim=""`）→ `DebugConsole.ThrowError` 并忽略该地点类型（视为允许），**不会误拦**。
- 属性名拼错（如 `deep_allow-cliam`）= 视为未写，该地点类型保持原版行为（允许占领）。
- 失败方向是「允许占领」：宁可漏拦一个地点类型，也不会因为配置笔误把可占领的地点类型全部拦掉。
- 只有显式写 `false` 的地点类型才进入拦截集合；未写 / `true` / 非法值都走原版逻辑。

### 7.3 示例

```xml
<deep_mobile_city_typhoon identifier="deep_mobile_city_typhoon" replaceinradiation="deep_mobile_city_typhoon" nameidentifiers="city" commonnessperzone="1: 0.5, 2: 1,3: 1,4: 1,5: 1" mincountperzone="1: 1" AllowAsBiomeGate="false" AllowClaimingWhenPopulationLow="false" deep_allowclaim="false">
```

「交战区」的另一个地点类型 `deep_outpost_fight` 同样标了 `deep_allowclaim="false"`；
想给别的地点类型也禁止占领，直接给对应的地点类型元素加同名属性即可。

### 7.4 行为与验收

- 钩子：`EventManager.TryTriggerEvent(Identifier, Identifier, ContentPackage)` 前缀；事件标签命中 `outpostclaimable` / `outpostconquered`、且 `Level.Loaded.StartLocation.Type` 在拦截表里时返回 `false`，事件不入队、不弹对话、不产生网络广播。
- 只由权威端执行（专服 / 单人），多人客户端直接放行；事件本来只由服务器入队。
- 启动日志：
  - 安装：`[BlockOutpostClaim] outpost claiming is driven by the deep_allowclaim location type XML attribute.`
  - 有规则：`[BlockOutpostClaim] 2 location type(s) disallow claiming: deep_mobile_city_typhoon, deep_outpost_fight`
  - 无规则：`[BlockOutpostClaim] no location type sets deep_allowclaim="false"; outpost claiming stays vanilla.`
- 规则缓存整体换表、读取端永远看到完整集合；日志按解析后的地点类型列表签名去重（热重载换掉被标记的地点类型但数量不变也会重打，避免每回合刷屏）。
- 验收口径（2026-12-13，客户端 + 专服）：
  - 客户端与专服启动日志各出现 `2 location type(s) disallow claiming` 一行（对应 `map/LocationTypes.xml` 里两处 `deep_allowclaim="false"`）；
  - `list_harmony_patches` 确认 `EventManager.TryTriggerEvent` 已挂补丁（owner = `Deep-Diving-ArmoryClient` / `Deep-Diving-ArmoryServer`）。

**验收边界**：真实占领提示需要战役推进到对应地点类型（交战区 / 移动城市）才会触发，沙盒回合无法端到端观察
「事件确实没入队 / 没弹对话」；以上只证明规则缓存与补丁登记，**不能写成已端到端验证**。

### 7.5 注意

- **不是原版 `AllowClaimingWhenPopulationLow` 的别名**：这两个地点类型本来就带原版 `AllowClaimingWhenPopulationLow="false"`（DLC 内部拦掉低人口 / 废弃两条路径），`deep_allowclaim` 控制的是本插件的统一拦截；二者互为双保险、不是同一个东西，别混淆。
- `deep_allowclaim` 是普通属性，游戏原版解析器会忽略它，不会报未知属性。
- 判定读的是当前 `Level.Loaded.StartLocation.Type`（通常即本回合起始类型）；若回合中因任务完成触发 `LocationTypeChange`（`Missions.xml`）改写了该地点类型，之后的判定会跟随新类型——旧硬编码实现同样如此，不是本次改动引入；已经入队或已经弹出的事件不会被追溯撤回。
- 当前只有交战区 `deep_outpost_fight` 与移动城市 `deep_mobile_city_typhoon` 标了 `deep_allowclaim="false"`（`map/LocationTypes.xml`）；其他地点类型不写 = 原版行为。

## 8. 武器穿透调整：`deep_adjustpenetration`

实现模块：`SharedProject/SharedSource/ChipBodyshotPenetration/`

原 C# 实现把 `chip_bodyshot` 芯片的穿透加成（+0.1）硬编码在代码里；现在改由物品 XML 属性驱动，
没写属性的物品保持原版穿透。原 Lua `Lua/Scripts/PeachTechnology/ChipBodyshotPenetration.lua` 已 `do return end` 停用。

### 8.1 属性

| 项 | 内容 |
|---|---|
| 属性名 | `deep_adjustpenetration` |
| 作用元素 | `<Item>` 元素本身（`ItemPrefab` 的配置元素），例如 `weapon/sight/accessory.xml` 里的 `<Item ... identifier="chip_bodyshot" ... setactive="true" deep_adjustpenetration="0.1">` |
| 取值 | 十进制浮点数（`InvariantCulture` 解析），**允许负数**，如 `0.1`、`-0.05` |
| 缺省 | 不写 = 该物品不调整穿透（原版行为） |
| 语义 | 当该物品位于某把枪的**自身物品栏**（`Item.OwnInventory`，含枪械芯片槽等子容器；该枪没有 `OwnInventory` 时退回 `Item.ContainedItems`）时，该枪发起的攻击穿透值加上该物品的值（合计后夹到 `[0,1]`，见「数值范围」）；多件生效物品**取最大值、不叠加**（与改造前「多枚芯片按 1 枚计」一致；单芯片槽 `capacity=1`/`maxstacksize=1` 本身也装不下多枚，但部分枪有 2 个 `deep_chip` 槽，所以「取最大」是刻意行为） |
| 生效范围 | 只对带 `gunsmith` 标签的武器生效（`gunsmith` 是普通物品 tag，是模块写死的不变量，不是本属性）；子弹经 `Projectile.Launcher` 回溯到枪，直射武器取自身 |
| 生效位置 | `Character.ApplyAttack` 前缀改写最后一个 `ref float penetration` 参数；该参数只在攻击指定了肢体（`targetLimb != null`）时才会传进 `DamageLimb`，无指定肢体时原版不使用穿透（与改造前一致） |
| 数值范围 | 应用调整后最终结果夹到 **[0,1]**：该值进入 `Limb.AddDamage` 的 `Lerp(damageModifier, 1, penetration)`。负值用于**抵消基础穿透**（例如 AP 弹基础穿透 0.5，写 `-0.1` 后为 0.4），但下限 0 保证不会出现负穿透：`Lerp` 若得到负倍率，`CharacterHealth.AddLimbAffliction` 的 stacking 分支会把**已有同种伤**的强度加上负值（等于减伤/治疗），属于必须避免的异常；上限 1 防止笔误把伤害倍率外插到超过「完全穿透」 |
| 规则键 | 按 `ItemPrefab.UintIdentifier` 建表（`ItemPrefab.ConfigElement` 是 public 属性，不需要反射） |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次；**`Install` 里不 Warm**。后加载内容包（如 Supporter-Pack）里的物品要等回合开始那次 `Warm` 才补齐，因此对**之后**的回合生效（本回合 `Level.Generate` 已完成；`RoundStarted` 钩子顺序无保证）。热重载后按解析结果的签名去重打印日志（数量相同但内容变也会重打） |

### 8.2 失败策略

- 值写了但不是数字 / 空值 / `NaN` / `Infinity` → `DebugConsole.ThrowError` 并**忽略该物品**（不调整穿透），失败方向 = 保留原版穿透。
- 属性名拼错（如 `deep_adjust-penetration`）= 视为未写，该物品保持原版行为。
- 负值是合法配置（用于抵消基础穿透），不是错误；最终结果仍夹在 `[0,1]`，所以负值最多把穿透减到 0（无额外穿甲），不会产生负穿透。反例：基础穿透本身为 0 时，`-0.1` 没有可减的量，效果等同于不写。
- 非法值只在「坏值的集合发生变化」时报一次错：`Warm()` 每回合 `RoundStarted` 都会跑，重复报同一条会刷屏。

### 8.3 示例

推进穿透（当前唯一标注物品 `chip_bodyshot`）：

```xml
<Item name="" identifier="chip_bodyshot" category="Weapon" maxstacksize="4"
      Tags="smallitem,deep_chip,deep_accessory" ... setactive="true" deep_adjustpenetration="0.1">
```

降低穿透（负值合法，用来抵消基础穿透；基础穿透为 0 时等于无效）：

```xml
<Item identifier="example_chip" Tags="smallitem,deep_chip,deep_accessory" deep_adjustpenetration="-0.05">
```

显式取消（等价于不写；改成 `0` 也不会改变穿透）：

```xml
deep_adjustpenetration="0"
```

### 8.4 行为与验收

- 钩子：`Character.ApplyAttack(Character, Vector2, Attack, float, Vector2, bool, Limb, float)` 前缀；从 `attack.SourceItem` 经 `Projectile.Launcher` 回溯到枪（直射武器取自身），枪必须带 `gunsmith` 标签，再取枪自身物品栏内规则物品的最大 `deep_adjustpenetration` 值，`Clamp(base + value, 0, 1)` 后写回 `ref float penetration`。
- 双端：客户端与专服各自解析同一份 XML，两端都会走前缀；伤害结算以权威端为准。
- 日志：
  - 安装：`[ChipBodyshotPenetration] penetration is adjusted by the deep_adjustpenetration item XML attribute on gunsmith weapons.`
  - 有规则：`[ChipBodyshotPenetration] 1 item(s) adjust penetration: chip_bodyshot=+0.1`
  - 无规则：`[ChipBodyshotPenetration] no item defines deep_adjustpenetration; installed items do not change penetration.`
  - 非法值：`[ChipBodyshotPenetration] item "..." has an invalid deep_adjustpenetration value "..." (expected a finite number, negative allowed); it is ignored.`（只在坏值集合变化时报一次）
- 验收口径（2026-12-13，客户端 + 专服，最终产物）：
  - 客户端与专服启动日志各出现 `1 item(s) adjust penetration: chip_bodyshot=+0.1` 一行（一条规则，来自 `weapon/sight/accessory.xml`）；
  - `list_harmony_patches` 确认 `Character.ApplyAttack` 已挂前缀（owner = `Deep-Diving-ArmoryClient` / `Deep-Diving-ArmoryServer`）；
  - 功能探针（客户端 test 回合，`cl_lua` 直接调 `ApplyAttack`，不是真实开火）：目标为头戴 `deep_helmet_ranger`（对 `gunshotwound` / `lacerations` 减伤 0.15 且 `deflectprojectiles="true"`）的 Team1 人类，攻击取 `deep_knife` 的 `MeleeWeapon.Attack` 并把 `Attack.SourceItem` 指向被测枪（`deep_AK74M` 单芯片槽 / `deep_m249` 两个芯片槽），命中 `Head`，读 `GetAfflictionStrengthByIdentifier('lacerations', true)` 的增量（`ApplyAttack` 的 `penetration` 参数直接给 0 或 0.5，模拟 0 基础穿透 / AP 弹 0.5 基础穿透）：

    | 场景 | 单次 lacerations 增量 | 与对照之比 | 对应 `Lerp(0.15, 1, t)` |
    |---|---|---|---|
    | 无芯片，穿透传 0（基线） | 1.5 | 1.0 | 0.15 |
    | 芯片 `+0.1`，穿透传 0 | 2.35 | 1.5667 | 0.235 |
    | 无芯片，穿透传 0.5（模拟 AP 基础穿透） | 5.75 | 1.0 | 0.575 |
    | 芯片 `-0.1`，穿透传 0.5 | 4.9 | 0.8522 | 0.49 |
    | 芯片 `-0.1`，穿透传 0 | 1.5 | 1.0 | 0.15（被夹到 0，等于无效） |
    | `deep_m249` 两枚芯片，穿透传 0 | 2.35 | 1.5667 | 0.235（取最大，不叠加成 +0.2） |

    绝对增量里含一个环境倍率（实测约 0.5，与本模块无关），所以看比值；所有比值与对应 `Lerp` 比值精确一致，证明属性值确实进入了 `Lerp` 的穿透参数：`+0.1` 生效、`-0.1` 能抵消基础穿透、基础穿透为 0 时负值被夹到 0（不会产生负倍率）、多枚芯片取最大值不叠加。`-0.1` 那两行为临时把 XML 改成 `-0.1` 的验证，测完已改回 `0.1`。

**验收边界**：穿透值不可直接读取（游戏没有暴露它的属性 / API），只能通过护甲 `deflectprojectiles` 的伤害修正倍率间接观测——穿透进入 `Limb.AddDamage` 的 `Lerp(damageModifier, 1, penetration)`。上述探针是**合成攻击源**直接调用 `ApplyAttack`，走完了「前缀 → `DamageLimb` → `Limb.AddDamage`」整条路径，但不是真实开火；真实弹丸命中依赖 `Projectile.Launcher` 回溯，该分支本次未单独跑（`PeachCombatHelper.SourceGun` 未改动，改造前已在使用）。专服端只验到启动日志与补丁登记（专服沙盒无玩家会自行结束，未做专服伤害探针）；`MoreInformationDisplay` 的穿甲提示改为同源计算，但未逐帧目视核对浮层文本。

### 8.5 注意

- **与改造前的关系**：改造前是硬编码 `chip_bodyshot` 在枪内物品栏就 +0.1，多枚按 **1 枚**计；改造后属性驱动，多件**取最大值**，所以在「基础穿透 + 调整 ≤ 1」的常规场景下与改造前一致。注意两点：①「每把枪最多一个芯片」是错的：部分枪有 **2 个 `deep_chip` 槽**（如 `weapon/machinegun/machinegun_phy/m249.xml:185-190`），每个槽最多 1 枚（`capacity="1" maxstacksize="1"`，不能叠放），取最大值保证两枚也只算 +0.1（改造前同样只算一次），实测 `deep_m249` 装两枚仍与装一枚相同；②若基础穿透本身已经 ≥1（如 PKP 的枪械 `Penetration` + 7N37 的 `Attack.Penetration` ≈ 1.05），上限 clamp 会把最终值压到 1，`+0.1` 被吃掉、甚至比不带芯片的 1.05 略低——这是 `[0,1]` 契约的有意取舍（避免 >1 的伤害倍率外插）。
- `gunsmith` 是普通物品 tag，不是本属性的一部分；只给带该标签的武器生效。
- 属性是伤害结算的唯一来源，代码里不再有芯片 ID 硬编码：任何物品只要写了 `deep_adjustpenetration` 就参与，和它是不是 `chip_bodyshot` 无关。**UI 也已同源**：`ClientProject/ClientSource/MoreInformationDisplay/MoreInformationDisplay.cs` 的「穿甲 / 芯片生效」提示改为调用 `ChipBodyshotPenetrationRules.GetAdjustment` 并同样 `Clamp(0,1)`；徽标显示**实际生效的增量**（夹紧后的差值，正值绿 / 负值红，基础为 0 时负值无效则不显示），显示口径仍是「枪械自身 `RangedWeapon.Penetration` + 芯片调整」，不含弹药 `Attack.Penetration`，与改造前一致。
- 本属性只是**调整**：基础穿透不是 `RangedWeapon.Penetration` 一项，而是 `Attack.DoDamageToLimb` 计算后传进 `ApplyAttack` 的值（`Attack.Penetration` + `RangedWeapon.Penetration`，见游戏源码 `Attack.cs:788-797`）；本模块在该值上加减。其他调用方（如直接调 `ApplyAttack` 的探针）传入多少就是多少。
- 不写 / 属性名拼错 = 原版行为；显式写 `0` 与不写效果相同（但仍会作为一条规则出现在日志里）。
- 调整结果夹到 `[0,1]`：负值只能抵消基础穿透（最多减到 0），正值最多补到 1（完全穿透）。

## 9. 任务回合生成修正：`deep_fixroundspawn`

实现模块：`SharedProject/SharedSource/GateBeaconStation/`

原 C# 实现把 `deep_beacon_fight_pirate_normal`、`deep_beacon_fight_pirate_hard`、
`deep_meet_on_the_battleground_separatists` 三个任务 ID 硬编码在 `GateBeaconStationRule` 里；
现在改由任务 XML 属性驱动，没写属性的任务保持原版行为。原 Lua
`Lua/Scripts/PeachTechnology/GateBeaconStation.lua` 已 `do return end` 停用。

### 9.1 属性

| 项 | 内容 |
|---|---|
| 属性名 | `deep_fixroundspawn` |
| 作用元素 | 任意任务定义元素（`<BeaconMission>` / `<SalvageMission>` / `<EliminateTargetsMission>` / `<PirateMission>` 等，即 `MissionPrefab` 的配置元素本身） |
| 取值 | `true` / `false`，大小写不敏感、首尾空格忽略 |
| 缺省 | 不写 / `false` = 原版行为：`<BeaconMission>`（唯一重写 `AdjustLevelData` 的任务类型）解锁即立刻写 `HasBeaconStation` / `IsBeaconActive` / `ForceBeaconStation`，取消选中也不回滚；1.15 里 `<SalvageMission>` 走基类空实现，任务侧本来就不写 `LevelData.ForceWreck`（见 §9.5） |
| 语义 | `true` = 该任务启用「修正回合生成」：任务**未选中**时跳过原版 `AdjustLevelData` 的强制写入（不写 `LevelData.HasBeaconStation` / `ForceBeaconStation` / `ForceWreck`），**选中**时写入，**取消选中**时把三个字段回滚到首次强写前的快照（原版随机信标 / 残骸保持原样）。1.15 里实际生效的是信标站三字段；`ForceWreck` 目前没有任务侧写入方（见 §9.5） |
| 门控范围 | `BeaconMission.AdjustLevelData`（信标类任务）与 `Mission.AdjustLevelData`（`SalvageMission` 不 override，走基类）两个前缀；`Location.SelectMission` / `DeselectMission` / `SetSelectedMissionIndices` 三个后缀做地点级对账 |
| 规则键 | 按 `MissionPrefab.UintIdentifier` 建表（`MissionPrefab.Prefabs` 是普通 `PrefabCollection`，可用整数 key；`MissionPrefab.ConfigElement` 是 public 属性） |
| 状态键 | 快照 / 强制表仍按 `<任务 identifier>@<LevelData.Seed>` 字符串键（与 Lua 原脚本一致），**不按回合清理**（战役选态跨回合） |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次；**`Install` 里不 Warm**（本包 `Missions.xml` 晚于 `PluginInfo.xml` 加载，那时 `MissionPrefab.Prefabs` 还空，会打假日志）。`RoundStarted` 钩子顺序无保证且在本回合 `Level.Generate` 之后，所以后加载内容包新增 / 改动的规则对**之后的回合**生效 |

### 9.2 失败策略

- 值既不是 `true` 也不是 `false`（如 `deep_fixroundspawn="yes"`、空值）→ 忽略该任务并 `DebugConsole.ThrowError`，失败方向 = 该任务保持**原版行为**（不门控，不会误跳过强写）。
- 属性名拼错（如 `deep_fix-round-spawn`）= 视为未写，原版行为。
- 非法值按「坏值集合签名」去重：`RoundStarted` 每回合都会重新 `Warm()`，但只有坏值集合变化时（含首次解析）才对每个坏 prefab 报一次错，不会每回合刷屏；正常规则日志同样按解析结果签名去重。
- 与 `deep_conflictteam` / `deep_cleanwreck` 同为「`true` 才生效」类属性，`false` = 显式关闭 = 不写。

### 9.3 示例

```xml
<SalvageMission identifier="deep_meet_on_the_battleground_separatists" tags="deep_salvagewreck" wreckTags="deep_meet_on_the_battleground" type="SalvageWreck" difficulty="5" commonness="0" reward="12000" achievementidentifier="deep_meet_on_the_battleground_separatists" spawntype="wreck" itemidentifier="deep_separatist_confidential_information" containertag="deep_securecontainer" PickedUpMessage="missionmessage.deep_meet_on_the_battleground_separatists.pickedup" deep_conflictteam="deep_battleground_fight" deep_cleanwreck="true" deep_fixroundspawn="true" deep_allowenemypatrol="true">
```

当前 `Missions/Missions.xml` 里标了 `deep_fixroundspawn="true"` 的有 4 个任务：`deep_beacon_fight_pirate_normal`、
`deep_beacon_fight_pirate_hard`、`deep_meet_on_the_battleground_separatists` 与 `deep_meet_on_the_battleground_coalition`。
旧 Lua 白名单是前 3 个；coalition 与 separatists 共用 `wreckTags` 且也标了 `true`——1.15 里残骸任务侧没有 `ForceWreck` 写入点（见 §9.5），
标在残骸任务上是无害 no-op，因此与旧行为一致。`deep_beacon_fight_1` 等其他任务未标。

### 9.4 行为与验收

- 钩子：`BeaconMission.AdjustLevelData` 与 `Mission.AdjustLevelData` 前缀（未选中时 `return false` 跳过原版强写；选中时先 `TakeSnapshot` 再放行）；`Location.SelectMission(Mission)` / `Location.DeselectMission(Mission)` / `Location.SetSelectedMissionIndices(IEnumerable<int>)` 后缀对账。
- 启动日志：
  - 安装：`[GateBeaconStation] beacon and wreck forcing is driven by the deep_fixroundspawn mission XML attribute.`
  - 有规则（当前 4 条，按 identifier 字典序）：`[GateBeaconStation] 4 mission(s) marked deep_fixroundspawn: deep_beacon_fight_pirate_hard, deep_beacon_fight_pirate_normal, deep_meet_on_the_battleground_coalition, deep_meet_on_the_battleground_separatists`
  - 无规则：`[GateBeaconStation] no mission defines deep_fixroundspawn; unselected missions force their beacon and wreck like vanilla.`
  - 非法值：`[GateBeaconStation] mission "<identifier>" has an invalid deep_fixroundspawn value "<原始值>" (expected true or false); it is ignored.`
- 验收口径（2026-12-13，客户端 + 专服）：
  - 2026-12-13 验收记录：客户端与专服启动日志各出现 `3 mission(s) marked deep_fixroundspawn`；当前 XML 里 coalition 也带 `deep_fixroundspawn="true"`，按当前 XML 应为上面那行 4 条（2026-12-16 改名未重跑游戏内验收）；
  - `list_harmony_patches` 确认 `BeaconMission.AdjustLevelData` / `Mission.AdjustLevelData` / `Location.SelectMission` / `Location.DeselectMission` / `Location.SetSelectedMissionIndices` 已挂补丁（owner = `Deep-Diving-ArmoryClient` / `Deep-Diving-ArmoryServer`）。

**验收边界**：沙盒 / 测试回合只能证明「规则缓存 + 补丁登记 + 双端日志」；真正「未选中任务不再强制写入、
选中后写入、取消选中回滚」需要战役推进到对应任务 / 地点才能端到端观察，不能写成已端到端验证。

### 9.5 注意

- `deep_fixroundspawn` 是普通属性，游戏原版解析器会忽略它，不会报未知属性。
- 与 `deep_conflictteam` / `deep_cleanwreck` 可以写在同一个任务元素上，各管一件事、互不影响。
- 只对写了该属性的任务生效；其他任务（含同样用 `beaconTags` / `wreckTags` 的任务）= 原版行为。
- 1.15.38.1 的 `AdjustLevelData` 只有 `BeaconMission` 重写，`SalvageMission` 不 override（基类 `Mission.AdjustLevelData` 是空方法）；`LevelData.ForceWreck` 只有控制台 / 编辑器会写，关卡生成用的是已选任务经 `GetSpecificWreck` 选出的残骸（`Level.cs`）。所以把 `deep_fixroundspawn="true"` 标在残骸任务上是**无害的 no-op**：`deep_meet_on_the_battleground_separatists` 沿用改造前白名单，`deep_meet_on_the_battleground_coalition` 也标了 `true` 但没有行为差异；若后续游戏版本给残骸任务加上写入，现有快照 / 回滚逻辑会直接覆盖它。
- 「未选中」的判定 = 任务不在 `Location.SelectedMissions` 里，且不在 `CampaignMode.Missions`（已加载存档 / 当前回合活动任务）里。

## 10. 属性登记表

以后新增属性/元素先在下面登记一行，再补一节详细说明。

| 属性 | 作用元素 | 取值 | 语义 | 实现模块 |
|---|---|---|---|---|
| `deep_onlyaffectcharacter` | affliction 定义元素 | species 逗号列表 / `*` / `any` / `all` | 限制 affliction 能作用于哪些 species | `AfflictionRestriction` |
| `deep_onlyaffectlimbs` | affliction 定义元素 | `LimbType` 逗号列表 / `*` / `any` / `all` | 限制 affliction 能作用于哪些肢体；`None` = 允许全身 | `AfflictionRestriction` |
| `deep_nocollisionholdable` | `<Item>` 下的 `<Holdable>` / `<MeleeWeapon>` / `<Throwable>` | `true` / `false` | 持具的 pusher 碰撞体不与角色碰撞（仍挡子弹）；需同时 `blocksplayers="true"` | `NoCollisionHoldable` |
| `<DeepResistanceLimit>` | `<npc>` | 子元素集合 | 声明该 NPC 攻击时穿透目标抗性；不写 = 不穿透 | `ResistanceLimit` |
| `<DeepTargetAffliction>` | `<DeepResistanceLimit>` 子元素 | `deep_target`（affliction id/type 逗号列表）+ `deep_limitmax`（0–1） | 该 NPC 攻击期间把目标这些 affliction 的抗性压到 `deep_limitmax`（多条取最小） | `ResistanceLimit` |
| `deep_conflictteam` | 任意任务定义元素（`<BeaconMission>` / `<EliminateTargetsMission>` / `<PirateMission>` 等） | 组名逗号列表 | 同一地点的已选任务里，同组出现 ≥2 个时全部取消；不写 = 不互斥 | `AvoidMissionConflicts` |
| `deep_cleanwreck` | 任意任务定义元素（SalvageMission / BeaconMission 等） | true / false | true = 该任务战场残骸不生成尸体/husk/残骸AI；不写 = 原版行为 | BattlefieldWreckCleaner |
| `deep_allowclaim` | LocationType 定义元素（`map/LocationTypes.xml` 的 `deep_mobile_city_typhoon` / `deep_outpost_fight` 等） | `true` / `false` | false = 该地点类型的回合起始地点禁止触发 DLC 占领提示；不写 = 允许 | BlockOutpostClaim |
| `deep_adjustpenetration` | `<Item>` 元素本身 | 浮点数，允许负值 | 物品在枪的自身物品栏内时，该枪攻击穿透加上该值（多件取最大，只对 gunsmith 武器生效，结果夹到 0..1，负值只能抵消基础穿透）；不写 = 不调整 | ChipBodyshotPenetration |
| `deep_fixroundspawn` | 任意任务定义元素（`<BeaconMission>` / `<SalvageMission>` / `<EliminateTargetsMission>` / `<PirateMission>` 等） | `true` / `false` | true = 该任务只在被选中时才把信标站强写到连接关卡数据，未选中跳过、取消选中回滚；不写 = 原版行为（解锁即强制写入且不回滚）。1.15 里残骸任务侧没有 `ForceWreck` 写入点，标在残骸任务上是无害 no-op | `GateBeaconStation` |
| `deep_targetlimbs` | `<Item>` 元素下 `<DeepLimbDamageMultiplier>` 块内的 `<DeepLimbDamage>` 行 | `LimbType` 逗号列表，或 `*` / `any` / `all` / `None`（= 不限肢体） | 必填。命中肢体在列表内才参与放大；未知 `LimbType` / 缺失 → 忽略该行并报错（见 §11.2） | `LimbDamageMultiplier` |
| `deep_targetafflictions` | 同上 | affliction identifier 逗号列表（如 `gunshotwound`、`lacerations`） | **缺省 / 空值 = `gunshotwound`**（显式例外，见 §11.1）；列出要放大的 affliction | `LimbDamageMultiplier` |
| `deep_multiplier` | 同上 | 正有限浮点（`>0`，可为小数，如 `1.5`、`0.5`） | 必填。命中时强度乘该值（`<1` 为减伤）；同一物品多行取最大值、不叠加；弹药与枪械同时配置时各自独立乘算，不写块 = 不缩放 | `LimbDamageMultiplier` |
| `deep_multiplier_elite` | 同上 | 正有限浮点（`>0`，可为小数，如 `2.25`） | 可选。命中精英深潜敌人（`deep_*_enemy_elite` 职业）时改用该倍率；不写 = 沿用 `deep_multiplier` | `LimbDamageMultiplier` |
| `deep_loadoutammo` | `<Item>`（`<ItemSet>` 内） | 弹药物品 identifier 逗号/分号列表 | 物品生成时把该虚拟弹匣填满首个兼容弹药（无阵营 / 队伍 / 身份限制）；不写 = 空弹匣 | `NpcMagazineLoadout` |
| `deep_allowenemypatrol` | 任意任务定义元素（`<SalvageMission>` 等） | `true` / `false` | true = 该任务残骸（按 `wreckTags` 与残骸 MissionTags 交集匹配）内的敌对 NPC 恢复巡逻与索敌；不写 = 原版行为（残骸敌人不巡逻） | `WreckEnemyPatrol` |
| `deep_noarmshaking` | affliction 定义元素 | `true` / `false` | true = 该 affliction 生效期间角色持械瞄准不因肢体受伤晃动（`AnimController.GetAimWobble` 返回 0）；不写 = 原版抖动 | `NoInjuryShaking` |
| `deep_nolegdeceleration` | affliction 定义元素 | `true` / `false` | true = 生效期间肢体伤害不再降低移速与手部惩罚（`Character.CalculateMovementPenalty` 返回 0）；不写 = 原版惩罚 | `NoInjuryShaking` |
| `<DeepDamageFallOffAll>` | `<Item>`（弹药物品）下的子元素 | 属性见 §15.1：`deep_falloffstartdistance` / `deep_falloffenddistance`（成对，cm）、`deep_mindamagemultiplier`（0–1，默认 0.05）、`deep_inwatermultiplier` / `deep_leviathanmultiplier`（0–1，默认 1） | 该弹药命中时的伤害倍率 = 距离线性衰减 × 水中 × 巨兽；不写 = 任何距离原版伤害 | `DamageFallOff` |
| `deep_friendlydamagemultiplier` | `<Item>` 元素本身（芯片等枪械配件） | 0–1 浮点 | 该物品装在枪的自身物品栏里时，这把枪射出的子弹命中**同队**角色只结算该倍率的非 buff affliction（`0` = 完全挡住友伤，`0.5` = 半伤）；只有真正开火的枪生效，药品/爆炸/近战不受影响 | `NoFriendlyDamage` |
| `deep_blockedcontainers` | `<Item>` 元素本身 | 容器物品 identifier 逗号列表（大小写不敏感，可写多个别名） | 该物品无法放入列表内任意容器的物品栏（即便原版容量/Containable 允许）；不写 = 不受限 | `BlockContainerInsertion` |
| `<DeepBlindBox>` / `<DeepPrize>` | `<ItemSet>` 内 / `<DeepBlindBox>` 内 | `deep_rolls`（抽取次数，默认 1）/ `deep_weight`（相对权重，默认 1） | NPC 出生时按权重抽奖，每抽选一个 `<DeepPrize>`，并把其中的 `<Item>` 按原版 itemset 语义生成；空 `<DeepPrize>` = 空奖；不写 = 原版 itemset 行为 | `SpawnBlindBox` |
| `<DeepEquipEffects>` / `<DeepEffect>` / `<DeepConditional>` | `<Item>` 下 / `<DeepEquipEffects>` 内 / `<DeepEffect>` 内 | 见 §19.1：`deep_source` / `deep_statgroup` / `deep_statskey` / `deep_allow_stacking`（默认按效果自动去重，true 允许同款实例叠加）/ `deep_blockstatgroups` / `deep_condition`（或子元素 `<DeepConditional noenemywithin="eq 700" />` 的结构化条件写法）/ `deep_stacks` / `deep_maxstacks` / `deep_interval` / `deep_blockedbydeepenemy` / `deep_target` / `deep_range` / `deep_fabricaterefund` / `deep_fabricaterefundtags` / `deep_emergencydefibrillation` / `deep_uniquegroup` / `deep_uniquepriority` | 物品被穿戴或装进手持武器时，按效果改角色属性（DeepStat / DeepFlag / DeepTalentMarker / DeepResistance / DeepAffliction / DeepAfflictionModifier / DeepOnHitAffliction）、可选的友方光环、制作材料返还、紧急除颤触发与 Team1 唯一生效组仲裁；`deep_stacks` 可按范围内存活敌人数缩放 `<DeepStat>` 数值（上限 `deep_maxstacks`）；不写 = 原版属性、不参加唯一组 | `AdjustEquipmentStat` |
| `deep_footstepvolumemult` / `deep_footsteprangemult` / `deep_selffootstepvolumemult` / `deep_footstepdoorpenetration` / `deep_footsteppriority` | `<Item>` 元素本身（耳机 / 战术头盔等穿戴装备） | 见 §23.1 | 纯客户端：本地玩家佩戴该装备时放大他人人类脚步声的音量与可闻范围、可选缩放自身脚步音量，并在直线距离 `p * range` 内解除门后闷音 | `HeadsetFootstepAmplifier` |
| `<DeepSpinningBarrels>` | `<Item>` 下的子元素（已注册原生 `ItemComponent` + 客户端 `IDrawableComponent`） | 见 §24.1：`texture` / `sourcerect` / `origin` / `deep_barrelcount` / `deep_muzzleattop` / `deep_pivot` / `deep_spindistance` / `deep_depthdelta` / `deep_maxspinspeed` / `deep_spinupaccel` / `deep_spindownaccel` / `deep_triggertimeout` | 纯客户端：手持武器伪 3D 旋转枪管，扣扳机升速、松手惯性停转；零 Harmony 补丁、走原版视锥剔除与深度直传 | `SpinningBarrels` |
| `<DeepArmor>` | `<Item>` 下的子元素（已注册空宿主 `ItemComponent`，加 `Deep` 前缀避免与 VCE 本体冲突） | 见 §25.1：`deep_type` / `deep_level` / `deep_ricochetchance` / `deep_forcepenoverride` / `deep_aftereffectmultiplier` / `deep_penresistance` / `deep_ignoredamage` / `deep_maxhits` / `deep_maxcondition` / `deep_enablecorrection` / `deep_correctionaffliction` / `deep_correctionmultiplier` / `deep_isplatecarrier` / `deep_ishelmet` / `deep_clamppen` / `deep_protectionarea` / `deep_targetidentifiers` / `deep_targetidentifier`（旧别名，兼容读取）/ `deep_playsound` / `deep_ricochetsound` / `deep_soundrange` | 权威端防弹护甲系统（跳弹、穿深等级、插板耐久、钝击修正、客户端共享跳弹音效与 `DeepHitmarker` 直连）；不写 = 原版护甲 | `DeepArmor` |
| `deep_zoomoffset` / `deep_zoommultiplier` / `deep_zoomminmultiplier` / `deep_zoommaxmultiplier` / `deep_zoomstep` | `<Item>` 元素本身（瞄具 / 自带倍率的枪械） | 见 §26.1 | 纯客户端：本地玩家瞄准且手持（或枪内安装）带这些属性的物品时，按倍率插值缩放相机 `OffsetAmount`；`deep_zoommultiplier` 为固定倍率，`deep_zoomminmultiplier` + `deep_zoommaxmultiplier` 为滚轮可调区间；不写 = 原版视野 | `SightZoom` |
| `<DeepGrenadeReload>` | `<Item>` 下的自闭合子元素（已注册原生 `ItemComponent`） | 见 §27.1：`deep_style`（`revolver`\|`breakaction`）、`deep_ammo`、`deep_opentime` / `deep_inserttime` / `deep_closetime`、`deep_interruptible`、`deep_opensourcerect`、`deep_opensound` / `deep_insertsound` / `deep_closesound` / `deep_ejectsound`、`deep_ejectdelay` / `deep_ejectparticle` / `deep_ejectsmoke`、`deep_volume` / `deep_range` / `deep_frequencymultiplier` | 极简零分配榴弹发射器真实装填状态机（开仓→逐发插弹→合仓），自动快照合仓贴图与持握基线、程序化平滑动作、追踪实射空壳抛壳、`Use` 拦截锁枪（不污染 `Condition`）与多发战术打断 | `GrenadeReload` |
| `deep_autoarmmode` / `deep_autoarmwidth` / `deep_autoarmheight` / `deep_autoarmcondition` / `deep_autoarminterval` | `<Item>` 元素本身（地雷类物品，`weapon/explosive/explosive.xml`） | 见 §20.1：`deep_autoarmmode` 取 `nonteam1` / `team1` / `any`；其余为正/有限浮点（世界像素或秒） | 已布置地雷在近距按阵营自动引爆（把耐久写成 `deep_autoarmcondition` 以触发 `OnBroken`）；不写 `deep_autoarmmode` = 不启用 | `ClaymoreAutoArm` |
| `deep_conditiontransfer` / `deep_conditiontransferinterval` | `<Item>` 元素本身（容器类物品，如 `deep_plate_repairtable`） | `true` / `false`；正有限浮点秒（默认 `0.25`） | `deep_conditiontransfer="true"` 标记允许执行同容器耐久转移的容器；`deep_conditiontransferinterval` 可调步进周期（下限 `0.05` 秒）；不写 = 不启用 | `ConditionTransfer` |
| `<DeepConditionTransfer>` / `<DeepTransfer>` | `<Item>` 子元素 / `<DeepConditionTransfer>` 子元素 | 见 §21.1：`deep_interval`、`deep_containeronly`；`<DeepTransfer>` 的 `deep_target`（必填）、`deep_source`、`deep_gain`（必填）、`deep_drain`、`deep_full` | 配方声明块：把来源物品的耐久按 `deep_drain / deep_gain` 比例转移给目标物品（`deep_target` 可写物品 identifier 或 tag） | `ConditionTransfer` |
| `deep_attackdistancelimit` / `deep_counterattackbypassseconds` / `deep_attackdistancelimitbypassaffliction` / `deep_canreport` / `deep_forceoffensive` / `deep_targetupdatetimemultiplier` / `deep_spotenemiesinterval` / `deep_nocrouch` / `deep_visionfov` / `deep_randomweaponswitch` / `deep_weaponswitchinterval` | `<Job>` 定义元素（`NPC/deep_jobs.xml` 已标注四深潜敌人职业） | 见 §22.1：正/非负有限浮点 / `true` / `false` / 伤病 identifier | 敌对职业 AI 战斗行为：射程限制（受击后 `deep_counterattackbypassseconds` 内自动放开反击，默认 `1.0`）、呼救与反击、目标扫描节流、视野 FOV、随机换武器等；不写 = 原版行为 | `EnemyBattleBehavior` |
| `deep_enemytier` / `deep_monsterattackbonus` / `deep_upperlimb_gunshot_mult` / `deep_lowerlimb_gunshot_mult` / `deep_suppressstun` / `deep_ignorenofriendlyfire` / `<DeepAbilityModify>` / `<DeepDownedResistance>` / `<DeepNearbyResistance>` / `<DeepAffliction>` | `<Job>` 定义元素及子元素（`NPC/deep_jobs.xml` 已配置四深潜敌人职业） | 见 §34：`common`/`elite`、有限/正有限浮点、`true`/`false`、`StatTypes`、`人数:增量` 档位串（块内属性无 `deep_` 前缀） | XML 驱动敌人职业属性（任意 `StatTypes` 加算与 `AbilityResistance` 乘算）、四肢枪伤倍率、眩晕抑制、友伤芯片豁免、倒地与周围敌人动态抗性曲线；`deep_enemytier` 同时供雷达、回收站、合约及 `<DeepConditional enemytier>` 复用 | `EnemyTalents` |
| `<DeepNpcAbility>` / `<Preset>` | `<npc>` 子元素（主包全部派系与支持者包 `Pigcat1/2.xml`）与 `NPC/deep_npc_abilities.xml` | 见 §35：`preset`、`extends`（逗号分隔）；块内无 `deep_` 前缀 | C# 直算 NPC 能力档案（替代全部 6 派系敌人天赋 XML、占位天赋物品及 `0.1s-5s` `AbilityGroupInterval` 轮询），支持 `Stat` / `Flag` / `Resistance` / `NearbyEnemy` / `AttackBonus` / `SpawnAffliction` / `AllyAura` / `OnDeathAllyAffliction` / `HideWornItems` | `EnemyNpcAbilities` |
| `deep_aiorder` / `deep_aiforceorder` / `deep_aimlimb` / `deep_executeplayers` | affliction 定义元素（`Afflictions/afflictions.xml`） | 见 §22.2：`deep_aiorder`（`dismiss` 或 `OrderPrefab` identifier）、`deep_aiforceorder`（`true`/`false`）、`deep_aimlimb`（`head`/`thigh`/`legs`/`torso`）、`deep_executeplayers`（`true`/`false`） | 伤病触发 AI 指令、强制瞄准目标肢体、不放弃未死玩家；不写 = 不启用 | `EnemyBattleBehavior` |
| `deep_aifleerange` / `deep_aifleethreshold` | `<Item>` 元素本身（手雷等威胁物品，`weapon/explosive/explosive.xml`） | 正有限浮点（世界像素）/ 有限浮点（默认 `90`） | 人类 AI 感知并倒退逃离该威胁物品的半径与触发阈值（`Item.Condition < deep_aifleethreshold` 视为已激活）；不写 `deep_aifleerange` = 不启用 | `EnemyBattleBehavior` |
| `<DeepShotgunReload>` | `<Item>` 下的自闭合子元素（已注册原生 `ItemComponent`） | 见 §28.1：`deep_style`（`pump`\|`semiauto`\|`lever`）、`deep_ammo`、`deep_hangtime` / `deep_inserttime` / `deep_closetime`、`deep_cycledelay` / `deep_cycletime`、`deep_interruptible`、`deep_fastreloadtag` / `deep_fastreloadbatch`、`deep_opensourcerect`、`deep_hangsound` / `deep_insertsound`、`deep_volume` / `deep_range` / `deep_frequencymultiplier` | 霰弹枪真实装填与射后循环状态机（空仓挂机→逐发/弹药带快装→闭锁，射后抽拉/拨杆/枪机循环）；不写 = 原版行为 | `ShotgunReload` |
| `<DeepManualMagazineLoading>` | `<Item>` 下的自闭合子元素（已注册原生 `ItemComponent`） | 无属性 | 虚弹匣手动压弹/卸弹状态机（`weapon/ammo/NewMag/NewMag.xml`）；元素在 2026-12-16 前缀统一中改名为 `<DeepManualMagazineLoading>`，不写 = 原版弹匣行为 | `DDA.AmmoLoading` |
| `<DeepAmmoLoader>` | `<Item>` 下的子元素（原生 `ItemComponent`） | `inputcontainerindex` / `outputcontainerindex` / `targetcontainerindex` / `usesupplystorage` / `textprefix` 是 C# `[Serialize]` 字段，**属性名保持不变**；`canbeselected` / `msg` 为原版 `ItemComponent` 属性 | 弹药装填器；元素名原本已带 `Deep` 前缀，本次不改 | `DeepAmmoLoader` |
| `deep_ragdollseconds` / `deep_ragdollseconds_ragdolled` / `deep_flashseconds` / `deep_blockbyragdoll` | 物品 `<StatusEffect>` 内的 `<Explosion>` 元素（`weapon/explosive/explosive.xml`） | 三个时长是非负有限浮点秒；`deep_blockbyragdoll` 是 `true` / `false`（见 §30） | 该爆炸把范围内存活生物击入布娃娃状态持续配置秒数，并对范围内本地玩家做全屏白屏渐隐贴图闪光（`Screen.ColorFade`，非 affliction）；`deep_blockbyragdoll="true"` 时已处于布娃娃状态的生物跳过闪光（未配置 `deep_ragdollseconds_ragdolled` 时也跳过强制眩晕）；`deep_ragdollseconds_ragdolled` > 0 时对已处于布娃娃状态的生物改为强制眩晕至少该秒数；不写 = 原版爆炸行为 | `StunGrenadeRagdoll` |
| `deep_enable_enemyRadar` / `deep_exclude_enemyRadar` | 任意任务定义元素（`<OutpostDestroyMission>` 等）/ `<npc>` 元素 | `true` / `false`（属性名大小写不敏感，见 §36） | `deep_enable_enemyRadar="true"` 标记本回合启用交战区最后剩余敌人雷达的任务（常驻至回合结束）；`deep_exclude_enemyRadar="true"` 标记不计入雷达剩余敌人数且不被箭头标出的 NPC（如永恒追猎追猎者） | `MissionEnemyRadar` |

## 11. 肢体伤害倍率：`<DeepLimbDamageMultiplier>` / `<DeepLimbDamage>`

实现模块：`SharedProject/SharedSource/LimbDamageMultiplier/`（`LimbDamageMultiplierRules.cs` 解析与缓存、`LimbDamageMultiplierPatch.cs` 挂钩子、`LimbDamageMultiplier.cs` 空宿主组件）。

改造前 C# 把「`deep_mac10` / `deep_thompson` / `deep_ump45` / `deep_vector` 命中六处下肢的 `gunshotwound` ×1.5」硬编码在 `LimbDamageMultiplierRule` 里；现在改由物品 XML 驱动，没写块的武器不受影响。原 Lua `Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua` 已 `do return end` 停用。

### 11.1 属性

| 项 | 内容 |
|---|---|
| 作用元素 | `<Item>`（武器或弹药物品，含实体弹药与 VCE 虚拟弹药）元素下的 `<DeepLimbDamageMultiplier>` 块；块内一行一个 `<DeepLimbDamage ... />`。同一物品可以写多个块，合并成一套规则 |
| `deep_targetlimbs` | **必填**。逗号分隔的 `LimbType` 名，如 `LeftThigh,RightThigh,LeftLeg,RightLeg,LeftFoot,RightFoot`；大小写不敏感、允许空格、自动去重；`*` / `any` / `all` / `None` = 不限制肢体（全身都算）。`None` 在这里是「不做肢体限制」，与其他属性的 `None` 一致，不是某个肢体名 |
| `deep_targetafflictions` | 逗号分隔的 affliction **identifier**（不是 affliction type / 显示名），如 `gunshotwound`、`lacerations`；大小写不敏感、自动去重。**缺省 / 空值 = `gunshotwound`**（见下方「显式例外」） |
| `deep_multiplier` | **必填**。`InvariantCulture` 解析的正有限浮点数且 `>0`（写 `1.5`，不要写 `1,5`）；允许 `<1`（减伤）。同一物品多行匹配到同一命中时取**最大值**，不叠加 |
| `deep_multiplier_elite` | 可选。`InvariantCulture` 解析的正有限浮点数且 `>0`。受击者为精英深潜敌人（`EnemyTalentsPatch.IsElite`，即 `deep_securityofficer_enemy_elite` / `deep_medicaldoctor_enemy_elite`）时改用该值；缺省沿用 `deep_multiplier` |
| 缺省 | 物品没写 `<DeepLimbDamageMultiplier>` 块 = 该物品不缩放任何伤害 |
| 规则键 | 按 `ItemPrefab.UintIdentifier` 建表（`ItemPrefab.Prefabs` 是普通 `PrefabCollection`，可用整数 key；`ItemPrefab.ConfigElement` 是 public 属性） |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次；**`Install` 里不 Warm**。规则日志与坏行日志都按解析结果签名去重，不会每回合刷屏 |

**显式例外**：`deep_targetafflictions` 缺省回退 `gunshotwound` 是有意为之，和 §1「属性缺省 = 该维度不限制」相反 —— 改造前硬编码只放大 `gunshotwound`，若缺省改成「不限制」会让只写 `deep_targetlimbs` 的旧配置悄悄放大其他伤害。要放大别的 affliction 必须显式列出来（该维度本身不支持 `*`）。

### 11.2 失败策略

- `deep_targetlimbs` 缺失 / 空值 / 含未知 `LimbType` → 忽略**该行**并 `DebugConsole.ThrowError`（fail-closed：这一行不生效，不会误放大）；同一物品的其他行照常生效。
- `deep_multiplier` 缺失 / 不是数字 / `NaN` / `Infinity` / `<=0` → 同上。
- `deep_multiplier_elite` 若显式写出但不是数字 / `NaN` / `Infinity` / `<=0` → 同上。
- `<DeepLimbDamageMultiplier>` 块里一行 `<DeepLimbDamage>` 都没有 → 报错并忽略该块（不产生规则）。
- `deep_targetafflictions` 写了不存在的 affliction identifier 不报错，但永远不匹配（效果等同没写）。
- 读取 prefab 集合本身抛异常（例如未来 API 变化）→ 清空规则、一次性报错，并退回**改造前的 4 把 SMG ×1.5 硬编码表**（安全退路）。
- 「零规则」**不**回退硬编码：删掉 XML 里的块 = 主动关闭该武器的倍率。
- 属性名拼错（如 `deep_target-limb`）视为未写：`deep_targetlimbs` 或 `deep_multiplier` 缺失 → 该行报错并忽略。
- 坏值按签名去重（同 §9.2）：`RoundStarted` 每回合重新 `Warm()`，但只有坏值集合变化时（含首次解析）才报错。

### 11.3 示例

```xml
<Item identifier="deep_mac10" ...>
  ...
  <DeepLimbDamageMultiplier>
    <DeepLimbDamage deep_targetlimbs="LeftThigh,RightThigh,LeftLeg,RightLeg,LeftFoot,RightFoot" deep_targetafflictions="gunshotwound" deep_multiplier="1.5" />
  </DeepLimbDamageMultiplier>
</Item>
```

当前 4 把 SMG（`vector` / `mac10` / `thompson` / `ump45`）保留六处下肢、`gunshotwound`、`×1.5`；2026-12-21 起，11 款 12 号霰弹弹药（`weapon/ammo/NewAmmoRound/shotgun_ammo.xml` 的 `deep_12shell_{lead,tit,phy,fu,ap,du}` 与 `weapon/ammo/Legacy/shotgun_ammo.xml` 的 `deep_12shell` / `deep_12shell_{tigershark,boneshark,arrow,aa12}`）已从 `deep_legshot_shotgun_100` 迁移到弹药级 `<DeepLimbDamageMultiplier>`，配置为六处下肢、`gunshotwound`、`deep_multiplier="1.5"`、`deep_multiplier_elite="2.25"`：

```xml
<Item identifier="deep_12shell_lead" ...>
  ...
  <DeepLimbDamageMultiplier>
    <DeepLimbDamage deep_targetlimbs="LeftThigh,RightThigh,LeftLeg,RightLeg,LeftFoot,RightFoot" deep_targetafflictions="gunshotwound" deep_multiplier="1.5" deep_multiplier_elite="2.25" />
  </DeepLimbDamageMultiplier>
</Item>
```

给其他武器或弹药加倍率照抄一行、改 `deep_targetlimbs` / `deep_multiplier`（及可选 `deep_multiplier_elite`）即可，例如只放大右臂枪伤：

```xml
  <DeepLimbDamageMultiplier>
    <DeepLimbDamage deep_targetlimbs="RightArm" deep_targetafflictions="gunshotwound" deep_multiplier="2" />
  </DeepLimbDamageMultiplier>
```

### 11.4 行为与验收

- 钩子：`Character.ApplyAttack` 前缀同时解析**开火弹药**（若 `SourceItem` 为 `VCE_VirtualizedProjectile` 则经 `VirtualizedMagazine.TopIdentifier` 解包；实体弹药允许在 `Removed == true` 后直查不可变 prefab，与 `DamageFallOffPatch.TryResolveRule` 一致）与**开火武器**（共用 `PeachCombatHelper.SourceGun`；若弹药与武器是同一 prefab 则只记一次），命中配置肢体时记录 `(ammoProfile, gunProfile, limb, isElite)`；`CharacterHealth.AddLimbAffliction` 前缀按 `(limb, affliction)` 查表，把 `newAffliction.Strength` 乘上对应倍率（弹药与枪械同时匹配时独立消费位掩码并相乘）。`ApplyAttack` 改用单个 `finalizer` + `out RestoreState __state` 保存/恢复嵌套攻击并确保异常与提前返回不残留记录。
- 抗性：与 Lua 一致**不做**抗性补偿，引擎的抗性步骤照常在原逻辑之后执行。
- 启动/回合日志：
  - 安装：`[LimbDamageMultiplier] limb damage multipliers are driven by the DeepLimbDamageMultiplier item XML element.`
  - 有规则（当前 4 条，按 identifier 字典序）：`[LimbDamageMultiplier] 4 XML rule(s): deep_mac10: x1.5 limbs=[LeftThigh,RightThigh,LeftLeg,RightLeg,LeftFoot,RightFoot] afflictions=[gunshotwound]; deep_thompson: …; deep_ump45: …; deep_vector: …`（规则之间 `; ` 连接，同一物品多行 ` + ` 连接；2026-12-14 起超过 160 字符会以 ` ...` 截断，完整列表只参与变更检测）
  - 无规则：`[LimbDamageMultiplier] no item defines a DeepLimbDamageMultiplier element; limb damage multipliers are inactive.`
  - 坏行：`[LimbDamageMultiplier] item "<identifier>" has an invalid <DeepLimbDamage> row: it <具体原因>.`（例如 `is missing the required "deep_targetlimbs" attribute`、`has an unusable "deep_multiplier" value "0" (expected a positive finite number)`）
- 实测（2026-12-13，客户端 + 专服，沙盒探针；两端加载的均为当天 18:39 重建的 DLL）：
  - 客户端与专服启动日志均出现安装行与 `4 XML rule(s): deep_mac10: x1.5 … deep_vector: x1.5 …`（两端逐字一致）；加载物品时**没有** `Could not find the component "DeepLimbDamageMultiplier"`，也没有坏行报错。
  - `list_harmony_patches` 确认 `Character.ApplyAttack` 与 `CharacterHealth.AddLimbAffliction` 已挂补丁（owner = `Deep-Diving-ArmoryClient` / `Deep-Diving-ArmoryServer`），且与 LuaCs 等其他同目标模块共存。
  - 拿弹药物品的 `Projectile.Attack` 当攻击源、把 `proj.Launcher` 指向枪后 `char:ApplyAttack(nil,pos,atk,0.016,pos,false,limb,0)`，读 `GetAfflictionStrengthByIdentifier('gunshotwound', true)` 的增量，双端同值：`deep_mac10` 打左大腿 **22.5（×1.5）**、左前臂 **15（未配置肢体，×1）**；重复打左大腿增量仍 22.5（不叠乘）；换 `deep_ump45` 打左腿 22.5（×1.5）；不指定枪打右大腿 15（×1）。绝对增量含一个与模块无关的环境倍率（本机为 0.5），只看比值 22.5/15 = 1.5。
  - `deep_targetafflictions` 未命中验证：用 `deep_knife` 的 `MeleeWeapon.Attack` 施加 `lacerations`（20）并走同一枪解析路径，打**已配置肢体**的增量仍是 10（×1，未被放大）→ 只有 `gunshotwound` 会被放大。

**验收边界**：沙盒只能证明「规则缓存 + 补丁登记 + 双端日志 + 单发命中倍率」；真实战斗里的连续射击、多人同步下客户端与专服伤害结算一致性没有逐发核对，不能写成已端到端验证。另外只对 `deep_mac10` / `deep_ump45` 做了射击探针（`deep_thompson` / `deep_vector` 由同一规则表、同一判定路径覆盖），`deep_targetlimbs` 的 `*` / `any` 全身写法与块内多行合并未做游戏内探针（解析逻辑经只读复核）。

### 11.5 注意

- `<DeepLimbDamageMultiplier>` **必须**有已注册的 `ItemComponent` 宿主类 `DeepLimbDamageMultiplier : ItemComponent`（空实现），否则加载物品时 `ItemComponent.Load` 会报 `Could not find the component "DeepLimbDamageMultiplier"`；它只负责让元素被认领，解析全部在 `LimbDamageMultiplierRules` 里。
- `limb == null` 的全身伤害（如爆炸）不处理：本属性只按具体肢体命中生效。
- 不限 species：配置一次对所有角色生效（改造前也只按武器，不区分手持者）。
- 每次攻击的每个 affliction 只放大一次；同一发子弹同时造成多个已配置 affliction 时各自独立放大。
- 删掉 XML 里的块 = 关闭该武器倍率（不会退回硬编码）；只有 prefab 读取异常才回退 4 把 SMG 的旧表。
- 改 XML 后需要重载内容包或重开进程，只重开回合不一定重新读取 XML。

## 12. NPC 与船员弹匣落弹：`deep_loadoutammo`

实现模块：`SharedProject/SharedSource/NpcMagazineLoadout/`

改造前 C# 用「NPC 身份 → 弹药」的硬编码表，在物品生成后延迟重扫背包填弹（细节见 §12.3）；现在完全由 item XML 属性驱动，没写属性的弹匣保持空。

### 12.1 属性

- 作用元素：NPC 定义（`<npc>`）与职业定义（`<Job>`）的 `<ItemSet>` 里的 `<Item>` 元素（即 `HumanPrefab.InitializeItem` / `Job.InitializeJobItem` 会实例化的那些 item 元素；武器内嵌的弹匣 `<Item>` 同样有效）。
- 取值：一个或多个弹药物品的 identifier，用逗号或分号分隔（大小写不敏感）；**首个该弹匣接受的弹药生效**（与改造前「候选列表取首个兼容项」一致）。生成的 XML 目前每个弹匣只写一个值。
- 缺省：不写 = 该物品不填弹（保持空弹匣）。
- 只对带 VCE（Vanilla-Components-Expanded）虚拟弹匣组件（serializable property `LoadedAmmoIdentifiersArray`）的物品有效；写在普通物品上视为配置错误（见 §12.2）。
- 无阵营 / 队伍 / 身份限制：改造前按 NPC 身份表查弹药并跳过 Team1（白名单除外）；现在只看 XML 属性，任何队伍、任何身份只要标了属性就填。

### 12.2 失败策略

- 弹药 identifier 找不到、或与弹匣的 `AllowedAmmoTags` 不兼容 → `DebugConsole.ThrowError` 一次（按「弹匣 identifier + 属性值」签名去重），该弹匣保持空，不回退硬编码表、不猜别的弹药。
- 属性写在非虚拟弹匣物品上 → 同上，一次性报错并忽略。
- 属性值按大小写不敏感解析（如 `57x28round_fu` 会解析到 `57x28round_FU`）；本次 842 个标注值均可解析到已定义物品，没有需要靠该兼容性兜底的笔误。

### 12.3 行为与接线

- 生效时机：**物品生成瞬间**（`Item` 构造函数返回后、放进角色背包 / `Combine` 进武器之前）一次填满：容量取物品 `MaxCondition`（弹匣 `health`，即 VCE `MaxSize`），把每个空位都压入指定弹药（同一弹药重复填满）。
- 这是对旧实现的替换：旧实现用 162 个 NPC 身份 + 4 个职业的硬编码表，在生成后 0.5 s 从 update 钩子重扫背包并最多重试 3 次；旧表与 Team1 白名单连同 `NpcMagazineLoadoutRule.cs` 一起删除，没有延迟队列、没有 `Update` 钩子、没有 `ClearRound`。
- 权威端：专服，或单人客户端（`!GameMain.IsMultiplayer`）；多人客户端不在本地填，依靠 VCE 自带的网络同步。
- 异步补弹（2026-12-13 增，兼容 `SpawnBlindBox`）：经 `EntitySpawner` 直接生成的弹匣（事件状态效果等）没有 itemset 生成上下文，构造期拿不到弹药。补弹路径：① 角色首次从 itemset 学到 `deep_loadoutammo` 时记录「弹匣 prefab → 弹药」hints，并在 0.5 s / 2 s / 5 s 各扫一次角色背包（含枪内）；② 每个无上下文的虚拟弹匣构造后 1 s 按 `Item.GetRootInventoryOwner()` 解析所属角色补填。两条路径都只填**完全空**的弹匣、只对非玩家角色生效。弹药解析顺序：同 prefab 弹匣的 hints 值 → itemset 全部弹药。候选串交给 VCE 兼容性检查，首个兼容项填满、其余拒收。
  盲盒奖池现在**不依赖**这条兜底：`<DeepBlindBox>/<DeepPrize>` 内每个虚拟弹匣都写了 `deep_loadoutammo`（2026-12-14 补齐，Ghost 与 GhostElite 共 64 行），走 §12.3 第一条的「生成瞬间」路径。原「NPC 身份 → 弹药」兜底表 `IdentityAmmo` 已随本次改动删除，未写 `deep_loadoutammo` 的弹匣保持空弹。
- Harmony 目标（install 时找不到就 `ThrowError`）：`HumanPrefab.InitializeItem(Character, ContentXElement, Submarine, HumanPrefab, WayPoint, Item, bool)` 前缀/finalizer、`Job.InitializeJobItem(Character, bool, JobPrefab.JobItem, IEnumerable<JobPrefab.JobItem>, WayPoint, Item)` 前缀/finalizer、`JobPrefab.JobItem(ContentXElement, JobPrefab.JobItem)` 后缀（记录该 item 元素的弹药）、`Item(Rectangle, ItemPrefab, Submarine, bool, ushort)` 后缀（线程静态栈把生成上下文和刚构造的 Item 对上后填弹）。
- 安装日志原文（英文，逐字）：`[NpcMagazineLoadout] NPC and crew magazines are filled from the deep_loadoutammo item XML attribute on spawn.`
- 坏配置报错前缀：`[NpcMagazineLoadout] `，一次性（去重）。

### 12.4 示例

`NPC\Coalition\Coalition.xml` 里 `deep_co_soldier` 的第一个 ItemSet（节选，实际四个弹匣行都已标注）：

```xml
<ItemSet commonness="0.5">
  ...
  <Item identifier="deep_556x45_virtual_30_stanag" amount="4" deep_loadoutammo="556x45round_tit" />
  <Item identifier="deep_57x28_virtual_20_fn57" deep_loadoutammo="57x28round_tit" />
  ...
  <Item identifier="deep_C8-SFW">
    <Item identifier="deep_556x45_virtual_30_stanag" deep_loadoutammo="556x45round_tit" />
  </Item>
  ...
</ItemSet>
```

玩家 / 受雇船员的开局装备同样在 `NPC\Jobs.xml` 的 `<Item>` 行标注（如 `captain` 的 `deep_45acp_virtual_7_m1911` → `45acpround_lead`），不需要身份表。

**12.7×99 档位约定（2026-12-14）**：按阵营分两档。幽灵（`GhostElite.xml` 盲盒 2 处）与灰熊（`Grizzlies.xml` 2 处、`Grizzlies_elite.xml` 2 处 GM6）用 `127x99round_phy`；联盟（`Coalition.xml` 3 处、`CoalitionElite.xml` 3 处）与分离主义（`SeparatistsHard.xml` 2 处、`SeparatistsElite.xml` 2 处）用 `127x99round_tit`。NPC 目录共 16 处，无其它 127x99 弹药值。

### 12.5 验收记录

**静态验收（2026-12-13，改造后未提交工作树）**

- 17 个 XML 文件、842 行弹匣 `<Item>` 加了 `deep_loadoutammo`：DDA 主包 15 个文件 679 行（联盟/精英、分离主义三档、海盗/精英、灰熊/精英、幽灵/精英、前哨 NPC、任务 NPC、DeepNPC、Jobs），Supporter-Pack 2 个文件 163 行（Pigcat1 / Pigcat2）。2026-12-14 又给 `Ghost.xml` / `GhostElite.xml` 的盲盒奖池补了 64 行（Ghost 28、GhostElite 36），总数 906 行。写入为脚本定点插入：「原行 + 一个属性」纯插入、无删改、行数不变、BOM / CRLF 保持；17 个文件全部可被 `XmlDocument` 解析。
- 842 个标注值全部按大小写不敏感解析到已定义 item，842 个 `<Item>` 都有 `<ItemSet>` 祖先。旧身份表 162 个 NPC + 4 个职业共 165 个身份全部有对应标注，没有漏标 / 多标（只迁移旧表覆盖的身份；旧表未配置的 NPC 仍不填弹，与原行为一致）。
- `fast-verify.ps1`（`-Attribute deep_loadoutammo` + 三个 DLL 日志字面量 + docs 登记行 + `.cs`/DLL 时效）：**22 PASS / 0 FAIL**；六个 DLL 均含安装行与两段错误消息字面量。
- 六个产物 Release 构建 0 error / 278 warning（既有基线 276 + 本模块 2 条 CS8600 可空性警告；不为消警告改代码）。

**双端游戏内验收（2026-12-13 21:09 起，客户端 + 专服；两端均为当天 21:03（Windows）/ 21:07（Linux、Mac）重建并重新 `approve-mods` 的 DLL）**

- 双端启动日志逐字一致：`[NpcMagazineLoadout] NPC and crew magazines are filled from the deep_loadoutammo item XML attribute on spawn.`；**没有** `Item constructor not found`、没有 `deep_loadoutammo` / `virtual magazine` 运行期报错、没有旧身份表行。
- `list_harmony_patches` 双端确认四个目标均挂上（owner = `Deep-Diving-ArmoryClient` / `Deep-Diving-ArmoryServer`）：`HumanPrefab.InitializeItem` 7 参（前缀 + finalizer）、`Job.InitializeJobItem` 6 参（前缀 + finalizer）、`JobPrefab+JobItem..ctor` 2 参（后缀）、`Item..ctor(Rectangle, ItemPrefab, Submarine, bool, ushort)` 后缀。

**异步补弹路径（2026-12-13，SpawnBlindBox 兼容）**

- 构建：WindowsSolution Release 0 error / 278 warning（与既有基线一致，未新增警告）。
- 单机测试回合实测：`[NpcMagazineLoadout] ... on spawn.` 安装行正常、无运行期报错；Job 路径弹匣确认满弹（CZ75 `deep_9x19_virtual_15_cz75` Condition=15、MP5 `deep_9x19_virtual_30_mp5` Condition=30、Thompson `deep_45acp_virtual_50_tom50` Condition=50）。
- 盲盒路径（hints 扫描 / owner 补填）需真实 `deep_*` NPC 生成触发；测试环境里 `spawnnpc` 未注册 NPCSet、LuaCs 不暴露 `NPCSet`/`HumanPrefab`（`MapEntityPrefab.FindByIdentifier` 返回 nil），未能构造独立复现，待正常游戏内袭击事件实测确认。

## 13. 残骸敌人巡逻：`deep_allowenemypatrol`

实现模块：`SharedProject/SharedSource/WreckEnemyPatrol/`（`WreckEnemyPatrolRules.cs` 解析与缓存、`WreckEnemyPatrolPatch.cs` 挂钩子）。

改造前 C# 对所有残骸潜艇里的敌对 NPC 无条件恢复巡逻/索敌；现在改为任务 XML 驱动，未标注的任务残骸保持原版行为（敌人在残骸里不巡逻、不主动索敌）。原 Lua `Lua/Scripts/PeachTechnology/WreckEnemyPatrol.lua` 已 `do return end` 停用。

### 13.1 属性

| 项 | 内容 |
|---|---|
| 作用元素 | 任意任务定义元素（`<SalvageMission>` 等） |
| 取值 | `true` / `false`；不写 = 原版行为 |
| 残骸匹配 | 命中残骸的 `ExtraSubmarineInfo.MissionTags` 与标注任务的 `wreckTags` 求交集；标注任务没有 `wreckTags` 时对全部残骸生效 |
| 作用范围 | 仅 TeamID=None 且不在玩家队伍的**人类**敌对角色；玩家船员、被护送 NPC、未标注任务的残骸不受影响 |
| 权威端 | 专服或单人客户端；多人客户端不参与 |
| 规则键 | 遍历 `MissionPrefab.Prefabs`（`ConfigElement` 为 public），汇聚为 `wreckTags` 集合 |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次（`Install` 里不 Warm） |

### 13.2 失败策略

- `deep_allowenemypatrol` 值非法（非 `true` / `false`）→ `DebugConsole.ThrowError`，该任务按未标注处理（fail-safe：不会误启用巡逻）。
- `MissionTags` 缺失（普通残骸）→ 不匹配任何标注任务。

### 13.3 示例

```xml
<SalvageMission identifier="deep_meet_on_the_battleground_separatists" ... wreckTags="deep_meet_on_the_battleground" deep_conflictteam="deep_battleground_fight" deep_cleanwreck="true" deep_fixroundspawn="true" deep_allowenemypatrol="true">
```

### 13.4 验收

- 启动日志（双端）：`[WreckEnemyPatrol] wreck patrol enabled for deep_allowenemypatrol missions: deep_meet_on_the_battleground_coalition, deep_meet_on_the_battleground_separatists`
- `list_harmony_patches` 确认 `SubmarineInfo.get_IsWreck` 与 `AIObjectiveIdle.FindTargetHulls` 已挂载。
- 功能断言：标注任务的残骸回合内，TeamID=None 敌对角色恢复巡逻/索敌；未标注任务的残骸敌人保持原版静止。

2026-12-13 实测（客户端，pid 33024，无信任弹窗）：规则日志逐字匹配上述两任务；`SubmarineInfo.get_IsWreck`（prefix）与 `AIObjectiveIdle.FindTargetHulls`（prefix + finalizer）owner 均为 `Deep-Diving-ArmoryClient`；构建 Release 0 error，Windows 双端产物 `approve-sync` 哈希对齐。残骸内巡逻的端到端断言需进入 `deep_meet_on_the_battleground_*` 任务回合观察，沙盒测试回合无法构造。
- 专服沙盒（`enablecheats` + `spawnnpc deep_co deep_co_soldier inside 2 false`）：
  - Team2 `deep_co_soldier` 的弹匣生成即满：`deep_762x51_virtual_20_kac` 20/20、top `762x51round_tit`、loaded 20；`deep_57x28_virtual_20_fn57` 20/20、top `57x28round_tit`；556 itemset 的 `deep_556x45_virtual_30_stanag` 30/30、top `556x45round_tit`。
  - 武器内嵌弹匣：`deep_C8-SFW` 内的 `deep_556x45_virtual_30_stanag` 30/30、top `556x45round_tit`；`deep_sr25` 内的 `deep_762x51_virtual_20_kac` 20/20（`IsFull:true`）。
  - **Team1**（`inside 1 false`）的 `deep_co_soldier` 也照常填满（4×762 20/20 + 57 20/20）——旧的 Team1 白名单限制已取消。
  - 职业路径：船长 `deep_45acp_virtual_50_tom50` 50/50、top `45acpround_lead`；机械师 2×`deep_9x19_virtual_30_mp5` 30/30。
- 客户端单人 test 回合（客户端即权威端）：受控角色 8×`deep_45acp_virtual_7_m1911` 均为 7/7、top `45acpround_lead`。
- 无填充报错日志。
- 过程记录：第一次构建曾被只读复核发现构造器查找用了 `AccessTools.DeclaredMethod(".ctor")`（HarmonyX 里对构造器返回 null，导致 `Install` 提前 return、所有填充补丁未注册）；改为 `AccessTools.DeclaredConstructor` 后重建六产物、重新 approve，并重新做了上述双端验收。

**验收边界**：工程师 / 安全官职业的 Job 路径未单独采样（船长、机械师已覆盖，三者共用 `Job.InitializeJobItem` 同一路径）；Team1 只采到 762 itemset 一个样本（556 itemset 的 Team1 未采样）；没有做「图形客户端连接专服观察 VCE 弹匣同步」的联机端到端（专服权威填充、客户端单人权威填充分别验证）；交战中 NPC 观察到 2 个备弹匣 condition 0，判断为生成后开火打空（创建时填充已在静止 NPC 上直接观测），不是漏填。842 行 XML 未在游戏内逐条验证，只有静态映射核对。

### 12.6 注意

- 本属性是「物品元素级」属性，不建 prefab 缓存、没有 `Warm()`：XML 在物品生成时直接读取，改 XML 需重载内容包 / 重开进程才生效（与其它属性一致）。
- 同一 NPC 的多个 ItemSet 共用同一身份时，每行都要单独标（XML 生成脚本已按旧表逐个弹匣计算）；弹匣接受的弹药由该弹匣的 `AllowedAmmoTags` 决定，标错口径会被 VCE 拒绝并报错。
- 不要给「散装子弹」物品（如 `deep_12shell_tit`）标该属性，它不是虚拟弹匣。

## 14. 受伤惩罚免疫：`deep_noarmshaking` / `deep_nolegdeceleration`

实现模块：`SharedProject/SharedSource/NoInjuryShaking/`（`NoInjuryShakingRules.cs` 解析与缓存、`NoInjuryShakingPatch.cs` 挂钩子）。

原 Lua `Lua/Scripts/PeachTechnology/NoInjuryShaking.lua` 把 `deep_calm_buff` / `deep_contract_harsh_training_detect` 硬编码为「免疫受伤瞄准抖动 + 移动惩罚」，现已 `do return end` 停用；改成在 affliction 定义元素上声明。

### 14.1 属性

| 项 | 内容 |
|---|---|
| 作用元素 | 任意 `Affliction` 定义元素（`Afflictions/afflictions.xml` 等） |
| 取值 | `true` / `false`；不写 = 原版行为 |
| 生效条件 | 角色身上该 affliction 的 `Strength > 0`（零强度残留不计入，与原 Lua 的 `GetAfflictionStrengthByIdentifier > 0` 一致） |
| `deep_noarmshaking` | `AnimController.GetAimWobble` 前缀直接返回 0：持械瞄准不再因手臂受伤抖动（客户端本地瞄准 + 专服 bot 瞄准都生效） |
| `deep_nolegdeceleration` | `Character.CalculateMovementPenalty` 前缀直接返回 0：覆盖脚部移速惩罚、游泳时手部惩罚、`GetRightHandPenalty` / `GetLeftHandPenalty` / `GetLegPenalty`（原 Lua 也是挂这同一个方法） |
| 规则键 | 反射读 `AfflictionPrefab.configElement`（私有），按 `UintIdentifier` 缓存为位标志，热路径只做一次字典查询 |
| 刷新时机 | `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次（`Install` 里不 Warm）；日志按内容签名去重 |
| 权威端 | 双端都打补丁（纯返回值改写，不产生世界状态） |

### 14.2 失败策略

- 属性值非法（既不是 `true` 也不是 `false`，含空值）→ `DebugConsole.ThrowError`，该属性按未写处理（不会误给免疫）。
- `AfflictionPrefab.configElement` 反射失败 → `ThrowError`，回退到原 Lua 的两个硬编码 affliction（两者都免疫），避免引擎 API 变化静默丢掉止痛药 buff。

### 14.3 示例

```xml
<Affliction name="deep_calm_buff" identifier="deep_calm_buff" type="deep_calm_buff" isbuff="true"
            limbspecific="false" indicatorlimb="Head" maxstrength="1000"
            deep_noarmshaking="true" deep_nolegdeceleration="true">
```

### 14.4 保留的旧机制：`deep_stable_shooting`

`AdjustEquipmentStatvalue.lua` 在角色持有 QBZ（`deep_qbz_191` / `deep_qbz_192`）时给 `CharacterInfo` 写入 `deep_stable_shooting` 存档属性；原 Lua 用它单独抑制瞄准抖动。C# 版保留该分支（只影响 `deep_noarmshaking` 那一半，不影响移动惩罚），否则该天赋效果会失效。

`Afflictions/afflictions.xml` 里该 affliction 定义也声明了 `deep_noarmshaking="true"`，与该模块的属性口径保持一致；但它是 `deep_legacy_marker`，运行时不会以 `Strength > 0` 常挂载（效果 `<Effect strengthchange="-1">`、且只由 talent marker 写入存档 stat 驱动），所以实际生效路径仍是上面的存档 stat 分支，属性只是声明。

### 14.5 性能

- 每次 `GetAimWobble` / `CalculateMovementPenalty` 调用只做一次 `ConditionalWeakTable` 读取 + 时间比较；真正的 affliction 扫描（遍历 `CharacterHealth.GetAllAfflictions`）按角色 0.5 s 一次（与原 Lua 的 TTL 相同），buff 增减最多延迟 0.5 s 生效。
- `Clear()` 挂在 `RoundEnded`，`ConditionalWeakTable.Clear()` 释放上一巡回的每角色状态。

### 14.6 验收（2026-12-13，无头专服 pid 8956）

- 启动日志：`[NoInjuryShaking] injury penalties follow the deep_noarmshaking/deep_nolegdeceleration affliction attributes.` + `[NoInjuryShaking] 2 affliction(s) suppress injury penalties: deep_contract_harsh_training_detect(arms,legs); deep_calm_buff(arms,legs)`（证明属性从 XML 解析，未走硬编码回退）。
- `list_harmony_patches GetAimWobble` / `CalculateMovementPenalty`：prefix owner = `Deep-Diving-ArmoryServer, Version=0.5.197.0`，且 LuaCs 条目消失（Lua 已停用）。
- 功能断言（专服沙盒，角色 2767，右手 `gunshotwound` 30）：
  - 无 buff：`GetRightHandPenalty() = 0.6`（30 / 50 上限）；
  - 施加 `deep_calm_buff`（strength 300）并等 0.8 s：`GetRightHandPenalty() = 0`，同一时刻 `gunshotwound` 仍为 30（免疫生效）；
  - 把 buff 强度置 0 并等 0.8 s：`GetRightHandPenalty() = 0.342`，同一时刻 `gunshotwound = 17.1`（17.1 / 50，惩罚按剩余伤害恢复）。
- 瞄准抖动一半无法用公开 API 断言（`GetAimWobble` 私有，无公开包装），验收口径为「补丁已挂 + 逻辑与 Lua 逐行对齐」；`GetRightHandPenalty` 走的正是同一个 `CalculateMovementPenalty` 前缀。
- 构建：三端 Release 0 error（Windows/Linux/macOS × Client/Server 六产物），`approve-sync` 后 `Data/approvedassemblies.xml` 六条哈希一致。
- 测试注意：专服沙盒回合约 2 分钟自动结束，且受伤 bot 会被治疗，功能断言要在同一角色 ID 上连续完成（用 `Entity.FindEntityByID` 定位，别用列表下标）。

## 15. 弹药伤害衰减：`<DeepDamageFallOffAll>`

实现模块：`SharedProject/SharedSource/DamageFallOff/`（`DamageFallOffRules.cs` 解析与缓存、`DamageFallOffPatch.cs` 挂钩子）。取代 `Lua/Scripts/PeachTechnology/DamageFallOffAll.lua`（已 `do return end`，测试移入 `.UnitTests/Lua/migrated/`）。

旧 Lua 通过 `AdjustEquipmentStatvalue` 写在射手身上的 `deep_damage_fall_off_*_detect` 标记判断距离衰减档位，并用枪的 `deep_condition_100` tag 决定水中/巨兽衰减；现在全部由**射出的弹药本身**声明。

### 15.1 属性

| 属性 | 必填 | 取值 | 语义 |
|---|---|---|---|
| `deep_falloffstartdistance` | 与 `deep_falloffenddistance` 成对 | ≥0 的浮点，单位 cm | 小于该距离不衰减 |
| `deep_falloffenddistance` | 同上 | > `deep_falloffstartdistance` | 大于等于该距离按 `deep_mindamagemultiplier` |
| `deep_mindamagemultiplier` | 否 | 0–1，默认 0.05 | 距离衰减下限 |
| `deep_inwatermultiplier` | 否 | 0–1，默认 1 | 射手或目标在水中时的额外乘数 |
| `deep_leviathanmultiplier` | 否 | 0–1，默认 1 | 射手是人形且目标 `Mass ≥ 3000` 时的额外乘数 |

- 生效点：射出的弹药命中角色时的 affliction 强度（`Character.ApplyAttack` → `CharacterHealth.ApplyDamage` 链路）。
- 距离按射手与目标的 `WorldPosition` 计算；≤150 cm 视为贴脸，不做距离衰减（水中/巨兽乘数仍生效）。
- 三个乘数相乘；只缩放角色伤害，不改结构/物品伤害。
- 虚拟弹匣（VCE）按弹匣当前顶部弹种解析到弹药物品；实体弹丸直接读弹药物品。
- 射手手持的武器里装了 `chip_gun_in_water`（“水中阻力优化”芯片）时忽略 `deep_inwatermultiplier`：距离衰减与 `deep_leviathanmultiplier` 照常，只有水中那一档被免除（同旧 Lua 的 `inWater = false`）。

### 15.2 失败策略

- 只写一个距离属性、`deep_falloffenddistance ≤ deep_falloffstartdistance`、数值无法解析、乘数超出 0–1、元素里没有任何有效值 → 报错并忽略该物品（不会误衰减）。
- 写了不存在的属性名不报错（XElement 忽略未知属性）。

### 15.3 示例

12 号霰弹（600–1200 cm，最低 5%，水中与巨兽再乘）：

```xml
<Item name="" identifier="deep_12shell_lead" ...>
  <DeepDamageFallOffAll deep_falloffstartdistance="600" deep_falloffenddistance="1200" deep_mindamagemultiplier="0.05"
                    deep_inwatermultiplier="0.5" deep_leviathanmultiplier="0.1" />
</Item>
```

9x39（1500–2300 cm）：

```xml
<DeepDamageFallOffAll deep_falloffstartdistance="1500" deep_falloffenddistance="2300" deep_mindamagemultiplier="0.05"
                  deep_inwatermultiplier="0.5" deep_leviathanmultiplier="0.1" />
```

独头弹：不做距离衰减，只保留水中/巨兽乘数（省略距离对即可）：

```xml
<DeepDamageFallOffAll deep_inwatermultiplier="0.5" deep_leviathanmultiplier="0.1" />
```

### 15.4 与旧 Lua 的行为差异

- 不再读取枪的 `deep_condition_100` tag 与 `deepgun_inwater_detect_chip` 标记；`AdjustEquipmentStatvalue` 里对应配置（`WeaponMagazines` 的 falloff 标记、`WeaponChips` 的 `chip_gun_in_water` 标记）已删除。芯片改为 C# 直接读持握武器的 `OwnInventory`，不再经过 Lua 标记（脚本在多人跨巡回可能失效，标记也会残留）。
- 原版 `shotgunshell` 无法携带本元素，改为 `DamageFallOffRules.Warm()` 内置 600–1200/0.05 档（与 `deep_12shell_lead` 同数值，含水中 0.5 / 巨兽 0.1），XML 声明优先于内置；2026-12-17 起，见 §15.9。
- 未声明该元素的弹药（包括其他深潜枪弹药）不再有距离/水中/巨兽衰减；需要时在该弹药物品上补一行即可。
- 当前登记（共 180 种 = XML 179 种 + 内置 1 种；XML 计数 2026-12-16 按当前 XML 实测为 179，与无头专服回合日志 `179 ammo item(s)` 一致；2026-12-17 起汇总日志为 180，见 §15.9）：
  - 主包 175 种：常规 `deep_round` 系弹药 150 种（25 个口径文件 × 6 品质）+ `deep_12shell_*` 6 种（600–1200）+ `deep_12slug_*` 6 种（仅水中/巨兽）+ `9x39round_*` 6 种（1500–2300）+ `SpecialRound.xml` 7 种（仅水中/巨兽）。
  - Supporter Pack 4 种：`gauss_round`、`izanagi_paidaxing_round_fu` / `_ap`（仅水中/巨兽）、`deep_12shell_three`（600–1200，2026-12-16 补齐距离对，见 §15.8）。
  - 不登记：炮塔弹链 `deep_m2_bolt*`、投掷手雷（`grenade` 标签）、发射器没有 `deep_condition_100` 的 `deep_clustermsl_saint`、以及当前未声明该元素的 `40mm_meteorite`——它们原本就不受深潜枪衰减影响，保持原版伤害。

### 15.5 实现与性能

- 两个前缀：`Character.ApplyAttack` 记录本发的倍率（线程静态令牌），`CharacterHealth.ApplyDamage` 把倍率乘到 `AttackResult.Afflictions` 的强度上；同一次射击在同一调用栈内同步完成，不需要按角色缓存或 TTL，也不会把上一次射击的倍率带到下一发。
- 规则表在 `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次，按 `ItemPrefab.UintIdentifier` 建字典；热路径只有一次字典查询与一次距离计算，无分配、无日志。
- `<DeepDamageFallOffAll>` **必须**有已注册的空宿主组件 `DeepDamageFallOffAll : ItemComponent`（`Plugin.cs` 的 `RegisterItemComponents` 注册），否则每创建一个弹药物品实例都会报 `Could not find the component "DeepDamageFallOffAll"`；宿主不存任何状态，解析全部在 `DamageFallOffRules` 里。
- 汇总日志只报数量（`179 ammo item(s) declare damage falloff.`）；其他模块的 Warm 明细统一经 `LogSummary.Shorten` 截到 160 字符，避免长列表刷屏（完整列表仍参与变更检测）。
- 依赖包（如 Supporter Pack）可能晚于本包加载，启动期 `OnContentLoaded` 的 Warm 只覆盖当时已加载的包（日志条数按当时包数为准；2026-12-14 记录为 177）；`RoundStarted` 会重建为全集（当前 179 条），所以实际战斗发生前规则一定是完整的。
- 双端都打补丁（纯数值改写，不产生世界状态）。

### 15.6 验收（2026-12-14 历史记录，无头专服 pid 18004 / 客户端 pid 32756；2026-12-16 改名后验收见 §29）

- 启动日志（双端一致）：`[DamageFallOff] ranged damage follows the DeepDamageFallOffAll element of the fired round.` + `[DamageFallOff] 182 ammo item(s) declare damage falloff.`（2026-12-14 历史记录为 182；2026-12-16 改名后无头专服回合日志与当前 XML 均为 179，见 §15.4 与 §29。2026-12-14 起汇总日志只报数量；其余模块的明细超过 160 字符会以 ` ...` 截断，见 §15.5）。
- `list_harmony_patches`：`Character.ApplyAttack` 与 `CharacterHealth.ApplyDamage` 的 prefix owner = `Deep-Diving-ArmoryServer` / `Deep-Diving-ArmoryClient`。
- 功能断言（专服沙盒，射手 2618、目标 2619、弹药物品 2620 `deep_12shell_lead`；用 `Character.ApplyAttack` + `Projectile.Attack` 直接构造命中，目标 `gunshotwound` 每次清零）：
  - 60 cm、目标在水中：`gunshotwound = 2.5`（基础 5 × 水中 0.5，距离段不衰减）；
  - 1100 cm、目标在水中：`gunshotwound = 0.5208`（5 × 0.20833 × 0.5，0.20833 = 600–1200 线性段在 1100 cm 的值）；
  - 对照无属性弹药 `shotgunshell`：60 cm 与 1100 cm 均为 `4`（无元素 → 距离与水中都不生效）。
- 客户端冷启动直达主菜单（`approvedassemblies.xml` 哈希已同步），日志与补丁登记同专服。
- 断言注意：沙盒回合约 2 分钟自动结束，实体随后销毁；目标被传送到艇外水中时要在同一秒内完成攻击，否则会溺水消失。

**补齐全部深潜弹药（2026-12-14 历史记录；当前计数 179、明细见 §15.4 与 §29）**

- 登记范围扩到 182 种：主包 159 种 `deep_round` 弹药 + 12 号霰弹/独头弹 12 种 + 9x39 6 种 + Supporter Pack 5 种；只写入水中/巨兽乘数（`deep_inwatermultiplier="0.5" deep_leviathanmultiplier="0.1"`），距离档保持原来的只有 12 号霰弹（600–1200）与 9x39（1500–2300）。
- 无解析错误：XML 全部合法，Warm 报告 `0 invalid`。
- 规则加载时序（无头专服 pid 3372，回合 seed `eEnubCze`；客户端 pid 32576 测试回合同样）：启动期日志 `177 ammo item(s)`（Supporter Pack 尚未加载），回合开始后 `182 ammo item(s)`（补齐 Supporter Pack 的 5 种）。（2026-12-14 历史记录；2026-12-16 当前 XML 为主包 175 + Supporter Pack 4 = 179，见 §29。）
- 运行时单次遍历 `ItemPrefab.Prefabs`（2966 个 prefab）在其中数到 182 个带 `<DeepDamageFallOffAll>` 的 item，与 Warm 结果一致。（2026-12-14 历史记录；2026-12-16 按当前 XML 复数为 179。）
- 复核结论：`deep_clustermsl_saint` 的发射器没有 `deep_condition_100`，原本就不吃水中/巨兽衰减，因此不登记；炮塔弹链与手雷同理。

### 15.7 chip_gun_in_water 适配（2026-12-14 追加）

- 实现：`Character.ApplyAttack` 前缀里，`deep_inwatermultiplier < 1` 且射手或目标在水中时，先用 `PeachCombatHelper.SourceGun.Find(attack.SourceItem)` 定位发射武器，再遍历该武器 `OwnInventory` 找 `chip_gun_in_water`；找到就跳过水中乘数。芯片判定绑定“这一发的发射武器”，不是射手身上任意武器。
- 触发顺序：`RangedWeapon.Shoot` 在开火前写 `projectile.Launcher`，命中时 `SourceGun.Find` 直接取到该武器；虚拟弹匣的 `VCE_VirtualizedProjectile` 走同一条路径。
- 与旧 Lua 的差异：旧版靠射手身上的 `deepgun_inwater_detect_chip` 标记，双手各持一把枪时只要其中一把装了芯片就生效；现在只认实际开火的那把。距离衰减与 `deep_leviathanmultiplier` 不受芯片影响（同旧版 `inWater = false`）。
- 验收（无头专服 pid 32808，回合 seed `Q1QR4ePt`；射手 3015 持 `deep_mac10`（3017）+ 弹药物品 3018 `deep_12shell_lead`，目标 3016 在水中、距离 1959 cm ≥ 1200 满衰减档）：
  - 武器无芯片：`gunshotwound = 0.125`（5 × 0.05 距离 × 0.5 水中）；
  - 武器内放入 `chip_gun_in_water` 后：`gunshotwound = 0.25`（5 × 0.05，水中乘数被跳过）；
  - 两者比值正好 2，说明只取消了 `deep_inwatermultiplier`，距离衰减保持不变。
  - 同一轮里生成 `deep_12shell_lead` 后控制台没有 `Could not find the component "DeepDamageFallOffAll"`：宿主组件注册生效（否则每创建一个弹药实例都会报一次）。
- 断言注意：合成命中要手动把 `Projectile.Launcher` 指向武器（真实开火由 `RangedWeapon.Shoot` 自动写入），否则 `SourceGun.Find` 拿不到发射武器。

### 15.8 12 号霰弹距离衰减修复（2026-12-16）

- 现象：用 12 号霰弹（主包 `deep_12shell_*`，以及三管霰弹枪的 `deep_12shell_three`）攻击 1100 cm 外的角色时伤害不衰减。1100 cm 落在 600–1200 cm 线性段内，距离倍率应为 `1 - (1100-600)/(1200-600) × (1-0.05) = 0.20833`。
- 根因：距离衰减只由弹药 XML 的 `<DeepDamageFallOffAll>` 距离对驱动（`DamageFallOffRule.DistanceMultiplier` 在只声明水中/巨兽乘数、没有 `deep_falloffstartdistance` / `deep_falloffenddistance` 距离对时直接返回 1；只写一半或 `end <= start` 会在解析期报错并忽略整条规则）。主包 6 种 `deep_12shell_*` 已声明 600–1200/0.05，但 Supporter Pack 的 `deep_12shell_three`（三管霰弹枪的 `deep_three_mag` 内 `SpawnWithId="deep_12shell_three"`）只写了 `deep_inwatermultiplier="0.5" deep_leviathanmultiplier="0.1"`，缺少距离对，因此 1100 cm 处距离倍率恒为 1；已在 `SupporterPack/Weapon/ammo/NewAmmoRound/SupporterRound.xml` 补齐 `deep_falloffstartdistance="600" deep_falloffenddistance="1200" deep_mindamagemultiplier="0.05"`（与主包 12 号霰弹一致，规则总数仍为 179）。`DamageFallOffPatch` 的 `Attack.SourceItem` 解析：实体弹丸（霰弹直接作为弹药物品）按弹药物品 prefab 查规则，VCE 虚拟弹丸按弹匣 `TopIdentifier` 查规则；两类弹丸都能命中。
- 无头专服实测（2026-12-16，Windows Server Release 19:47 构建，Dugong 沙盒，PID 24728；`Projectile.Shoot` 真实命中，射手/目标均在水中，`Spread=0`、`HitScanCount=1`，目标 `gunshotwound` 清零后读取）：
  - `deep_12shell_three`：344.82 cm（< 600，不衰减）`gunshotwound = 10`、`bleeding = 3.75`；1100 cm `gunshotwound = 2.08333`、`bleeding = 0.78125`；远/近比值 `0.20833`，与线性公式一致（两者同在水的 ×0.5 在比值中约去）。
  - `deep_12shell_lead`（9 弹丸）：300 cm `gunshotwound = 22.5`；1100 cm `gunshotwound = 4.6875`；比值 `0.20833`。
  - 真实武器链路（`deep_1887` 手持，`SwitchableRangedWeapon.Use` → VCE 分发 → `Projectile.Shoot` → `Attack.DoDamageToLimb` → `Character.ApplyAttack`）：258 cm 命中 `gunshotwound = 9.1`、`bleeding = 6.29`；远距离端到端因测试时水体气压伤/传送限制未单独复测，距离衰减复用同一 `ApplyAttack`/`ApplyDamage` 路径（上一条已覆盖 1100 cm）。
- 验证边界：功能断言在无头专服完成；客户端图形进程未重启做端到端复测（双端共用该共享代码，客户端 19:47 构建已含相同字面量）。

### 15.9 原版 12 号霰弹衰减回归修复（2026-12-17）

- 现象：`deep_m870` 0 号槽装**原版** `shotgunshell`（实体弹、打一发删一发，走 `SwitchableRangedWeapon.SelectProjectile` → 霰弹 item 自带 hitscan `Projectile` 的原版路径）攻击 1200 cm 外目标无距离衰减；同批实测 9x39（VCE 虚拟弹匣，`TopIdentifier` 解析到 `9x39round_*`）衰减正常。
- 根因：旧 Lua `classifyShotgunAmmo`（`DamageFallOffAll.lua:85-95`）按弹药物品标识分类，`deep_12slug_*` 不衰减、`deep_12shell_*` **和原版 `shotgunshell`** 都吃 600–1200/0.05 档，且实体弹/虚拟弹同一套分类。C# 移植改为「弹药 XML 自声明」后，原版 prefab 无法携带 `<DeepDamageFallOffAll>`，这条覆盖被静默丢弃（§15.4 原已记录为行为差异）；`deep_12shell_*` 本身不受影响（2026-12-16 无头专服已端到端实测有效，见 §15.8）。
- 修复：`DamageFallOffRules.Warm()` 在 XML 扫描后为 `shotgunshell` 补一条内置规则（600–1200、min 0.05、水中 0.5、巨兽 0.1，与 `deep_12shell_lead` 同数值；`rules.TryAdd` 保证 XML 声明优先）。物理弹与 VCE 虚拟弹两条解析路径最终都落在同一 `TryGet(prefab.UintIdentifier)`，因此 m870 直装与虚拟弹匣两种装填方式都恢复衰减。`shotgunshellblunt` / `shotgunslugexplosive` 旧 Lua 从未覆盖，保持无衰减。
- 附带确认：霰弹「打一发删一发」是原版 hitscan 行为（`Projectile.DoHitscan` 先 `item.Drop`（Projectile.cs:672），`removeonhit` 命中后 0.5 s 延迟删除（Projectile.cs:1387-1398）），与原版霰弹枪一致，不是 bug。
- 加固（2026-12-17）：`TryResolveRule` 直查分支不再因 `source.Removed` 提前退出——实体霰弹出膛瞬间被 `item.Drop`、命中后延迟删除，prefab 内容不可变，直查合法；虚拟弹分支维持原校验。同批新增 `deepfalloff` 诊断命令（status / trace / probe；控制台 `args` **不含命令名**，见 `DebugConsole.cs:2907` 的 `Skip(1)`——首版子命令索引偏移一位导致 `probe` 误入 status 分支，已修正为 `args[0]` 起）。
- **根因二（2026-12-17，探针插桩定位）**：衰减令牌原为「一次命中只许消费一次」（`ApplyDamage` 前缀首笔即清）。但 `deep_talent_all` 的 OnAttack 天赋效果（`Talents/talents_all.xml` 的 `deep_headshot_3x_balance_talent`）会在 `Limb.AddDamage` 内经 `CheckTalents(OnAddDamageAffliction)`（Limb.cs:995）**追加独立的 `ApplyDamage` 入账调用**（`deep_headshot_3` / `deep_bodyshot_30`，`isbuff="true"`、`maxstrength="1"`）——天赋这笔先抢走令牌，霰弹本体的 `gunshotwound/bleeding` 轮到时令牌已空、原额入账。带该天赋的玩家霰弹永远无衰减，而合成探针（不经天赋）各环验证都"对"。全工程检索确认这两个 marker 标识**无任何消费者**（所有爆头机制读的是 `deep_headshot_*` 物品标签，另一套），故按用户指示注释停用该 `AbilityGroupEffect` 块（无功能损失）。
- 修复（令牌窗口化）：令牌改为**整个 `ApplyAttack` 窗口内持续 armed**——窗口内每次命中同一目标的 `ApplyDamage` 都按衰减倍率缩放（霰弹本体与天赋追加伤害一并衰减），由 `ApplyAttack` finalizer 统一清场。同类加固：`NoFriendlyDamage`（同为「首笔消费」空白令牌，marker 虽是 buff 也照抢）同改窗口化；`HeadShotMultiplier` / `LimbDamageMultiplier`（按 profile 标识逐条 bitmask 消费，marker 不在 profile 内故未被抢）在消费处补「入账肢体必须等于武装肢体」门，防未来窗口内错肢体应用抢位。附带发现：marker 缩放经 `Affliction.Strength` setter 会被 `Prefab.MaxStrength` 钳制（100×0.2083→1），现该路径已随天赋块注释消失。
- 验收（2026-12-17，用户单机实测，新 DLL 34 模块）：
  - `deepfalloff` status：`180 falloff rule(s); deep_12shell_lead=rule, shotgunshell=rule`。
  - 真实 m870 霰弹（`deep_12shell_lead`，9 条 hitscan）射击 1217 cm 目标的 trace：`shot deep_12shell_lead(removed=False) -> id 597: d=1217 mult=0.05 water=False leviathan=False armed, consumed`——`ApplyAttack` 前缀解析规则并 arm，`CharacterHealth.ApplyDamage` 前缀消费令牌并把 ×0.05 乘进 `AttackResult.Afflictions`，原方法随后逐条入账（`CharacterHealth.cs:649-660` 遍历的正是这批被缩放的实例）。端到端确认修复生效。
  - 交叉干扰排查：伤害链上 8 个 DDA 模块（AdjustEquipmentStat / DeepArmor / NoFriendlyDamage / HeadShotMultiplier / LimbDamageMultiplier / EnemyBattleBehavior / KillNotification / ContractNoHighPenetration）逐一审阅均不阻断（只读、乘法叠加或门控不触发）；运行时 `list_harmony_patches` 显示 `Character.ApplyAttack` 仅 DDA 补丁，`CharacterHealth.ApplyDamage` 上 `LuaCsForBarotrauma.Events` 事件总线前缀无活跃脚本钩子（该会话仅 7 个 autorun Lua 执行，TSM/Kilo 等 workshop 护甲 Lua 未运行）。
  - 探针比值断言（60 vs 1100 cm，期望 ratio≈0.2083）：插桩版探针 2026-12-17 首跑复现症状（`armed, consumed` 但 ratio=1，霰弹本体入账未缩放），据此定位根因二；窗口化修复 + 天赋块停用部署后，用户实弹复测确认霰弹距离衰减恢复正常（近/远伤害差符合 600–1200 档预期）。

## 16. 友伤缩放：`deep_friendlydamagemultiplier`

实现模块：`SharedProject/SharedSource/NoFriendlyDamage/`（`NoFriendlyDamageRules.cs` 解析与缓存属性、`NoFriendlyDamagePatch.cs` 打两个前缀）。移植自 `Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua`（Lua 已 `do return end`，`init.lua` 里的 `dofile` 已注释）。

### 16.1 属性

| 属性 | 作用元素 | 取值 | 语义 |
|---|---|---|---|
| `deep_friendlydamagemultiplier` | `<Item>` 元素本身 | 0–1 浮点 | 该物品装在枪的自身物品栏（`OwnInventory`，含芯片槽）里时，这把枪射出的子弹命中同队角色只结算该倍率的非 buff affliction；不写 = 不影响友伤 |

- 生效点：`Character.ApplyAttack` 判定本发倍率 → `CharacterHealth.ApplyDamage` 把倍率乘到 `AttackResult.Afflictions` 上（与 `DamageFallOff` 同一套线程静态令牌交接）。
- 只认“子弹”：`attack.SourceItem` 必须带 `Projectile` 组件，且 `Projectile.Launcher`（真实开火时由 `RangedWeapon.Shoot` 写入）存在；药品、投掷物、陷阱、近战都不带 Launcher，原版伤害不变。
- 同队判定 = `attacker.TeamID == target.TeamID`（复制旧 Lua 的 `IsSameTeam`；它的 `TeamID >= 0` 判断因 `CharacterTeamType.None = 0` 恒真，等于没有过滤）。
- 同一把枪里多件都写了该属性时取**最低**倍率（旧 Lua 的配置表也是“命中一条就用那一条”）；`≥1` 视为不生效。
- buff affliction（`IsBuff`）永远不缩放，药品/增益不受影响。
- `deep_enemy_affliction_resistance > 0` 时芯片失效（复制旧配置的 `blockedByEnemyResistance`）。
- 与旧 Lua 的差异：旧版用一张全局“攻击者栈”覆盖所有伤害来源（`Attack.DoDamage` / `Explosion.Explode` / `FireSource.DamageCharacters` 等），并按射手身上的 `friendly_fire` 标记判定，导致**持有芯片的人给友军治疗时治疗量也被清零（止痛药无效）**；现在只认子弹，且令牌由 `ApplyAttack` 后缀清空，不可能泄漏到其它伤害路径。爆炸/火焰不再被缩放（属有意收窄）。
- 加固（2026-12-17，与 DamageFallOff 根因二同批）：令牌原为「首笔 `ApplyDamage` 消费即清」，`deep_talent_all` 的 OnAttack 天赋在攻击窗口内追加的入账调用（现为 buff marker，已随天赋块注释停用）会先抢走令牌、真弹伤害原额入账。已改为**整个 `ApplyAttack` 窗口内持续 armed**，每次命中同一目标的 `ApplyDamage` 都缩放非 buff affliction，finalizer 清场（见 §15.9 根因二）。

### 16.2 示例

友谊护盾芯片（完全挡掉友伤）：

```xml
<Item name="" identifier="chip_friendly_fire" ... deep_friendlydamagemultiplier="0">
```

半伤芯片：

```xml
<Item name="" identifier="some_chip" ... deep_friendlydamagemultiplier="0.5">
```

### 16.3 失败策略

- 值无法解析、非有限数、超出 `[0,1]` → 报错并忽略该物品（不会误改友伤）；同一批坏值只报一次。
- 写了不存在的属性名不报错（XElement 忽略未知属性）。
- 属性在 `OnContentLoaded` 与 `RoundStarted` 各 `Warm()` 一次；规则按 `ItemPrefab.UintIdentifier` 缓存，热路径只有“组件查询 + 物品栏扫描 + 枚举比较”。

### 16.4 验收（2026-12-14，无头专服 pid 18872，回合 seed `mtO1dePS`；客户端 pid 32088）

- 启动日志双端一致：`[NoFriendlyDamage] gunshots follow the deep_friendlydamagemultiplier attribute of items installed in the firing weapon.` + `[NoFriendlyDamage] 1 item(s) declare friendly damage scaling: chip_friendly_fire=0.0`。
- `list_harmony_patches`：`Character.ApplyAttack` 有本模块前缀 + 后缀，`CharacterHealth.ApplyDamage` 有本模块前缀；`ApplyDamage` 上原来的 `LuaCsForBarotrauma` 脚本前缀已消失（Lua 版本停用生效）。
- 功能断言（专服沙盒，射手 2377 持 `deep_mac10`（2387）、弹药物品 2393 `deep_12shell_lead`、目标 2384，每次清零 `gunshotwound` 后近距离合成命中）：
  - 武器无芯片：`gunshotwound = 5`；
  - 武器内放入 `chip_friendly_fire`：`gunshotwound = 0`；
  - 芯片仍在武器内、但 `Projectile.Launcher = nil`（模拟药品/非枪击来源）：`gunshotwound = 5` —— 即旧版“持有芯片导致止痛药无效”的问题不存在；
  - 目标改成 `Team2`（非同队）：`gunshotwound = 5`，友伤缩放不触发。

## 17. 容器准入拦截：`deep_blockedcontainers`

实现模块：`SharedProject/SharedSource/BlockContainerInsertion/`（`BlockContainerInsertionRules.cs` 解析与缓存属性、`BlockContainerInsertionPatch.cs` 打两个前缀）。移植自 `Lua/Scripts/PeachTechnology/BlockContainerInsertion.lua`（Lua 已 `do return end`，`init.lua` 的 `dofile` 已注释）。旧 Lua 把规则写在插件内的 Lua 表里（`deep_gunsmith_weapon` 标签 + 两个容器 identifier 别名），现在规则写在物品自己的 XML 上，其他内容包也能直接使用。

### 17.1 属性

| 属性 | 作用元素 | 取值 | 语义 |
|---|---|---|---|
| `deep_blockedcontainers` | `<Item>` 元素本身 | 容器物品 identifier 逗号列表（大小写不敏感，允许空格，可写多个别名） | 该物品不能放入列表内任意容器的物品栏；不写 = 不受限 |

- 生效点：`ItemContainer.CanBeContained(Item)` 与 `CanBeContained(Item, int)` 两个实例重载前缀；命中返回 `false`，原版准入逻辑不执行。
- 覆盖全部实际放入路径：`ItemInventory.FindAllowedSlot` / `CanBePutInSlot`（客户端拖拽预测、服务器权威校验、bot AI、商店入柜、拖到容器实体上）。**不拦截** `CanBeContained(ItemPrefab)` 重载（只用于 UI 预查询与出生内容物判定，不决定实际放入），也不拦截 `ForceToSlot`（引擎交换失败回滚依赖它）。角色背包 `CharacterInventory` 不走 `CanBeContained`，不受影响。
- 双端各自拦截：客户端拖拽本地即被拒（槽位红框），服务器拦截所有客户端（含未装插件的客户端）与 AI 操作，被拒物品不入柜，服务器随后的纠正事件会同步客户端。

### 17.2 示例

`deep_hk416` 不允许放进 IO 存储终端（两个 identifier 别名覆盖不同版本/分支的内容包）：

```xml
<Item name="" identifier="deep_hk416" ... deep_blockedcontainers="iostorageterminalfixed,iostorage_terminal_fixed">
```

### 17.3 失败策略

- 属性为空或只有逗号/空格 → 报错并忽略该物品（不会误拦）。
- 写了当前未加载内容包的容器 identifier **不报错**，也永不匹配：属性本意就是给可选内容包写别名。该内容包启用后，`Warm()`（`OnContentLoaded` + `RoundStarted`）会重新解析。
- 规则按 `ItemPrefab.UintIdentifier` 缓存；热路径 = 一次字典查询 + 至多几条 identifier 比较（OrdinalIgnoreCase、零分配）。

### 17.4 验收（2026-12-14，无头专服；seed `block2`）

- 启动日志：`[BlockContainerInsertion] items follow the deep_blockedcontainers attribute of their XML definition; listed containers reject them.` + `[BlockContainerInsertion] 1 item prefab(s) refuse container insertion: deep_hk416 -> iostorageterminalfixed, iostorage_terminal_fixed`。
- `list_harmony_patches`：`CanBeContained(Item)`、`CanBeContained(Item, int)` 均只有 `Deep-Diving-ArmoryServer` 前缀，旧 LuaCs 条目已消失（Lua 停用生效）。
- 功能断言：测试服未加载 IO 存储终端内容包，为构造判定临时把 `deep_6sh118` 追加进 `deep_hk416` 的 `deep_blockedcontainers` 并重启一轮，验证后已还原为原始两条别名：
  - `deep_6sh118` 背包对 `deep_hk416`：`CanBeContained(item) = false`、`CanBeContained(item, 0) = false`、`TryPutItem(hk416, 0, ...) = false`；
  - 同一容器对无该属性的 `deep_m4`：`true / true / true`（不影响正常物品）；
  - 真实配置（只写 IO 终端别名）下，hk416 进 `deep_6sh118` 仍为 `true`（不存在误拦）。

## 18. NPC 随机装备池：`<DeepBlindBox>` / `<DeepPrize>`

实现模块：`SharedProject/SharedSource/SpawnBlindBox/`（`BlindBoxRules.cs` 解析与缓存、`BlindBoxPatch.cs` 前缀接管 `HumanPrefab.GiveItems`）。移植自 `Lua/Scripts/PeachTechnology/SpawnBlindBox.lua`（Lua 已 `do return end`，`init.lua` 的 `dofile` 已注释）。旧实现把奖池写在 Lua 表里、靠补给箱 `OnBroken` 的 `<LuaHook>` 触发；现在奖池写在 NPC 的 itemset 里，NPC 出生时就抽奖并发装备。**当前只有幽灵阵营使用盲盒**：`NPC/Ghost/Ghost.xml`（4 个 NPC、11 条池）与 `NPC/Ghost/GhostElite.xml`（5 个 NPC、13 条池），共 24 条；分离士兵已改为纯固定配装。

### 18.1 元素与属性

| 元素/属性 | 位置 | 取值 | 语义 |
|---|---|---|---|
| `<DeepBlindBox>` | `<ItemSet>` 的直接子元素 | — | 一个独立奖池，每次触发独立抽奖 |
| `deep_rolls` | `<DeepBlindBox>` | 非负整数，默认 `1` | 抽奖次数，每次选一个 `<DeepPrize>` 并生成其内容 |
| `<DeepPrize>` | `<DeepBlindBox>` 的直接子元素 | — | 一个奖项（一次抽取的结果），可含 0..n 个 `<Item>` |
| `deep_weight` | `<DeepPrize>` | 非负浮点，默认 `1` | 相对权重，`0` = 永不抽中；池内总和必须 > 0 |
| `<Item>` | `<DeepPrize>` 的直接子元素 | 与原版 itemset 完全一致：`identifier`、`amount`、`equip`、`deep_loadoutammo`、嵌套子 `<Item>` | 该奖项生成的内容 |

- 奖池相互独立：同一条 itemset 里可以并列多个 `<DeepBlindBox>`，各自 `deep_rolls`，互不影响（旧 Lua 的「装备 / 背包 / 武器」三个 hook 即三条 `<DeepBlindBox>`）。
- `<DeepPrize>` 内多个 `<Item>` = 旧 Lua 的 `bundle`（一次抽奖给一套）；嵌套 `<Item>` = 旧 Lua 的 `contains`；空 `<DeepPrize/>` = 旧 Lua 的空 bundle（抽到但什么都不给）。
- `equip="true"` 同时覆盖旧 Lua 的 `equip` 与 `forceEquip`：生成时交给原版 `HumanPrefab.InitializeItem`，按物品 `AllowedSlots` 装备，槽位被占时遗留在物品栏。
- 旧 Lua 的 `tags` / `excludeTags` / `containIn` / `condition` / `quality` **未移植**：现有池都没有用到，需要时按 §10 的约定补。

### 18.2 示例

`NPC/Ghost/Ghost.xml` 里 `deep_ghost_sniper` 的三个独立奖池（节选：服饰池三选一、背包池 50% 空奖、武器池四选一）：

```xml
<!--随机装备: 服饰/护甲-->
<DeepBlindBox deep_rolls="1">
  <DeepPrize deep_weight="50">
    <Item identifier="deep_hpc" equip="true">
      <Item identifier="deep_plate_ceramic_7" amount="1" />
    </Item>
  </DeepPrize>
  <DeepPrize deep_weight="50">
    <Item identifier="deep_Guardian" equip="true">
      <Item identifier="deep_plate_ceramic_7" amount="1" />
    </Item>
  </DeepPrize>
  <DeepPrize deep_weight="50">
    <Item identifier="thor" equip="true">
      <Item identifier="deep_plate_ceramic_7" amount="1" />
    </Item>
  </DeepPrize>
</DeepBlindBox>

<!--随机装备: 背包（50% 空奖）-->
<DeepBlindBox deep_rolls="1">
  <DeepPrize deep_weight="50">
    <Item identifier="deep_ghost_bag" equip="true" />
  </DeepPrize>
  <DeepPrize deep_weight="50" />
</DeepBlindBox>

<!--随机装备: 武器（4 个等权奖项，此处列出第 1 个；其余为 deep_r93 / deep_m700 / deep_sr25）-->
<DeepBlindBox deep_rolls="1">
  <DeepPrize deep_weight="50">
    <Item identifier="deep_AWM">
      <Item identifier="deep_338lm_virtual_10_awm" amount="1" deep_loadoutammo="338lmround_tit" />
      <Item identifier="1_3x_sight" amount="1" />
    </Item>
    <Item identifier="deep_338lm_virtual_10_awm" amount="4" deep_loadoutammo="338lmround_tit" />
  </DeepPrize>
</DeepBlindBox>
```

### 18.3 行为

- 生效点：`HumanPrefab.GiveItems` 前缀。只有该 human prefab 的任一无项声明了 `<DeepBlindBox>` 时才接管，其余 NPC 完全走原版。
- 接管后按原版顺序执行：用同一个 `ToolBox.SelectWeightedRandom(..., randSync)` 选出 itemset，再按文档顺序遍历子元素——普通 `<Item>` 与抽中的 `<DeepPrize>` 内容都调用 `HumanPrefab.InitializeItem`，因此 `equip`、容器嵌套、IdCard、Wifi、服务端网络事件与原版一致。
- 抽奖使用调用方传入的 `Rand.RandSync`（NPC 生成通常是 `ServerAndClient`），客户端与服务端抽到同一奖项。
- `<DeepBlindBox>` 内的虚拟弹匣必须逐个写 `deep_loadoutammo`（与 itemset 的 `<Item>` 完全相同）：奖池弹匣的口径常与 itemset 固定弹匣不同，现在没有身份兜底表，漏写就是空弹匣。
- 旧 Lua 的「补给箱被破坏才发货」被去掉：NPC 一出生就持有随机装备；`NPC/Equipment/Ghost/item.xml` 与 `NPC/Equipment/Separatists/item.xml` 已删除，`filelist.xml` 同步移除。分离士兵不再使用盲盒，`SeparatistsModerate.xml` 里转换出来的 3 条池已删除（该 NPC 回到纯固定配装）。

### 18.4 失败策略

- `<DeepBlindBox>` 没有 `<DeepPrize>` → 报错并忽略该池（该 itemset 的其它内容照常生成）。
- 所有 `<DeepPrize>` 的 `deep_weight` 之和 ≤ 0 → 报错并忽略该池。
- `deep_weight` 为负按 0 处理；`deep_rolls` 为负按 0 处理（不抽）。
- `<Item>` 的 identifier 不存在由原版 `InitializeItem` 报错，与普通 itemset 相同。

### 18.5 验收（2026-12-14，无头专服；seed `blindbox1`）

- 启动日志：`[SpawnBlindBox] NPC itemsets roll their <DeepBlindBox> pools on spawn; the supply crates are no longer needed.` + `[SpawnBlindBox] 24 blind box pool(s) on 9 NPC prefab(s).`
- `list_harmony_patches "GiveItems"`：`HumanPrefab.GiveItems(Character, Submarine, WayPoint, RandSync, Boolean)` 只有 `Deep-Diving-ArmoryServer` 前缀，旧 LuaCs 的 LuaHook 派发已随脚本停用消失。
- `enablecheats` + `spawnnpc deep_separatists_moderate deep_separatist_soldier_moderate inside 2 false`（角色 ID 3152，**该盲盒池已按需求移除**，此条为移除前的验证记录，用于证明同一套代码在三种池组合上都工作）：
  - 固定条目齐全：`idcard` / `deep_tac_mask` / `green_combat_suit` / `6b47_npc` / `deep_pmm` + 弹匣 / `antibleeding1` / `deep_knife`；
  - 服饰池命中第二奖：`tanzan_m22` + `deep_6b13`（内含 `deep_plate_metal_6`）；
  - 背包池命中空奖（无 `deep_bb102`），符合 50% 空奖；
  - 武器池命中 `deep_AKM`：枪内 `deep_762x39_virtual_30_ak103` condition 30，背包另有 4 个同型弹匣均为 30 发；
  - itemset 自带 `deep_loadoutammo` 的 `deep_9x18_virtual_8_9093` condition 8，说明 `NpcMagazineLoadout` 未被影响。
- `spawnnpc deep_ghost deep_ghost_special_forces`（ID 2639）：服饰池命中头奖（`deep_fast_helmet_ghost_origin_npc_thermalgoggles` + `deep_Guardian`）、背包池命中 `deep_t30_black`、武器池命中 `deep_qbz_97`（枪内 stanag condition 30）。
- `spawnnpc deep_ghost_elite deep_ghost_hunter_elite`（ID 3193）：服饰池命中 `deep_Obsidian`、背包池命中 `deep_ghost_bag`、武器池命中 `deep_hk416`，`equip="true"` 使其直接落在双手槽（5/6），枪内 stanag condition 30。
- 同一件物品出现在多个槽位（双手武器 5/6，个别被 AI 再登记的 13）时是同一个 entity ID，不是重复发放。
- 2026-12-14 二次验收（盲盒奖池弹匣改为自带 `deep_loadoutammo`、身份兜底表 `IdentityAmmo` 删除，seed `blindbox3`）：
  - 精英狙击手（ID 2671）：武器池命中 `deep_m82a1`，枪内与备用 `deep_127x99_virtual_10_m82a1` 均 condition 10（`deep_loadoutammo="127x99round_phy"`；原为 `lead`，2026-12-14 全 NPC 统一改为 `phy`）；
  - 追猎者（ID 2685）：武器池命中 `deep_hk416`，背包 4 个 `deep_556x45_virtual_30_stanag` 均 condition 30（`deep_loadoutammo="556x45round_phy"`），全部由 XML 驱动，不再经过身份表。

## 19. 装备属性：`<DeepEquipEffects>` / `<DeepEffect>`

实现模块：`SharedProject/SharedSource/AdjustEquipmentStat/`（`EquipEffects.cs` 空宿主组件、`AdjustEquipmentStatRules.cs` 解析与缓存、`AdjustEquipmentStatLegacy.cs` 旧伤病派生与外部 DLC 兜底、`AdjustEquipmentStatPatch.cs` 生命周期与联机同步）。已**完全替代并停用** `Lua/Scripts/PeachTechnology/AdjustStatvalue/AdjustEquipmentStatvalue.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`），涵盖全部 **276 件物品**（当前工作树 `RoundStarted` 实测 **441 条 `<DeepEffect>`**；419 条是 12-14 历史基线）、无阵营原生属性抵消、109 条旧存档伤病兼容（含联机同步，当前工作树实测）、客户端 VCE/Gunsmith 前置检测及可选外部 DLC 兜底。

### 19.1 元素与属性

| 项 | 内容 |
|---|---|
| 作用元素 | `<Item>` 下的 `<DeepEquipEffects>` 块；块内一个 `<DeepEffect>` = 一个独立效果，可并列多个 |
| `deep_source` | 可选。`held` = 物品本体被**持握**在左/右手时生效；`worn` = 物品本体被**穿戴**在非手部装备槽（含 `Bag` 背负槽及 `DeepSlotExpanded` 自定义槽）时生效；`weapon` = 该物品装在**手持武器**的自身物品栏内才生效；`wearable` = 装在**穿戴物**（不含 `Bag` 背包，自动兼容 `DeepSlotExpanded` 弹挂/目镜/头套槽）内才生效；不写 = 物品本体被穿戴或持握时均生效 |
| `deep_statgroup` | 可选。效果所属组名；被其他生效效果的 `deep_blockstatgroups` 屏蔽时，该效果的 `<DeepStat>` 不应用 |
| `deep_statskey` | 可选。显式去重键（不区分大小写）：同键的生效效果只应用一次（整个效果，含 Stat/Flag/Marker/Resistance/Affliction 等；可跨物品共享同一 key，并作为旧存档 Affliction 兼容 profile 键）。不写时 `<DeepEffect>` 仍默认按「同一 prefab 的同一条效果」自动去重（同一物品的多个实例重复生效只算一次）；需要多份相同物品叠加时写 `deep_allow_stacking="true"` |
| `deep_allow_stacking` | 可选，`true` / `false`，默认 `false`。`false` 时默认去重：同一 prefab 的同一条 `<DeepEffect>` 被多个相同物品实例同时激活（如双持同款、同款配件/插板/芯片重复佩戴）只生效一次；写了 `deep_statskey` 则按该 key 跨来源去重。`true` 时关闭这一条效果的去重，多个实例全部叠加（同时忽略 `deep_statskey`）；非法布尔值 → 加载期报错并忽略该效果 |
| `deep_blockstatgroups` | 可选。逗号分隔组名；本效果生效期间屏蔽这些组的 `<DeepStat>` |
| `deep_condition` | 可选（传统字符串格式，继续兼容；新配置推荐使用 `<DeepConditional>` 子元素）。逗号分隔的逻辑与（AND）条件列表，支持：`crouched`、`inside`、`inwater`、`team1`（`character.TeamID == CharacterTeamType.Team1`，仅玩家队伍生效）、`vitality<=N`、`vitalityratio<=N`、`speed>=N`、`speed<N`、`hostcondition<N`、`hastalent=id1\|id2`、`hasaffliction=id`、`hasitemtag=tag`、`hosttag=tag`、`firemode=N`、`projectile=N`、`hostslot<idx>=id`、`enemywithin=N`、`noenemywithin=N`（`N` 为正的有限数，单位同角色世界坐标；统计同一潜艇内、距离小于 `N`、`!HumanAIController.IsFriendly(character, other)` 的**存活**生物，自身/死亡尸体/已移除角色不计；`enemywithin` 至少存在一个，`noenemywithin` 一个也没有）、`enemycount>=K@N`（同一口径下存活敌人数量至少 `K`，`K` 正、`N` 正有限数）、`haspermanentstat=id`（`Character.Info.GetSavedStatValue(StatTypes.None, id) >= 1`）；未知条件在加载期报错并忽略该效果。与 `<DeepConditional>` 同时存在时按 AND 合并 |
| `<DeepConditional attr="...">` | 可选，`<DeepEffect>` 子元素（可写多个，也可与 `deep_condition` 混用，全部条件按 AND 判定）。每个 XML 属性声明一个条件，属性名不区分大小写：`crouched` / `inside` / `inwater` / `team1` = `true`\|`false`；`vitality`（比较 `character.Vitality`）/ `vitalityratio`（比较 `Vitality/MaxVitality`）/ `speed`（比较 `host.Speed`）/ `hostcondition`（比较 `host.Condition`）= `<op> <有限浮点>`；`enemycount` = `<op> <非负整数> @ <正有限半径>`（存活敌人数）；`firemode` / `projectile` = `<op> <整数>`（比较手持武器 `currentFireModeSelected` / `currentProjectileSelected`）；`enemywithin` / `noenemywithin` = `eq <正有限半径>`（可省略 `eq`，仅允许 `eq`，口径同 `deep_condition`）；`hastalent` = `id1\|id2`；`hasaffliction` / `hasitemtag` / `hosttag` / `haspermanentstat` = identifier；`hostslot<idx>` = 物品 identifier（`idx >= 0`）。`<op>` 支持 `eq` / `ne` / `lt` / `lte` / `gt` / `gte`（亦接受 `le`、`ge`、`!=`、`<`、`<=`、`>`、`>=`）。示例：`<DeepEffect deep_source="wearable"><DeepConditional noenemywithin="eq 700" /><DeepStat deep_stattype="RangedSpreadReduction" deep_value="-0.333333" /></DeepEffect>`。无属性、未知属性名、非法/非有限数值或未知运算符 → 加载期报错并忽略该效果 |
| `deep_stacks` / `deep_maxstacks` | 可选，写在 `<DeepEffect>` 上，用于按范围内存活敌人数线性缩放该效果的所有 `<DeepStat>` 数值，替代多条 `enemycount>=N@R` 阶梯堆叠。`deep_stacks` 取 `enemycount@<正有限半径>`（与 `enemycount` 同口径、同帧缓存复用）；层数 = `min(存活敌人数, deep_maxstacks)`，`0` 层时贡献为 `0`；`deep_maxstacks` 为正整数上限，缺省不封顶，且必须与 `deep_stacks` 同时出现。带 `deep_stacks` 的 `<DeepEffect>` 只允许 `<DeepStat>` 子元素（与 Flag/Marker/Resistance/Affliction/Modifier/OnHit/退款/除颤/`deep_target="allies"` 同元素 → 加载期报错并忽略），并自动按动态效果每 `deep_interval` 重算 + Diff 更新。示例：`<DeepEffect deep_source="wearable" deep_stacks="enemycount@1000" deep_maxstacks="5"><DeepConditional haspermanentstat="deep_machinegunner_light_detect" /><DeepStat deep_stattype="RangedAttackMultiplier" deep_value="0.08" /></DeepEffect>`（1000 内每 1 个存活敌人 +8%，最多 +40%）。非法表达式/非法上限 → 加载期报错并忽略该效果 |
| `deep_target` / `deep_range` | 可选。`deep_target` 取 `self`（默认）或 `allies`；`allies` 必须同时写正的有限 `deep_range`（世界坐标单位），且该 `<DeepEffect>` 只允许包含 `<DeepAffliction>`（不允许 Stat/Flag/Marker/Resistance/退款属性），否则加载期报错并忽略该效果 |
| `deep_fabricaterefund` / `deep_fabricaterefundtags` | 可选。`deep_fabricaterefund` 为 `0..1` 概率（默认 `0` = 不启用）；`deep_fabricaterefundtags` 为逗号分隔的物品 tag 列表（默认 `explosive,grenade`）。仅权威端（单机/专服）在制作完成结算材料时生效，按该概率随机返还一个带这些 tag 的材料；多个生效来源取最大概率 |
| `deep_emergencydefibrillation` | 可选，`true` / `false`，默认 `false`。`true` 时该 `<DeepEffect>` 启用**紧急除颤**：权威端在装备生效期间每 `0.5 s` 检查一次，穿戴者存活且 `Vitality / MaxVitality <= 0` 连续保持 `1 s` 后，对自身施加 `chip_emergency_defibrillation`（等效原天赋 `amount=1.0` 且 `multiplyafflictionsbymaxvitality="true"`：传入强度按 `MaxVitality/100` 预缩放，经原版 `100/MaxVitality` 缩放后最终为满值 `1.0`）；每个角色每轮最多触发 `1` 次，卸下或死亡清空计时，已死亡的当次不消耗次数。需要 `chip_emergency_defibrillation` affliction 存在（缺失加载期报错并忽略该效果）；不接受 `deep_target="allies"`。受 `deep_source`、`deep_blockedbydeepenemy` 约束；若额外写了 `deep_condition`，计时检查时也会实时判定（见 §19.7） |
| `deep_uniquegroup` | 可选，非空的组名字符串（去首尾空白，按 `OrdinalIgnoreCase` 比较）；可写在自身或 `deep_target="allies"` 的 `<DeepEffect>` 上。同组在**所有存活、未移除、`TeamID == Team1` 且装备生效的佩戴者**之间只选一个赢家：先比 `deep_uniquepriority` 最大者，平手取 `Character.ID` 最小者。赢家只应用其同组规则中优先级等于胜出优先级的规则；同一 `EffectRule`（例如赢家身上多枚同款芯片）只计一次，故同队多人、同人叠戴或混戴两枚均不会叠加。落败者不应用该规则的 `DeepStat`、抗性与光环等任何贡献（仍保持周期重算以便赢家离开后接管）。Team1 以外队伍及未写该属性的效果不受此仲裁限制。显式空值 `deep_uniquegroup=""` → 该效果加载期报错并忽略（fail-closed）。详见 §19.8 |
| `deep_uniquepriority` | 可选，有限浮点，默认 `0`，数值越大优先级越高；仅用于 `deep_uniquegroup` 仲裁，可写负数。没有同元素非空 `deep_uniquegroup` 时单独写该属性 → 加载期报错并忽略该效果；非数字、`NaN`、`Infinity` 同样忽略。详见 §19.8 |
| `deep_interval` | 可选，正数秒，默认 0.5；动态条件的检查间隔，实际最小粒度 0.25 s |
| `deep_blockedbydeepenemy` | 可选，true/false。**职业门控**：只对 `deep_medicaldoctor_enemy` 与 `deep_securityofficer_enemy` 两个深潜特殊职业屏蔽该效果（这两个职业的天赋给予 `deep_enemy_affliction_resistance`），其他角色忽略此属性 |
| `<DeepStat deep_stattype deep_value>` | `deep_stattype` 必须是 `StatTypes` 成员（不区分大小写），`deep_value` 为有限浮点；`Character.ChangeStat` 累加 |
| `<DeepFlag deep_name>` | `AbilityFlags` 成员名；`AddAbilityFlag` / 卸下时 `RemoveAbilityFlag` |
| `<DeepTalentMarker deep_name>` | 天赋标记 identifier；装卸时对 `CharacterInfo.ChangeSavedStatValue(StatTypes.None, 1/0, id, …)` |
| `<DeepResistance deep_id deep_multiplier deep_source?>` | 能力抗性；`deep_source` 缺省取 `deep_id`，装卸时 `ChangeAbilityResistance` / `RemoveAbilityResistance` |
| `<DeepAffliction deep_id deep_strength?>` | 施加到 Head 肢体（缺失时回退 `MainLimb`），`deep_strength` 默认 1；卸下时 `ReduceAfflictionOnAllLimbs` 等量撤销 |
| `<DeepAfflictionModifier deep_id deep_addedmultiplier? deep_multiplier? deep_targetlimbs?>` | **出伤修正**（不施加临时 affliction）：当该 `<DeepEffect>` 生效且其 `deep_condition` 在命中瞬间成立时，该角色造成的 `deep_id` affliction 强度乘以 `(1 + Σdeep_addedmultiplier) × Πdeep_multiplier`。`deep_id` 必须已存在；`deep_addedmultiplier`（有限数且 `> -1`，缺省 `0`）与 `deep_multiplier`（正有限数，缺省 `1`）至少写一个。`deep_targetlimbs` 可选，逗号分隔不区分大小写的 `LimbType` 名（`None` 不可作为肢体名）；`*` / `any` / `all` 或不写 = 不限肢体；显式空值、未知名、纯数字 → 整条效果加载期报错并忽略（fail-closed）。同 affliction 的加法与部位乘法可同时存在；受 `deep_statskey` 去重、`deep_blockedbydeepenemy` 与 `deep_source` 约束；`deep_target="allies"` 不接受该节点。命中时实时判定条件，不等周期 tick；由 `Limb.AddDamage` 前缀在护甲/伤害倍率之前直接乘算强度（不向受击者施加临时 affliction），仍随后经过原版抗性/护甲/上限结算。 |
| `<DeepOnHitAffliction deep_id deep_strength?>` | **命中时给受击者施加 affliction**（供被帽/碎甲弹头等芯片直接实现原 OnAttack 天赋）：该 `<DeepEffect>` 的来源为攻击者手持武器内的物品（`deep_source="weapon"`）或手持物品（`held`）且其 `deep_condition` 在命中瞬间成立时，在本次伤害结算前对**受击者**施加该 affliction（`allowStacking: false`，等效原天赋的 `setvalue="true"`；`deep_strength` 默认 `100`，正有限浮点）。`deep_id` 必须是已存在的 affliction；受 `deep_blockedbydeepenemy` 约束；`deep_target="allies"` 不接受该节点。仅权威端（单机/专服）执行，客户端经原版 health 同步获得结果。由 `Limb.AddDamage(Vector2, IEnumerable<Affliction>, bool, float, float, Character)` 前缀执行；不写 = 不施加 |

### 19.2 行为与失败策略

- 无 `<DeepEquipEffects>` 的物品完全走原版，不产生任何补丁开销；已注册空宿主组件 `DeepEquipEffects : ItemComponent`，生成物品时不会报组件缺失。
- 解析失败（未知 `deep_stattype` / `DeepFlag` 名、非法/非有限数值、未知子元素、不支持的 `deep_condition` / `<DeepConditional>` 属性或运算符、非法 `deep_stacks` / `deep_maxstacks` 或组合）→ `DebugConsole.ThrowError`，该条效果不生效，绝不静默改数值；错误按签名去重，跨包 `<DeepAffliction>` 缺失延迟到 `RoundStarted`（`contentFinal: true`）再报错。
- 生命周期钩子：`Item.Equip` / `Item.Unequip` + `CharacterInventory.PutItem`（非 `Any` 槽）/ `CharacterInventory.RemoveItem` + `ItemContainer.OnItemContained` / `OnItemRemoved` + `Character.set_TeamID` + `CharacterHealth.AddLimbAffliction`，完整覆盖穿戴、丢弃、拖拽移出、阵营切换、旧伤病触发与联机同步；按 `Item` 实例去重，双手武器不会被重复计算；遍历 `CharacterInventory.SlotTypes` 自动覆盖 `DeepSlotExpanded` 的 `chestrig`/`goggles`/`mask` 自定义槽。
- 重算模型为「门控与动态条件筛选 → 仅对生效项收集 `deep_blockstatgroups` → 汇总目标值并按真 Diff 增量更新」，动态检查结果未变时零写入、无浮点漂移；死亡自动撤销，复活自动恢复；`ChangeStat` 等均为角色本地状态，双端各自计算，与原 Lua 一致。
- **`TeamID == None` 门控与原生属性抵消**：当角色（含 `Character.Info?.TeamID`）为 `CharacterTeamType.None` 时，跳过所有 `<DeepEquipEffects>` 与旧伤病效果，调用 `Character.OnWearablesChanged()` 并对已穿戴/手持 DDA 物品的原生 `Wearable.WearableStatValues`、`Wearable.SkillModifiers`（映射至 `Electrical/Helm/Mechanical/Medical/WeaponsSkillBonus`）与 `Holdable.HoldableStatValues` 施加等量取反 `ChangeStat`；阵营恢复后自动撤回抵消并恢复自定义效果。
- **旧存档 Affliction 兼容（当前 109 条）与联机同步**：`AdjustEquipmentStatLegacy.Build()` 从已解析的 XML 规则自动派生旧伤病映射（当前工作树实测 109 条；115 条是 12-14 历史基线）（单一数据源，XML 改数值旧伤病同步生效）；权威端（服务端/单机）拦截 `CharacterHealth.AddLimbAffliction`，命中后激活 1.25 s 超时窗口并在服务端通过 `NetworkHeader.LegacyEquipEffect` 广播给客户端（中途加入玩家由 `PluginClientJoinedRoundDelegate` 补发全量快照）。
- **客户端缺失前置检测（`#if CLIENT`）**：本地控制角色装备/手持 DDA 物品时，若带 `gun` 标签却缺失 `RangedWeapon` 与 `SwitchableRangedWeapon`，或带 `deep_gunsmith` 标签却缺失 `GunsmithData`，弹出非堆叠的 `GUIMessageBox` 提示安装 VCE / GunsmithFramework。
- **可选外部 DLC 兜底**：若外部加载了 `deep_ten_star_general_assist_upgrading` 且其 XML 未声明 `<DeepEquipEffects>`（例如未更新的旧版/第三方扩展包副本），自动为其注册 `deep_source="wearable"` 的 `SkillGainSpeed +10` 与 8 项经济/任务/商店/船坞临时属性（与扩展包芯片 XML 数值一致）；不再写已退役的 `DeepTalentMarker`。
- **出伤修正（`<DeepAfflictionModifier>`）**：`Recompute` 只登记已装备来源中声明该节点的规则到 `CharacterState.ModifierCandidates`（不按周期缓存结果）；实际命中时 `Limb.AddDamage(Vector2, IEnumerable<Affliction>, bool, float, float, Character)` 前缀对攻击者实时重新评估 `deep_condition`（含 `crouched`、`haspermanentstat=...`）、`deep_blockedbydeepenemy` 与 `deep_statskey`，并按命中肢体过滤 `deep_targetlimbs`（乘法项用 `AppliesToLimb(__instance.type)`）。匹配的传入 affliction 换成按 `(1f + Σadded) × Πdirect` 缩放的新 `Affliction`（无任何适用修正时原样透传、零分配；`CopyProperties` 保留概率/倍率标志）。`direct == 1f` 的旧配置只乘 `(1f + Σadded)`，行为不变。此路径不调用 `ApplyAffliction`、不向受击者附加临时抗性 affliction，也不直接改写最终生命值或绕过原版抗性、护甲减伤与 `MaxStrength` 上限。仅影响传入 `Limb.AddDamage` 且带非空 `attacker` 的伤害，不改变 prefab 全局数值。
- **紧急除颤（`deep_emergencydefibrillation="true"`）**：`Recompute` 把启用该属性的已装备规则按引用去重后登记到 `CharacterState.DefibrillatorCandidates`（卸下、阵营变为 `None` 或死亡时清空）。`Character.Update` 的后缀 `OnCharacterUpdate(Character, float deltaTime)` 在权威端（单机/专服）驱动状态机：仅在候选非空且本轮未触发时累计检查计时，每 `0.5 s` 检查一次；候选被 `deep_blockedbydeepenemy` 屏蔽、`deep_condition` 不成立、或穿戴者存活时 `Vitality / MaxVitality > 0` 都会清零延迟；持续满足 `1 s` 后调用 `CharacterHealth.ApplyAffliction(null, new Affliction(chip_emergency_defibrillation, MaxVitality / 100))`，传入强度 `MaxVitality / 100` 抵消原生 `AddLimbAffliction` 的 `100/MaxVitality` 缩放后落在完整强度 `1.0`，随后由原生 affliction 定义接管（持续 1 秒的 `ReduceAffliction`）。施加前后按 `GetAfflictionStrengthByIdentifier` 比较，只有强度实际增加（或施加前已是满强度 `1.0`）才递增 `DefibrillationTriggersUsed`；`GodMode`、免疫或抗性令施加无效时不会消耗次数。每角色每轮上限 1 次（多枚同类芯片共享）；`ClearRound` 清理状态以重置下一轮。已死亡角色走死亡分支直接返回，不触发也不消耗次数；复活后从零计时。客户端不自行执行，由权威端施加后经原版 health 同步。
- **命中施加（`<DeepOnHitAffliction>`）**：`Recompute` 把声明该节点的已装备规则登记到 `CharacterState.OnHitCandidates`（卸下/死亡时清空）；`Limb.AddDamage` 的 `ApplyOnHitAfflictions` 前缀在本次伤害入账前对受击者（`__instance.character`）实时评估攻击者的候选规则并调用 `CharacterHealth.ApplyAffliction(null, new Affliction(prefab, strength), allowStacking: false)`，因此同一发命中的后续抗性计算已包含新 affliction。仅权威端执行。
- 日志：安装 `[AdjustEquipmentStat] item <DeepEquipEffects> elements, none-team compensation, and legacy afflictions are active.`；有规则 `[AdjustEquipmentStat] N item prefab(s) declare M equip effect(s) (K legacy affliction(s)).`；无规则 `[AdjustEquipmentStat] no item declares DeepEquipEffects; equipment keeps vanilla stats.`

### 19.3 已迁移物品（2026-12-14）

- **全量迁移（276 件物品 / 419 条 `<DeepEffect>`，覆盖 DDA 主包 + Supporter-Pack 共 137 个 XML 文件）**：
  - 武器芯片（7）、握把（7）、瞄具与激光（13）、枪口件（5）、下挂件（4）、扩容弹匣/弹鼓（37）
  - 护甲升级（4）、神经调整与友军指示器（10）、辅助升级（15；可选外部 DLC `deep_ten_star_general_assist_upgrading` 由 C# 兜底自动注册）
  - 全部钢/陶瓷/复合插板（54，`deep_statgroup="deep_plate_debuff"`，受 `chip_heavy_defender` 的 `deep_blockstatgroups` 屏蔽）
  - 背负重武器（4，`deep_source="worn"`）与全部手持武器本体/连发模式/下挂霰弹/钛钢升级效果（115，`deep_source="held"`）
- Lua 侧 `AdjustEquipmentStatvalue.lua` 已完全停用（`init.lua` 注释 + 顶部 `do return end`），旧配置目录保留作历史参考。

验收（2026-12-14，无头专服，seed `fsAznqol`/`qEhe8YdD`）：
- 启动日志 `[AdjustEquipmentStat] 7 item prefab(s) declare 7 equip effect(s).`（当前代码在末尾附带 `(K legacy affliction(s))` 后缀，7 条规则时为 `... (0 legacy affliction(s)).`）；无 invalid 行；`legacy=115`、芯片在 Lua 配置中计数 0。
- assistant（ID 2662）+ `deep_FN57`（ID 2795）装右手，基线 `RangedSpreadReduction=0`；`spawn_item{chip_rapid_receiver, containerEntityId:2795}` 后 1 s 读到 `-0.3000…` 与 `RangedAttackSpeed +0.1500…`；移除芯片后下一帧回到 0。
- 作用域反证：把枪放进背包槽后再插芯片，两项属性均保持 0（背包内武器不是 weapon host）。
- 已知细节：撤销在下一个 `Character.Update` 帧生效（不是同帧同步），对玩家无感。
- 全量迁移与 Lua 退役验收（2026-12-14，无头专服 Dugong，seed `wmIpp6vm`）：
  - 启动日志：`OnContentLoaded` 输出 `257 item prefab(s) declare 382 equip effect(s) (114 legacy affliction(s))`，`RoundStarted` 补齐 Supporter-Pack 后输出 `276 item prefab(s) declare 419 equip effect(s) (115 legacy affliction(s))`；`AdjustEquipmentStatvalue` Lua 零输出、全流程零插件报错。
  - `TeamID == None` 原生抵消与门控：角色（ID 3125）穿戴 `deep_Obsidian`（原生 `MovementSpeed -0.2`、`SkillModifiers.weapons -20`）并装入 `deep_plate_metal_6`（`<DeepEquipEffects>` `MovementSpeed -0.3`、`WeaponsSkillBonus -30`）；`Team1` 下 `MovementSpeed = -0.5 / WeaponsSkillBonus = -30 / weapons = 0`；切换为 `CharacterTeamType.None` 后变为 `MovementSpeed = 0 / WeaponsSkillBonus = +20 / weapons = 21.57`（插板屏蔽且原生双项抵消）；切回 `Team1` 后完整恢复 `-0.5 / -30 / 0`。
  - 旧存档伤病兼容：纯净角色（ID 3141）施加 `deep_plate_metal_6_debuff` 后 2 帧激活 `MovementSpeed = -0.3 / WeaponsSkillBonus = -30`，超过 1.25 s 无刷新后自动归零 `0 / 0`。


### 19.4 神经调整芯片直算（2026-12-17/18）

需求：神经调整芯片的功能直接写在芯片 XML 的 `<DeepEquipEffects>` 里，不再依赖 `talents_all.xml` 的天赋块。原天赋块已从 `Talents/talents_all.xml` 移除（只留下注释说明），芯片上的 `DeepTalentMarker`（`deep_chip_marksman_1`、`chip_frogman_1`、`deep_commando_1`、`deep_chip_heavy_defender`、`deep_chip_striker`）与天赋条件一并去除。`deep_chip_blaster`、`deep_machinegunner_detect` 两个 affliction 仅作直接效果标记保留，不再有天赋消费它们。

- `chip_marksman`（本次明确指定数值）：`noenemywithin=600` → `RangedAttackMultiplier +0.5`、`RangedSpreadReduction +1.0`、`RangedAttackSpeed -0.2`；`enemywithin=600` → `RangedAttackMultiplier -0.2`、`RangedAttackSpeed -0.3`。
- `chip_cqb`：补上 `deep_condition="inside"`（室内才生效，与说明一致）；`MovementSpeed +0.2`、`RangedAttackMultiplier +0.1`、`DeepResistance stun 0.75`。
- `chip_frogman`：`deep_condition="inwater"`；`SwimmingSpeed +0.3`、`FlowResistance +0.5`、`HoldBreathMultiplier +0.5`、`RangedAttackMultiplier +0.1`、`DeepResistance stun 0.75`（离开水/卸下即撤回）。
- `chip_commando`：常驻 `MovementSpeed +0.2`、`DeepResistance stun 0.75`、`DeepResistance damage 0.75`；`noenemywithin=700` → `RangedSpreadReduction -0.333333`（散布 ×1.5，即 +50%）；`enemywithin=700` → `RangedAttackMultiplier +0.2`、`RangedAttackSpeed +0.1`。
- `chip_heavy_defender`：自身 `deep_blockstatgroups="deep_plate_debuff"` 继续免疫插板减益，`RangedAttackMultiplier -0.3`、`RangedAttackSpeed -0.3`（-30% 伤害与射速）；新增友方光环 `<DeepEffect deep_source="wearable" deep_target="allies" deep_range="500">` 携带 `<DeepAffliction deep_id="chip_heavy_defender_talent" deep_strength="100" />`——每 0.5 s 对自身及 500 内友方刷新该 affliction（20% 眩晕/物理/破片残留抗性），离开范围、死亡或卸下后约 2 s 自然衰减消失。
- `chip_blaster`：`ExplosionDamageMultiplier +0.5`、`ExplosionRadiusMultiplier +0.2`、`DeepAffliction deep_chip_blaster`（投掷距离条件仍在 `explosive.xml`）；新增 `deep_fabricaterefund="0.4" deep_fabricaterefundtags="explosive,grenade"`，由 `AdjustEquipmentStatPatch` 挂在 `Character.CheckTalents` 的 postfix 上、权威端制作结算材料时按 40% 概率移除一个带 `explosive`/`grenade` tag 的材料（对应原 `OnItemFabricatedIngredients` 天赋）。
- `chip_machinegunner`：保留 `DeepAffliction deep_machinegunner_detect`（头部 -20% 爆头抗性基线）；新增 `deep_condition="crouched"` 的 `DeepResistance deep_headshot_deadly multiplier="0.5"`（与基线合成 40% 抗性）。手持轻机（`haspermanentstat=deep_machinegunner_light_detect`）且 1000 内活敌数 ≥1..5 各给一层 `RangedAttackMultiplier +0.08`（最高 +40% 伤害）；手持重机（`haspermanentstat=deep_machinegunner_heavy_detect`）同样 5 层各 `RangedAttackSpeed +0.08`（最高 +40% 射速）。轻/重机标记仍由各机枪 XML 的 `DeepTalentMarker` 提供（属于 `DeepEquipEffects` 装备系统，不是 talent）。
- `chip_striker`：常驻 `WalkingSpeed +0.2`、`DeepResistance damage 0.75`、`DeepResistance stun 0.75`；`noenemywithin=500` → `RangedSpreadReduction -0.230769`（散布 ×1.3，即 +30%）、`RangedAttackSpeed -0.2`；`enemywithin=500` → `RangedSpreadReduction +0.428571`（散布 ×0.7，即 -30%）、`RangedAttackMultiplier +0.1`；`enemywithin=500, haspermanentstat=deep_shotgun_damgage_balance` → 额外 `RangedAttackMultiplier +0.4`（需手持霰弹枪且近敌，与原天赋条件一致）。
- `chip_doc` 原本就是纯 XML（`MedicalSkillOverride`/`WeaponsSkillOverride` 60、`MovementSpeed +0.2`、`DebuffDurationMultiplier 0.5`、`MoveNormallyWhileDragging`），未改。

**数值口径说明**：原芯片 XML 中的 `AttackMultiplier` 对原版枪械直伤不生效（原版 `RangedWeapon` 读 `RangedAttackMultiplier`），统一改为 `RangedAttackMultiplier`；散布按原版 `GetSpread = base / (1 + RangedSpreadReduction)` 反推使实际倍率符合说明（+50% → stat `-1/3`；+30% → `-0.230769`；-30% → `+0.428571`）；射速按 `reloadTime = base / (1 + RangedAttackSpeed)` 取 `+0.1` = +10%、`-0.2` = -20%、`-0.3` = -30%、`+0.08`×5 = +40%。这些是行为口径换算，和旧配置里的原始 stat 数值不完全相同。

验收（2026-12-17/18）：六端 Release 构建 0 error；6 个 DLL 含新增字面量 `inwater`、`haspermanentstat=`、`enemycount>=`、`deep_fabricaterefund`、`deep_target`；`weapon/sight/accessory.xml` 与 `Talents/talents_all.xml` 均通过 XmlDocument 解析并保留 UTF-8 BOM。**游戏内数值与制作返还/友方光环尚未实机验证**；无头专服启动与 `deepmods` 解析日志在交付时报告。

### 19.5 消音器蹲下增伤（原 talent「消音器蹲下射击」→ `DeepAfflictionModifier`，2026-12-18）

- 原 `Talents/talents_all.xml` 的 `OnAddDamageAffliction` 块（`AbilityConditionHasPermanentStat deep_muffler min=1` + `AbilityConditionCrouched`，`CharacterAbilityModifyAffliction`：`deep_headshot_deadly addedmultiplier=0.2`、`gunshotwound addedmultiplier=0.1`）已整块注释停用；不再依赖天赋（`deep_talent_all` / 天赋标记）或 `Character.CheckTalents` 路径。
- 四个提供 `deep_muffler` 永久标记的物品各自在 `<DeepEquipEffects>` 的 deep_muffler 效果之后新增同源动态效果：`weapon/sight/accessory.xml` 的 `deep_muffler` 用 `deep_source="weapon"`；`weapon/smg/smg_tit/mp5sd.xml`、`weapon/rifle/rifle_tun/asvalmod4.xml`、`weapon/rifle/rifle_phy/asval.xml` 用 `deep_source="held"`。均为 `deep_condition="crouched" deep_blockedbydeepenemy="true"`，声明两条 `<DeepAfflictionModifier>`：
  - `deep_headshot_deadly` ×(1+0.2)=×1.2（命中头部时强度 +20%）
  - `gunshotwound` ×(1+0.1)=×1.1（强度 +10%）
- 语义：仅在持有对应消音器/一体消音武器且蹲伏时，攻击者经 `Limb.AddDamage` 结算的这些 affliction 强度按上面倍率缩放；站立、未持有、卸下、`deep_blockedbydeepenemy` 职业均不生效。条件在命中瞬间实时评估。`deep_statskey="deep_muffler"` 在出伤修正中单独去重，双持同键来源只计一次。
- 验收：六端 Release 构建 0 error；DLL 含 `deep_id` / `deep_addedmultiplier` / `DeepAfflictionModifier` 字面量；专服启动无 `AdjustEquipmentStat` 解析报错。游戏内数值（蹲下爆头 ×1.2 / 枪伤 ×1.1）尚未做实机探针。

### 19.6 被帽弹头 / 碎甲弹头直算（原 talent「OnAttack」→ 芯片 XML 直算，2026-12-18）

- 原 `Talents/talents_all.xml`、`talent_common_enemy.xml`、`talent_elite_enemy.xml` 中各自的两段 `<!--被帽弹头-->` / `<!--碎甲弹头-->` `AbilityGroupEffect abilityeffecttype="OnAttack"` 块已全部注释停用；不再依赖 `chip_headshot_detect` 永久标记或 `chip_bodyshot_detect` 检测 affliction，也不走 `Character.CheckTalents`。
- `weapon/sight/accessory.xml` 的 `chip_headshot`（被帽弹头）`<DeepEffect deep_source="weapon">` 已**取消两条 `<DeepOnHitAffliction>`**，改为两条按命中肢体过滤的出伤倍率 `<DeepAfflictionModifier>`：`gunshotwound` + `deep_targetlimbs="Head"` + `deep_multiplier="2"`（爆头枪伤 ×2，即 +100%）；`gunshotwound` + `deep_targetlimbs="Torso,LeftArm,RightArm,LeftLeg,RightLeg"` + `deep_multiplier="0.5"`（原天赋所列躯干与四肢枪伤 ×0.5，即 −50%）。其余肢体不命中这两条规则。由 `AdjustEquipmentStatPatch.ApplyOutgoingAfflictionModifiers` 在 `Limb.AddDamage` 前缀直接乘算传入的 `gunshotwound` 强度（不再向受击者施加任何临时 `chip_headshot_effect*` affliction，也没有 0.5 秒残留或状态刷新）；仅当芯片装在**手持武器自身物品栏**（`deep_source="weapon"`）且持有者有效时生效。该倍率仍在原版抗性/护甲减伤/`MaxStrength` 钳制之前结算，不等同于绕过抗性或直接扣减最终生命值。`chip_headshot_effect`、`chip_headshot_effect_weak` 两个 prefab 定义保留但已无引用。
- 同文件 `chip_bodyshot`（碎甲弹头）`<DeepEffect deep_source="weapon">` 已取消 `<DeepOnHitAffliction deep_id="chip_bodyshot_effect_weak" deep_strength="100" />`，改为单条 `<DeepAfflictionModifier deep_id="gunshotwound" deep_targetlimbs="Head" deep_multiplier="0.2" />`（仅命中头部时把传入的 `gunshotwound` 强度乘以 `0.2`，即只造成 20% 爆头枪伤，其余肢体不缩放）。与 `chip_headshot` 共用 `ApplyOutgoingAfflictionModifiers` 直接出伤修正，只对 **Head** 生效，不再向受击者施加 `chip_bodyshot_effect_weak`（原头部抗性 0.8 的临时 affliction，`maxstrength="1"`、`strengthchange="-2"`），因此没有约 0.5 秒的残留或状态刷新；同样在护甲/抗性/`MaxStrength` 上限之前乘算。物品本身的 `deep_adjustpenetration="0.1"` 保留（仍由 `ChipBodyshotPenetration` 处理 +1 级穿甲）。`chip_bodyshot_effect_weak` prefab 定义保留但已无引用；通用 `<DeepOnHitAffliction>` 解析与执行支持保留，当前两枚芯片的 XML 均不再使用它。
- 验收：六端 Release 构建 0 error；DLL 含 `deep_multiplier` / `deep_targetlimbs` / `contains unknown limb` 字面量；`weapon/sight/accessory.xml` 与三份 talents XML 均通过 `XmlDocument` 解析并保留 UTF-8 BOM；专服启动无 `AdjustEquipmentStat` 解析报错。**实际游戏内数值（被帽爆头 ×2 / 躯干四肢 ×0.5；碎甲爆头 ×0.2，均受抗性与护甲缩放）尚未实机验证**，需重启客户端后测试。

### 19.7 紧急除颤直算（2026-12-18）

- **XML 写法**（`weapon/sight/accessory.xml` 的 `chip_emergency_defibrillation`，原 `DeepTalentMarker chip_emergency_defibrillation_detect` 已移除）：

  ```xml
  <DeepEquipEffects>
    <DeepEffect deep_source="wearable" deep_emergencydefibrillation="true" />
  </DeepEquipEffects>
  ```

- **不再走 talents**：`Talents/talents_all.xml`、`Talents/talent_common_enemy.xml`、`Talents/talent_elite_enemy.xml` 三处 `<!--紧急除颤-->` 的 `AbilityGroupInterval` 块均已注释停用；芯片不再发放 `chip_emergency_defibrillation_detect` 永久标记。`chip_emergency_defibrillation_detect` 的 affliction 定义与 `chip_emergency_defibrillation` 原生效用（`Afflictions/afflictions.xml`，含 `ReduceAffliction` 列表与 `fractures` 抗性）保留，后者现在由新属性直接施加。`AdjustEquipmentStatLegacy.TalentMarkerProfiles` 同步移除该退役标记，旧伤病兼容映射少 1 条；当前工作树连同此前未提交迁移的 `RoundStarted` 实测为 109 条（§19.3 的 115 条与旧版计数是历史记录，不是本次工作树基线）。
- **触发语义**：与原天赋参数对齐——`interval=0.5 s`、`effectdelay=1 s`、`maxtriggercount=1/轮`、`AbilityConditionAboveVitality vitalitypercentage=0 invert=true`（即 `Vitality / MaxVitality <= 0`），施加 `chip_emergency_defibrillation` 的原 `amount=1.0` 与 `multiplyafflictionsbymaxvitality=true`。效果生效仅要求芯片装在穿戴物自带容器里（`deep_source="wearable"`），不要求角色拥有 `deep_talent_all` 或任何天赋，玩家与 NPC 通用。
- **安全边界与有意差异**：原天赋的 `CharacterAbility` 默认 `requiresalive=true`，但触发组仍会递增 `timesTriggered`，死亡时可能未施加就耗掉本轮次数。新实现把“已死亡”排除在计数之外，仅在存活且生命比例 `<= 0` 时累计延迟并在成功后计数；玩家主动复活或卸下/丢失芯片会清零延迟，已用次数在本轮内不因重新穿戴而恢复。`deep_emergencydefibrillation` 仅接受布尔值；非法值、缺少 `chip_emergency_defibrillation`、或与 `deep_target="allies"` 搭配都会按 §19.2 的失败策略报错并忽略该效果。
- **验收（2026-12-18）**：六个 Release 产物全量重建后 0 编译错误（构建报告 235 条警告）；因并发运行的 `DedicatedServer` PID `30652` 锁住 `bin/Windows/Server` 的 DLL，全量构建的复制步骤报 MSB3021/MSB3027，但重建出的 `obj/bin/WindowsServer/release` 与已部署的 `bin/Windows/Server` MD5 同为 `23B6B587E048889418F7FBA80A427B85`，Windows Client 为 `C6140487DDCBABA6C19E9EFA812D49BD`，`approve-mods.ps1 -Verify` 退出码 0。无头专服（本机 MCP `target:"server"`）实测：大厅与回合 `deepmods` 均显示 `AdjustEquipmentStat [OK]`，无警告报错（最终二进制 PID `31672` 回合内再次确认 `[OK] AdjustEquipmentStat`）；`RoundStarted` 摘要为 `276 item prefab(s) declare 441 equip effect(s) (109 legacy affliction(s)).`（本次改动的 legacy profile 少 1 条；其余差异来自工作树中此前未提交的迁移）。
  确定性停时探针（专服 PID `10152`，沙盒 Dugong，`pause_game` + `step_frames`，船员 Emerald Marquez ID `2611`，`deep_tactec` 穿在槽 4、`chip_emergency_defibrillation` 位于其 `OwnInventory` 槽 `1`；探针进程加载的是本次最终编译之前的中间构建，尚未含“施加无效不计数”的收尾加固）：健康基线 `vit=100 buff=0`；施加 `internaldamage` 22/肢体后 `vit=-10`，`+0.5 s` 时 `vit=-6.5 / buff=0 / dmg=127.8`（持续未满 1 s，未触发）；重置后施加 24/肢体 `vit=-20`，`+0.5 s` 为 `vit=-16 / buff=0 / dmg=139.2`，`+1.0 s` 为 `vit=100 / buff=1 / dmg=0`（触发并清除全部内伤）；`+2.0 s` 为 `buff=0 / vit=100`。同回合内第二次施加 24/肢体得到 `vit=-20 / buff=0`，`+1.0 s` 为 `vit=-16.5 / buff=0 / dmg=139.8`、`+1.5 s` 为 `vit=-12 / buff=0 / dmg=134.4`，未二次触发。另一次过量内伤直接致死（`vit=-100`）后 `buff=0`，因沙盒自动重生该角色，死亡分支“不消耗次数”未做隔离断言。并发占用的 PID `30652` 未由本次验证操作或终止；其退出后，最终构建另启专服 PID `31672`（沙盒 Dugong，seed `8MgKEGCu`，船员 Lenny Banks ID `3093`，`deep_tactec` ID `3227` 槽 4 + 芯片 ID `3228` 位于 `OwnInventory`）补测：`CharacterHealth.SetVitality(160)` 后 `MaxVitality=160`，施加 `internaldamage` 到 `vit=-20 / buff=0 / dmg=135`；`+0.5 s` 为 `vit=-14.400 / buff=0 / dmg=130.8`，`+1.0 s` 为 `vit=160 / buff=1 / dmg=0`，`+2.0 s` 为 `vit=160 / buff=0 / dmg=0`（预缩放路径与最终二进制的正常施加/计数路径实测通过）。随后同回合再次施加到 `vit=-20`：`+0.5 s` 为 `vit=-14.4 / buff=0`，`+1.0 s` 为 `vit=-8.8 / buff=0`，再 1 帧 `vit=3.2 / buff=0`，未二次触发。尝试用 `GodMode` 诱发“施加被拒绝”时发现原版 `CharacterHealth.CalculateVitality` 在无敌模式下直接把生命回满，触发条件根本不会进入施加调用；因此“施加被拒绝时不消耗次数”的收尾判断仍只有静态审查，未做运行时隔离断言。

### 19.8 航船与经济管理学 / 进赴故土芯片直算与 Team1 唯一生效组（2026-12-18）

- **物品 XML**（`weapon/sight/AssistUpgrading.xml`）：两枚旧 `DeepTalentMarker chip_captain` / `chip_captain_2` 已移除，改为在各自 `<DeepEquipEffects>` 中声明 `deep_source="wearable" deep_uniquegroup="captain"`。两枚共享同一组 `captain`，`chip_captain` 的 `deep_uniquepriority="1"`，`chip_captain_2` 的 `deep_uniquepriority="2"`，因此**同一时刻整个 Team1 只有一位佩戴者的芯片效果生效，进赴故土优先于航船与经济管理学**；同优先级（同款）则 `Character.ID` 较小者生效。落败者不获得舵轮技能增益、经济/经验/任务/商店临时属性，也不施加光环；不再写入 `CharacterInfo.SavedStatValues` 的永久 `"all"` 统计，卸下、死亡、移除或失去赢家身份后由临时属性 Diff/Revert 撤销，防止多名船员各挂一份导致任务金钱等被重复累计。
- **航船与经济管理学（`chip_captain`）**：获胜佩戴者获得 `HelmSkillGainSpeed +1`、`ReputationGainMultiplier +0.1`、`MissionMoneyGainMultiplier +0.1`、`ExperienceGainMultiplier +0.1`、`ExtraMissionCount +1`、`ExtraSpecialSalesCount +3`、`StoreSellMultiplier +0.1`、`StoreBuyMultiplier +0.1`。这些值来自旧天赋 `<CharacterAbilityGivePermanentStat … setvalue="true">`，现改为受唯一组约束的临时 `DeepStat`；它们通过 `Character.ChangeStat` 进入原版 `GetStatValue` 消费者（商店/声望读队伍 `Max` 的未保存临时值；任务金钱按队伍求和，因此只允许唯一的获胜者贡献一份；经验为获胜者个人）。
- **进赴故土（`chip_captain_2`）**：同组 `deep_uniquepriority="2"` 的自身规则提供 `HelmSkillGainSpeed +2`、`ReputationGainMultiplier +0.15`、`MissionMoneyGainMultiplier +0.15`、`ExperienceGainMultiplier +0.15`、`ExtraMissionCount +2`、`ExtraSpecialSalesCount +6`、`StoreSellMultiplier +0.15`、`StoreBuyMultiplier +0.15`。另有一条独立的 `<DeepEffect deep_source="wearable" deep_target="allies" deep_range="600" deep_uniquegroup="captain" deep_uniquepriority="2">`，以 `<DeepAffliction deep_id="chip_captain_2_talent" deep_strength="100" />` 每 `0.5 s` 对 600 世界单位内自身及存活友方刷新既有 buff（`Afflictions/afflictions.xml` 的 `chip_captain_2_talent`：`maxstrength="1"`、`strengthchange="-1"`，提供眩晕/物理伤害抗性各 10%、`MovementSpeed +0.1`、`ExperienceGainMultiplier +0.2`，离队或停刷后约 1 秒自然消退）。只有获胜的佩戴者才执行光环刷新。
- **仲裁实现**：`EffectRule` 解析并保存 `UniqueGroup` / `UniquePriority`，带组规则纳入周期重算；`Recompute` 在 `AdjustEquipmentStatRules.HasUniqueGroupRules` 时先由 `ReconcileUniqueGroups` 扫描存活的 Team1 成员当前装备来源（`CollectSources`），对满足职业门控与 `deep_condition` 的组按优先级、最低 `Character.ID` 选出 `UniqueWinner`，随后同步重算所有参与者与先前拥有唯一候选的状态，使被取代者临时属性立即回退。`RecomputeCore` 仅让赢家且优先级等于胜出值的规则进入 `QualifiedEffects`；`AppliedUniqueRules` 按规则引用去重，保证同款多枚只应用一次。`ClearRound`/`Clear` 清空赢家表、参与者与候选标记。
- **失败策略与边界**：`deep_uniquegroup` 显式空值、`deep_uniquepriority` 单独出现或非有限数值时整条效果加载期报错并忽略。未写 `deep_uniquegroup` 的旧规则完全按原逻辑；仅 Team1 受唯一组约束。临时属性只作用于本次装备期间的运行时状态，不持久化到角色存档；旧版本天赋已经写入存档的永久 `"all"` 数值不会被本功能主动删除（若从旧存档继续测试，建议先卸下或换新角色，避免把历史永久加成误判为叠加）。`chip_captain_only_one` 等旧标记 affliction 定义/兼容映射仍保留但旧天赋块已停用。
- **停用旧 talents**：`Talents/talents_all.xml` 中「进赴故土抗性」「航船与经济管理学效果」「进赴故土效果」三段 `AbilityGroupInterval` 已整体注释，不再由 `Character.CheckTalents` 周期执行；`chip_captain_2_talent` affliction 定义保留供光环施加。
- **验收**：六端 Release 构建通过（Linux/OSX 0 error，Windows 产物因被运行中的客户端和专服锁定而改名后重建部署）；`weapon/sight/AssistUpgrading.xml` 与 `Talents/talents_all.xml` 经 `XmlDocument` 解析并保留 UTF-8 BOM，旧天赋块无活动残留。无头专服（`target:"server"`，PID `10400`，`deepmods` 显示 `AdjustEquipmentStat [OK]`、无解析警告）实测：Eliza Parks（ID `2877`，`6b47_npc` 内装 `chip_captain_2`）与 Fiona Quinn（ID `2860`，`deep_helmet_ranger` 内装 `chip_captain`）同时佩戴时，仅 Eliza 获得 `HelmSkillGainSpeed=2`、`ReputationGainMultiplier/MissionMoneyGainMultiplier/ExperienceGainMultiplier=0.15`、`ExtraMissionCount=2`、`ExtraSpecialSalesCount=6`、`StoreSellMultiplier/StoreBuyMultiplier=0.15`，Fiona 全为 `0`；把 Eliza 的芯片移除后 Fiona 接管为 `1/0.1/0.1/0.1/1/3/0.1/0.1`，Eliza 归零；移除 Fiona 芯片后两者所有临时属性归零且 `Info.GetSavedStatValue(MissionMoneyGainMultiplier)=0`。两位同装 `chip_captain_2`（优先级 2）时 ID 较小的 Fiona 获得一份 `2/0.15/…/6/0.15`，Eliza 归零，未翻倍。距离在 600 内时无芯片的 Fiona 与获胜者 Eliza 的 `GetAfflictionStrengthByIdentifier("chip_captain_2_talent")` 同时读到约 `0.50` 的衰减中光环强度，Fiona 的 `ExperienceGainMultiplier` 约为 `0.20`，其经济/任务属性仍为 `0`。**客户端联机同步、真实商店交易/任务结算端到端尚未实测**。

### 19.9 十星将军芯片直算（2026-12-18）

- **物品 XML**（`Deep Diving Armory Expansion Pack/Jobgear/AssistUpgrading/AssistUpgrading.xml` 的 `deep_ten_star_general_assist_upgrading`）：新增 `<DeepEquipEffects>`，单个 `<DeepEffect deep_source="wearable">`（芯片装在已穿戴头盔/头套等穿戴物的容器内时生效）同时提供原芯片自有的 `SkillGainSpeed +10`（原 C# 兜底/旧 Lua 配置）与旧天赋「十星将军效果」的全部 8 项临时属性：`ReputationGainMultiplier +1`、`MissionMoneyGainMultiplier +1`、`ExperienceGainMultiplier +1`、`ExtraMissionCount +10`、`ExtraSpecialSalesCount +10`、`StoreSellMultiplier +1`、`StoreBuyMultiplier +1`、`ShipyardBuyMultiplier +1`。这些值原由 `CharacterAbilityGivePermanentStat statidentifier="all" … setvalue="true"` 写入 `CharacterInfo.SavedStatValues` 的永久 `"all"` 统计，现改为受装备状态约束的临时 `DeepStat`，通过 `Character.ChangeStat` 进入原版 `GetStatValue` 消费者（声望/商店/任务数量读队伍 `Max`，经验为个人，任务金钱按队伍求和），卸下、丢失或死亡后由临时属性 Diff/Revert 撤销。
- **未加唯一组**：旧天赋对十星将军没有「只能 1 人生效」约束，因此不写 `deep_uniquegroup`；多人同时佩戴时按原版多来源临时属性累加。
- **停用旧 talents**：`Talents/talents_all.xml` 的「十星将军效果」`AbilityGroupInterval` 已整块注释，不再由 `Character.CheckTalents` 周期执行；芯片不再写入 `deep_ten_star_general_assist_upgrading` 永久标记（已无消费者），也不再写入永久 `"all"` 数值。
- **兜底更新**：`AdjustEquipmentStatLegacy.TenStarGeneralRule` 同步补齐上述 9 项 `DeepStat` 并移除已退役的 `DeepTalentMarker`，仅在外部加载了未声明 `<DeepEquipEffects>` 的旧版/第三方 `deep_ten_star_general_assist_upgrading` 时注册；旧存档兼容别名 `deep_chip_ten_star_general_assist_upgrading_effect` 仍映射到该物品解析出的规则。
- **旧存档注意**：旧天赋已写入存档的永久 `"all"` 数值不会被本功能主动删除，旧存档中可能同时存在历史永久加成与新的临时属性。
- **验收**：扩展包 `AssistUpgrading.xml` 与 `Talents/talents_all.xml` 经 `XmlDocument` 解析通过并保留 UTF-8 BOM；C# 源码已更新但尚未重新构建部署（客户端运行中），游戏内数值与卸下回退待实机验证。

### 19.10 停用 GiveTalents 与 `deep_condition` 的 `team1`（2026-12-18）

- **背景**：`Talents/talents_all.xml` 的 `deep_talent_all` 已无任何活动能力块（`AbilityGroupInterval` / `AbilityGroupEffect` 全部注释），但仍作为 19 个武器 XML 中共 25 条 `<DeepEffect>` 的 `deep_condition="hastalent=deep_talent_all, ..."` 门控条件被消费（机枪蹲伏 `deep_machinegun_crouch`、手枪残血 `deep_pistol_mozambique_aff`、重狙残血 `deep_sniper_aim_heavy_damage_reduce_1/2/3`、小刀烟雾 `deep_knife_detect_1`），原用途是只让已解锁该天赋的 Team1 玩家生效、排除敌方 NPC。
- **新条件 `team1`**：`AdjustEquipmentStatRules` 新增 `deep_condition` 词项 `team1`（大小写不敏感），在 `AdjustEquipmentStatPatch.EvaluateTerm` 中判定 `character.TeamID == CharacterTeamType.Team1`；作为动态条件参与周期重算，并受既有 `Character.set_TeamID` 钩子驱动刷新。
- **XML 替换**：主包 19 个武器 XML 中的 25 处 `hastalent=deep_talent_all` 已全部替换为 `team1`，其余条件（`crouched`、`vitalityratio<=...`、`hasaffliction=m18_smoke`、`deep_blockedbydeepenemy="true"` 等）保持不变；`hastalent=` 解析支持保留供其他用途。
- **Supporter-Pack 同步**：`rpd_thesun.xml` / `rm338.xml` / `hs3000.xml` / `6p41_darkdog.xml` 的 `hastalent=deep_talent_all` 替换为 `team1`；`wuchuan.xml` 原 `hastalent=deep_talent_all|deep_talent_elite_enemy` 是「Team1 玩家或精英敌人」的或条件，拆成 `team1` 与 `hastalent=deep_talent_elite_enemy` 两组并列 `<DeepEffect>`（共用 `deep_statskey="deep_wuchuan_crouch"` 去重，精英敌人 NPC 行为不变）。
- **Expansion Pack 同步**：`Jobgear/Suit/suit.xml`、`Weapon/HellDiverWeapon/hell_diver_weapon.xml`、`hell_diver_support_weapon.xml`、`hell_diver_support_weapon_bag.xml` 中 4 处 `<GiveTalentInfo giverandom="false" talentidentifiers="deep_talent_all" />` 所在的空 `StatusEffect` 块已移除，避免 `deep_talent_all` 不再是 TalentPrefab 后 `GiveTalent` 刷警告。
- **停用 GiveTalents**：`Plugin.Init` 不再安装 `GiveTalentsPatch`，`OnContentLoaded` 不再调用 `Warm()`；`filelist.xml` 移除 `Talents/talents_all.xml` 注册（`deep_talent_all` 不再作为 TalentPrefab 加载，文件与文本条目保留作历史参考）；`GiveTalentsPatch.cs` 与 `Lua/Scripts/PeachTechnology/GiveTalents.lua` 保留为历史参考并已注明退役。
- **旧存档注意**：旧存档 `CharacterInfo.UnlockedTalents` 中已存在的 `deep_talent_all` 不再有消费者，也不会再被授予；新角色不再解锁该天赋。
- **验收**：`filelist.xml` 与修改的 19 个武器 XML 经 `XmlDocument` 解析通过并保留 UTF-8 BOM；C# 源码已更新但尚未重新构建部署（客户端运行中）；游戏内 4 类武器效果与敌方 NPC 排除待实机验证。

## 20. 敌我识别地雷近距触发：`deep_autoarmmode` 系列属性

实现模块：`SharedProject/SharedSource/ClaymoreAutoArm/`（`ClaymoreAutoArmRules.cs`、`ClaymoreAutoArmPatch.cs`）。已完全替代并停用 `Lua/Scripts/PeachTechnology/DeepClaymoreAutoArm.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 20.1 属性

| 属性名 | 位置 | 取值 | 缺省 | 语义 |
|---|---|---|---|---|
| `deep_autoarmmode` | `<Item>` | `nonteam1` / `team1` / `any`（大小写不敏感） | 不写 = 不启用 | 触发阵营模式：`nonteam1` 仅非 Team1 生物触发、`team1` 仅 Team1 生物触发、`any` 任意存活未失能生物触发 |
| `deep_autoarmwidth` | `<Item>` | 正有限浮点（世界像素） | `102` | 检测矩形宽度 |
| `deep_autoarmheight` | `<Item>` | 正有限浮点（世界像素） | `37` | 检测矩形高度 |
| `deep_autoarmcondition` | `<Item>` | 有限浮点 | `0` | 命中后写入的耐久值（`0` 触发 `OnBroken` 立即引爆） |
| `deep_autoarminterval` | `<Item>` | 正有限浮点（秒） | `0.25` | 最小扫描周期（下限 `0.05` 秒） |

### 20.2 行为与性能

- 仅权威端（专服 / 单人）运行；仅处理未收纳（`ParentInventory == null`）且耐久尚未等于目标值的已布置物品。
- 增量追踪：`Item` 构造函数与 `Item.Remove` 维护 `TrackedMines`（回合开始全扫一次兜底）。当场上无未收纳地雷时**完全不遍历角色与肢体**；有已布置地雷时先构建全局宽相包围盒与所需阵营掩码，远距离/不匹配阵营角色 O(1) 跳过，全程复用值类型缓冲零堆分配。
- 已配置物品（`weapon/explosive/explosive.xml`，6 枚）：`deep_claymore` / `deep_claymore_left`（`nonteam1`）、`deep_claymore_enemy` / `deep_claymore_left_enemy`（`team1`）、`deep_claymore_dangerous_right` / `deep_claymore_dangerous_left`（`any`）。
- 日志：安装 `[ClaymoreAutoArm] proximity auto-arm is driven by item XML deep_autoarmmode attributes.`；有规则 `[ClaymoreAutoArm] 6 item prefab(s) define deep_autoarmmode (scan interval 0.25s).`；无规则 `[ClaymoreAutoArm] no item defines deep_autoarmmode; auto-arming is idle.`

## 21. 同容器耐久转移：`deep_conditiontransfer` 与 `<DeepConditionTransfer>` / `<DeepTransfer>`

实现模块：`SharedProject/SharedSource/ConditionTransfer/`（`ConditionTransfer.cs` 空宿主组件、`ConditionTransferRules.cs`、`ConditionTransferPatch.cs`）。已完全替代并停用 `Lua/Scripts/PeachTechnology/ContainerConditionTransfer.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 21.1 元素与属性

| 项 | 位置 | 取值 | 缺省 | 语义 |
|---|---|---|---|---|
| `deep_conditiontransfer` | `<Item>` | `true` / `false` | `false` | 标记该物品为允许执行同容器耐久转移的容器（如 `deep_plate_repairtable`） |
| `deep_conditiontransferinterval` | `<Item>` | 正有限浮点（秒） | `0.25` | 可选，调整转移步进周期（下限 `0.05` 秒） |
| `<DeepConditionTransfer>` | `<Item>` 子元素 | 可选 `deep_interval`、`deep_containeronly="true"` | `deep_containeronly="false"` | 配方声明块（已注册空宿主组件）；写在修理包等来源物品上默认对所有启用容器生效，`deep_containeronly="true"` 则仅限当前容器自身生效并自动启用该容器 |
| `<DeepTransfer>` | `<DeepConditionTransfer>` 子元素 | `deep_target`（必填，物品 `identifier` 或 `tag`）、`deep_source`（可选，默认当前声明物品 `identifier`）、`deep_gain`（必填，正数/秒）、`deep_drain`（非负数/秒，默认 `0`）、`deep_full`（正数，默认 `100`） | — | 一条耐久转移配方；增量与减量严格按 `deep_drain / deep_gain` 比例同步钳制 |

### 21.2 行为与性能

- 仅权威端（专服 / 单人）运行；加载期将全部 `deep_target`/`deep_source` 引用预编译为 `ItemPrefab.UintIdentifier` O(1) 整数查表。
- 纯事件驱动唤醒（`ItemContainer.OnItemContained` + 回合开始全扫兜底）+ **自动休眠**：容器内所有未满目标修满或来源耗尽后，下一拍立刻移出活跃集，静置容器 0 CPU 占用；全程复用定长数组缓冲零分配。
- 已配置：`machine/machine.xml`（`deep_plate_repairtable` 加 `deep_conditiontransfer="true"`）与 `jobgear/plate_repair_tool.xml`（`deep_plate_repair_tool_ceramic` 8 条、`deep_plate_repair_tool_composite` 6 条，共 14 条配方）。
- 日志：安装 `[ConditionTransfer] container condition transfer is driven by XML deep_conditiontransfer / <DeepConditionTransfer>.`；有规则 `[ConditionTransfer] 1 container(s), 14 recipe(s), 36 participating item prefab(s) (interval 0.25s).`；无规则 `[ConditionTransfer] no active condition transfer containers or recipes found.`

## 22. 敌人 AI 战斗行为（职业 / 伤病 / 威胁逃离）

实现模块：`SharedProject/SharedSource/EnemyBattleBehavior/`（`EnemyBattleBehaviorRules.cs`、`EnemyBattleBehaviorPatch.cs`）。已完全替代并停用 `Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua`（含手雷逃离 `HumanAiFleeGrenade`、后脑勺视野 `HumanAiVision`、战斗随机换武器 `AIRandomWeapon`；`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 22.1 `<Job>` 属性（`<Job>` 定义元素，如 `NPC/deep_jobs.xml`）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_attackdistancelimit` | 正有限浮点（世界像素） | 不限制 | 远程武器最大开火距离（拦截 `AIObjectiveCombat.UseWeapon`，兼容 NFF；受击后 `deep_counterattackbypassseconds` 内经 `AiState.LastAttackedTime` 自动放开以立即反击） |
| `deep_counterattackbypassseconds` | 非负有限浮点（秒） | `1.0` | 受击后临时放开 `deep_attackdistancelimit` 以允许立即反击的时间窗口；`0` 表示关闭 |
| `deep_attackdistancelimitbypassaffliction` | 伤病 `identifier` | 空 | 拥有该伤病（强度 > 0.1）时临时解除射程限制 |
| `deep_canreport` | `true` / `false` | `true` | `false` 时拦截 `HumanAIController.RespondToAttack` 不向同伴呼救，改为立即对非友军攻击者添加 `CombatMode.Offensive` 反击 |
| `deep_forceoffensive` | `true` / `false` | `false` | `true` 时在 `Character.get_ForceOffensiveCombatBehavior` 按需返回 `true`（零定时轮询） |
| `deep_targetupdatetimemultiplier` | 正有限浮点 | 原版 `0.2` | 覆写 `AIObjectiveFightIntruders.TargetUpdateTimeMultiplier`（如 `1.0` 降低 80% 扫描频率） |
| `deep_spotenemiesinterval` | 正有限浮点（秒） | 原版无节流 | 节流 `HumanAIController.SpotEnemies()` 最小执行间隔 |
| `deep_nocrouch` | `true` / `false` | `false` | `true` 时禁止该职业 AI 蹲姿 |
| `deep_visionfov` | 正有限浮点（度） | `180` | 敌对 HumanAI 对玩家队伍的身体朝向水平视野角；`>= 360` 表示不限制 |
| `deep_randomweaponswitch` | `true` / `false` | `true` | 是否允许该职业 AI 在 `TryArm` 战斗中周期性随机切换武器（优先级 >= 30，> 1000 锁定） |
| `deep_weaponswitchinterval` | 正有限浮点（秒） | `4` | 随机切换武器冷却间隔 |

当前仓库的 `NPC/deep_jobs.xml` 已为 4 个深潜敌人职业配置上述 AI 属性（`deep_attackdistancelimit="1100"`、`deep_counterattackbypassseconds="1.0"`、`deep_canreport="false"`、`deep_forceoffensive` 安保 `true` / 医生 `false`、`deep_targetupdatetimemultiplier="1.0"`、`deep_spotenemiesinterval="0.5"`、`deep_nocrouch="true"`）。`<Affliction>` / `<Item>` 两部分（§22.2 / §22.3）同样已配置。

### 22.2 `<Affliction>` 属性（`Afflictions/afflictions.xml`）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_aiorder` | `dismiss` 或 `OrderPrefab` identifier（如 `fightintruders`） | 不启用 | 伤病强度 > 0.5 时经 `AddLimbAffliction` 即时触发对应 AI 指令，并在小活跃集内按 1 s 复查至伤病消退（无伤病时零开销） |
| `deep_aiforceorder` | `true` / `false` | `false` | 下达指令时是否同时设 `force: true` 并调用 `HumanAIController.SetForcedOrder` |
| `deep_aimlimb` | `head` / `thigh` / `legs` / `torso` | `torso` | AI 攻击时强制瞄准目标指定肢体（兼容旧 ID `deep_aim_head_detect` / `deep_aim_thigh_detect` / `deep_aim_legs_detect`） |
| `deep_executeplayers` | `true` / `false` | `false` | `true` 时攻击未死玩家不放弃目标且最低优先级提至 `91`（兼容旧 ID `deep_execute_detect`） |

### 22.3 `<Item>` 手雷逃离属性（`weapon/explosive/explosive.xml`）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_aifleerange` | 正有限浮点（世界像素） | 不启用（仅标 `deep_ai_escape` tag 兼容默认 `1300`） | 人类 AI 感知并倒退逃离该威胁物品的半径，逃离期间同步抑制 `UseWeapon` 开火 |
| `deep_aifleethreshold` | 有限浮点 | `90` | `Item.Condition < deep_aifleethreshold` 视为已激活威胁 |

### 22.4 验收（2026-12-14，无头专服 Dugong，seed `oHKHAipB`）

- 启动日志（全模块零插件错误、对应 3 份旧 Lua 均未运行）：
  - `[ClaymoreAutoArm] 6 item prefab(s) define deep_autoarmmode (scan interval 0.25s).`
  - `[ConditionTransfer] 1 container(s), 14 recipe(s), 36 participating item prefab(s) (interval 0.25s).`
  - `[EnemyBattleBehavior] installed 15 hook(s) (job combat rules, grenade flee, body FOV, random weapon switch, order afflictions).` + `loaded 2 job rule(s), 2 order affliction(s), 0 aim-limb rule(s), 0 execute rule(s), 7 flee-threat item(s).`
    - 注：这是 2026-12-14 改名前的历史验收记录；当前仓库 XML 未标注 `<Job>` 属性，按代码逻辑现构建应为 `loaded 0 job rule(s)`，而 `2 order affliction(s)` 与 `7 flee-threat item(s)` 仍由 `<Affliction>` / `<Item>` 属性提供（2026-12-16 核对）。
- `ConditionTransfer`：向 `deep_plate_repairtable` 放入 `deep_plate_ceramic_4`（`50`）与 `deep_plate_repair_tool_ceramic`（`100`），实测修复后精准停在 `100` 与 `87.5`（严格 `drainRatio = 0.25` 无多扣）。
- `ClaymoreAutoArm`：Team1 角色脚下放 `deep_claymore`（`nonteam1`）历经 21 s 保持 `Condition = 99` 未误炸；同位置放 `deep_claymore_enemy`（`team1`）当秒触发归零引爆并击杀目标。
- `EnemyBattleBehavior`：`deep_securityofficer_enemy` 实时返回 `ForceOffensiveCombatBehavior = true`；施加 `deep_hunting_order_detect` 立即写入 `ForcedOrder = fightintruders`；敌对 NPC 背对/面向 Team1 船员时 `AIObjectiveFightIntruders.IsValidTarget` 分别为 `false` / `true`；在船员右侧 `+80` 处生成 `deep_f1_ammo`（`Condition = 50`）立即触发 `TargetMovement.X = -4.66`、`TargetDir = Right` 面向威胁倒退撤离。

## 23. 耳机脚步声放大与门后穿透：`deep_footstepvolumemult` 系列属性

实现模块：`ClientProject/ClientSource/HeadsetFootstepAmplifier/`（`HeadsetFootstepAmplifierRules.cs`、`HeadsetFootstepAmplifierPatch.cs`）。已完全替代并停用 `Lua/Scripts/PeachTechnology/HeadsetFootstepAmplifier.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 23.1 属性（写在 `<Item>` 元素本身）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_footstepvolumemult` | 非负有限浮点 | `1.0` | 本地玩家佩戴时，放大**其他人类角色**脚步声的音量倍率 |
| `deep_footsteprangemult` | 非负有限浮点 | `1.0` | 放大**其他人类角色**脚步声的可闻范围倍率（在原版距离剔除上游生效） |
| `deep_selffootstepvolumemult` | 非负有限浮点 | `1.0` | 调整**本地玩家自身**脚步声音量倍率（`1.0` = 原版不变） |
| `deep_footstepdoorpenetration` | 非负有限浮点 | `0.0` | 门后穿透半径比例：`0` 原版闷音；`0 < p < 1` 在直线距离 `p * far` 内解除门后闷音；`>= 1` 全范围解除门后闷音；水下与 `LowPassMultiplier < 0.5` 闷音始终保留 |
| `deep_footsteppriority` | 整数 | `0` | 同时佩戴多个带此属性的装备（如战术耳机 + 幽灵头盔）时的优先级，数值越大越优先 |

### 23.2 行为与性能

- 纯客户端逻辑，单人与多人均独立按本地 `Character.Controlled` 判定，服务器零参与。
- **事件驱动零轮询**：通过 `CharacterInventory.PutItem` / `RemoveItem` 标记脏位，仅在本地玩家切换装备、切换控制角色或复活时按 `UintIdentifier` O(1) 重算当前生效配置（消除原 Lua 0.5 s `think` 轮询，换装 0 ms 生效）。
- **零重复查表与免 BFS 穿透**：`Ragdoll.PlayImpactSound` 提前按人类/自身筛选生产者，`SoundPlayer.PlaySound(string, ...)` 仅校验 `"footstep"` 前缀，实际倍率修改与门后穿透放在内层 `SoundPlayer.PlaySound(Sound, ...)` 前缀中：
  - 直接读取已解析 `Sound.BaseGain` / `Sound.BaseFar`，**彻底消除二次 `SoundPlayer.GetSound` LINQ 全表扫描**；
  - 满足门后穿透条件且未处水下/低通伤病时直接置 `ignoreMuffling = true`，**彻底省去 `SoundPlayer.ShouldMuffleSound` Harmony 补丁与原版 `Hull.FindHull` / `Hull.GetApproximateDistance` 房间图 BFS**；
  - 所有作用域状态均经 `Prefix + Finalizer` 嵌套保存/还原，热路径零堆分配。
- 已配置物品：
  - `jobgear/headset.xml`：`gssh01_headset`（`v=3.0, r=3.5, s=2.0, d=0.2, p=50`）、`m32_headset`（`v=2.0, r=3.0, s=1.0, d=0.4, p=40`）、`walker_headset`（`v=2.0, r=3.0, s=0.5, d=0.5, p=30`）；
  - `jobgear/helmet.xml`：`deep_fast_helmet_ghost_origin`（`v=2.2, r=3.2, s=1.0, d=0.4, p=20`）、`deep_fast_helmet_ghost`（`v=2.2, r=3.2, s=1.0, d=0.4, p=10`）。

## 24. 手持武器旋转枪管：`<DeepSpinningBarrels>`

实现模块：`SharedProject/SharedSource/SpinningBarrels/SpinningBarrels.cs`（已注册为原生 `ItemComponent`，客户端同时实现 `IDrawableComponent`）。已完全替代并停用 `Lua/Scripts/PeachTechnology/SpinningBarrels.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 24.1 元素与属性（`<DeepSpinningBarrels>` 作为 `<Item>` 子元素）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `texture` | 贴图路径（支持 `%ModDir%`，按所在内容包自动解析） | 必填 | 枪管条带贴图 |
| `sourcerect` | `x,y,w,h` | 全图 | 单根枪管条带裁剪区域 |
| `origin` | `ox,oy`（相对 `sourcerect` 比例，允许 `> 1`） | `0.5,0.5` | 旋转锚点（如 `0.5,1.4` 使轴心位于条带近端外侧 `0.4h`） |
| `deep_barrelcount` | `1..32` 整数 | `6` | 旋转枪管根数 |
| `deep_muzzleattop` | `true` / `false` | `false` | `true` 表示枪口在条带顶端；`false` 自动垂直翻转条带（`SpriteEffects.FlipVertically`） |
| `deep_pivot` | `px,py`（物品贴图像素偏移） | `0,0` | 枪管簇轴心相对物品 Sprite 原点的偏移 |
| `deep_spindistance` | 非负浮点 | `45` | 伪 3D 垂直摆动幅度（实际乘 `Item.Scale`） |
| `deep_depthdelta` | 浮点（>= -0.5） | `0` | 相对枪体最终绘制深度的额外偏移 |
| `deep_maxspinspeed` | 非负浮点（度/秒） | `1800` | 满转速 |
| `deep_spinupaccel` | 正浮点（度/秒²） | `2700` | 扣住扳机时的升速加速度 |
| `deep_spindownaccel` | 正浮点（度/秒²） | `900` | 松开扳机后的惯性减速度 |
| `deep_triggertimeout` | 正浮点（秒） | `0.1` | 两次 `Use` 调用间判定仍在扣扳机的最大间隔 |

### 24.2 行为与性能

- **零 Harmony 补丁、零轮询、零全表扫描**：
  - 服务端为空宿主组件（0 逻辑、0 贴图加载、XML 解析零报错）；
  - 客户端作为原生 `IDrawableComponent`，由 `Item.Draw` 仅对**屏幕可见且未收纳/未背负**的该类物品直接调用 `Draw(...)`（同步支持潜艇编辑器静态预览），并复用原版已算好的 `itemDepth`（含手持深度与穿戴物遮挡）和 `overrideColor`，彻底消除原 Lua 的 `Submarine.DrawPaintedColors` 补丁、`Item.Use` 补丁、手持深度复刻及 3 秒一次的 `Item.ItemList` 全表扫描；
  - 重写 `ItemComponent.Use(...)` 返回 `false` 记录扳机时间，不干扰武器自身开火/音效/StatusEffect；
  - 渲染热路径极致化：静止空闲时跳过速度/相位积分；利用三角恒等式将每帧三角计算减半至单次 `MathF.SinCos`；循环外预计算阴影基准色并用直接 `SpriteBatch.Draw` 替代多层 `Sprite.Draw` 虚调用；按 `ItemPrefab.UintIdentifier` 共享单个懒加载 `Sprite`，每帧零堆分配，插件卸载时于 `DisposeGraphics()` 调 `Sprite.Remove()` 彻底释放。
- 已配置物品：`Deep-Diving-Armory-Supporter-Pack/SupporterPack/Weapon/machinegun/machinegun_tun/hs3000.xml`（`deep_hs3000`）。
- 日志：有规则 `[SpinningBarrels] N item prefab(s) declare <DeepSpinningBarrels>: <identifier 列表>`；缺少 `texture` 时告警 `[SpinningBarrels] item '<identifier>' <DeepSpinningBarrels> is missing 'texture'.`
- 验收（2026-12-14，全平台 6 目标 Release 零错零警告构建 + 无头专服 Dugong）：生成 `deep_hs3000` 及 5 件耳机/头盔均零报错零警告，`deep_hs3000` 正常挂载 `DeepSpinningBarrels` 原生组件。

## 25. 深潜防弹护甲系统：`<DeepArmor>`

实现模块：`SharedProject/SharedSource/DeepArmor/`（`DeepArmor.cs` 空宿主组件、`DeepArmorRules.cs` 解析与缓存、`DeepArmorPatch.cs` 权威弹道护甲拦截与客户端跳弹音效同步）。采用 `Deep` 前缀与 VCE 本体 `VCE_ArmorSystem` / `ArmorPrefab` 完全隔离。已完全替代并停用 `Lua/Scripts/AliceTechnology/armorMain.lua`、`armorconfigs.lua`、`CL_PlayRicochetSound.lua`、`VCEFramework.lua`、`configmisc.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 25.1 元素与属性（`<DeepArmor>` 作为 `<Item>` 子元素）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_type` | `metal` / `composite` / `ceramic` | `metal` | 耐久损耗公式类型：金属按固定步长、复合按伤害强度线性、陶瓷按伤害强度与当前耐久反比加速破损 |
| `deep_level` | 整数 | `0` | 防护等级（与子弹 `penetration * 10` 比较） |
| `deep_ricochetchance` | `0..1` 浮点 | `0` | 跳弹概率；`penLevel - deep_level >= deep_forcepenoverride` 时被碾压无视跳弹；`deep_playsound="false"`（如后坐力 `StatusEffect`）、自身伤害或 `blunttrauma` 不触发跳弹与音效 |
| `deep_forcepenoverride` | 正整数 | `2` | 碾压穿深差值阈值 |
| `deep_aftereffectmultiplier` | 非负浮点 | `1.0` | 击穿后残留伤害倍率 |
| `deep_penresistance` | 非负浮点 | `0.0` | 击穿后穿深衰减系数（扣减 `floor(deep_level * deep_penresistance)`） |
| `deep_ignoredamage` | `true` / `false` | `false` | `true` 时不扣护甲耐久 |
| `deep_maxhits` | 非负浮点 | `0` | 满耐久可承受标准命中次数（`deep_ignoredamage="false"` 时生效） |
| `deep_maxcondition` | 非负浮点 | `0` | 满耐久基准值（`deep_ignoredamage="false"` 时生效） |
| `deep_enablecorrection` | `true` / `false` | `false` | 未击穿或跳弹时是否施加钝击修正伤病 |
| `deep_correctionaffliction` | Affliction identifier | 空 | 未击穿/跳弹施加的修正伤病 ID（如 `deep_bullet_injury`、`deep_headshot_deadly`） |
| `deep_correctionmultiplier` | 非负浮点 | `0.0` | 未击穿修正伤病强度系数 |
| `deep_isplatecarrier` | `true` / `false` | `false` | 是否允许内部插板槽位（胸/臂/裆）生效 |
| `deep_ishelmet` | `true` / `false` | `false` | 带可掀面罩头盔：`LightComponent.IsOn == true` 时视为掀开面罩不提供防护 |
| `deep_clamppen` | `true` / `false` | `false` | 是否将穿深钳制在 `0..1`（等级 `0..10`） |
| `deep_protectionarea` | 逗号分隔 `LimbType` 列表 | 空（内插板） | 外衣/头盔/外骨骼覆盖的肢体集合（加载期编译为 64 位位掩码） |
| `deep_targetidentifiers` | 逗号分隔伤病 ID/类型，或 `Any` | `gunshotwound` | 触发护甲拦截的伤病标识或 `AfflictionType`；旧别名 `deep_targetidentifier` 仍兼容读取 |
| `deep_playsound` | `true` / `false` | `true` | 跳弹时是否播放音效 |
| `deep_ricochetsound` | 音频路径（支持 `%ModDir%`） | `%ModDir%/jobgear/sound/ricochet.ogg` | 跳弹音效文件（按规范路径去重，全局共享单个 OpenAL 缓冲区） |
| `deep_soundrange` | 非负浮点 | `3200` | 跳弹音效传播距离（多人仅向该范围内客户端单播） |

### 25.2 行为与极致性能

- **热路径零分配**：`LimbType -> (InvSlotType, PlateSlotIndex)` 采用静态数组 O(1) 映射；装备配置按 `ItemPrefab.UintIdentifier` O(1) 查表；`deep_protectionarea` 编译为 `ulong` 位掩码单周期位判；单目标伤病快速路径零循环；`IList<Affliction>` 索引遍历零装箱；耐久公式系数与 `CorrectionPrefab` 均于 `Warm()` 预计算。
- **直连下游零冗余补丁**：未击穿/跳弹结果直接内存内调用 `DeepHitmarker.HitmarkerSync.OnArmorOutcome(...)`，彻底移除 `HitmarkerSync` 对 `Character.DamageLimb` 的后置补丁；`MoreInformationDisplay` 优先 O(1) 直读 `DeepArmorRules`，消除启动时扫描解析 `armorconfigs.lua` 的开销。
- **音效内存减负 88 倍**：客户端按规范路径去重懒加载 `Sound`，88 件护甲共享 1 个 OpenAL 音频实例，插件卸载于 `DisposeGraphics()` 释放防 ALC 泄漏；多人仅向 `SoundRange` 范围内的客户端单播 `NetworkHeader.DeepArmorRicochet`。
- **已迁移物品**：DDA 主包（13 个 XML）+ Supporter-Pack（3 个 XML）共 **88 件**现存护甲/插板/头盔/外骨骼全量迁移至 `<DeepArmor>`（旧表残留的外部/更名 ID `deep_zhenli_Suit` 无对应本地 XML 实体）。
- 日志：安装 `[DeepArmor] native ballistic armor hook installed.`；有规则 `[DeepArmor] loaded N <DeepArmor> prefab(s) (carriers=…, plates=…, helmets/suits=…).`

## 26. 瞄具瞄准缩放：`deep_zoomoffset` / `deep_zoommultiplier` / `deep_zoomminmultiplier` / `deep_zoommaxmultiplier` / `deep_zoomstep`

实现模块：`ClientProject/ClientSource/SightZoom/`（`SightZoomRules.cs` 解析与缓存、`SightZoomPatch.cs` 补丁）。已完全替代并停用 `Lua/Scripts/BenzeneTechnology/zoom.lua`（`init.lua` 已注释，脚本顶部已加 `do return end`）。

### 26.1 属性（写在 `<Item>` 元素本身）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_zoommultiplier` | 正有限浮点 | 不启用（固定模式） | 固定倍率模式：瞄准时每帧 `OffsetAmount = lerp(OffsetAmount, deep_zoomoffset, deep_zoommultiplier)`，鼠标滚轮不改变倍率 |
| `deep_zoomminmultiplier` | 非负有限浮点 | `0` | 可变倍率模式下界；也是首次瞄准时的初始倍率 |
| `deep_zoommaxmultiplier` | 非负有限浮点 | 不启用（可变模式） | 可变倍率模式：与 `deep_zoomminmultiplier` 组成区间，滚轮每格加减 `deep_zoomstep` 并夹在区间内 |
| `deep_zoomoffset` | 非负有限浮点 | `900` | 瞄准时相机 `OffsetAmount` 趋近的目标值 |
| `deep_zoomstep` | 正有限浮点 | `0.07` | 可变倍率模式每格滚轮增量（滚轮上 = 减小，滚轮下 = 增大） |

- 同一物品同时写 `deep_zoommultiplier` 与 `deep_zoommaxmultiplier` 时，可变模式优先（与旧 Lua 先查 multiZoom 再查 zoomLevels 的优先级一致）。
- 只写 `deep_zoomoffset` / `deep_zoomstep` 不会启用缩放。
- 规则查找范围：手持物品自身及其自身物品栏（`OwnInventory`，如枪内安装的瞄具）递归查找；任意可变规则优先于固定规则，与旧 Lua 一致。
- 可变倍率状态按**手持物品**的 `ItemPrefab.UintIdentifier` 保存（对应旧 Lua 的 `stateKey = item.Prefab.Identifier.value`），每回合结束清空。
- 端侧与性能：纯客户端，`Character.ControlLocalPlayer(float, Camera, bool)`（3 参）后置补丁；无规则时热路径首行短路；规则按 `UintIdentifier` O(1) 查表，递归扫描零堆分配；手持判定保持 Lua 的右手优先、左手兜底，且仅在 `AnimController.IsAiming` 时生效。
  - 热路径命中解析缓存时只做 1 次引用比较 + 2 次 `uint` 版本比较 + 1 次相机乘加（`OffsetAmount += (Offset - OffsetAmount) * multiplier`），不再扫描物品栏或查倍率字典；滚轮只读 1 次 `PlayerInput.ScrollWheelSpeed`。
  - 规则解析缓存仅在手持物品变化、规则版本 `SightZoomRules.Version` 变化（内容重载/回合开始）或物品容器版本变化时刷新；容器版本由 `Inventory.PutItem` / `RemoveItem` / `ForceToSlot` / `ForceRemoveFromSlot` / 客户端联机 `ApplyReceivedState`（仅 `Owner is Item`）与 `TrySwapping` 的轻量前缀递增，装/卸瞄具下一帧即生效，多人同步同样覆盖。
  - 可变倍率保存在当前缓存并在切枪/失效时按手持物品 prefab 回写字典（对应 Lua `zoomStates`）；`Warm()` 属性解析为单遍 `FirstAttribute/NextAttribute` 链表遍历，无 LINQ/闭包/迭代器分配。
- 日志：
  - 安装：`[SightZoom] sight zoom is driven by deep_zoomoffset/deep_zoommultiplier/deep_zoomminmultiplier/deep_zoommaxmultiplier/deep_zoomstep item XML attributes.`
  - 有规则：`[SightZoom] N item prefab(s) declare sight zoom: ...`（按 identifier 字典序，超过 160 字符截断）
  - 无规则：`[SightZoom] no item defines deep_zoommultiplier or deep_zoommaxmultiplier; sight zoom is inactive.`

### 26.2 失败策略

- `deep_zoomoffset` 无法解析 / 非有限 / 为负 → 告警并使用默认 `900`，规则保留。
- 固定 `deep_zoommultiplier` 无法解析 / 非有限 / `<=0` → 告警并忽略该物品的缩放规则（fail-closed）。
- 可变模式任一值非法（`deep_zoomminmultiplier < 0`、`deep_zoommaxmultiplier < 0`、`deep_zoommaxmultiplier < deep_zoomminmultiplier`、`deep_zoomstep <= 0`、无法解析 / 非有限）→ 告警并忽略该物品的缩放规则。
- 告警按问题签名去重，不会每回合刷屏。

### 26.3 已迁移物品

| 物品 | 属性 |
|---|---|
| `2x_sight` | `deep_zoommultiplier="0.2"` |
| `2.5x_sight` | `deep_zoommultiplier="0.25"` |
| `3x_sight` | `deep_zoommaxmultiplier="0.6"` |
| `thermalgoggles_sight_6x` | `deep_zoommultiplier="0.6"` |
| `8x_sight` | `deep_zoommultiplier="0.8"` |
| `1_3x_sight` | `deep_zoommaxmultiplier="0.3"` |
| `deep_8x_telescope` | `deep_zoommaxmultiplier="0.8"` |
| `deep_xm25` / `deep_saintpredator` / `deep_fgm172a` / `deep_fgm172b` | `deep_zoommultiplier="0.3"` |
| `deep_izanagi_paidaxing` / `deep_Gauss_Benzoyl_Peroxide` | `deep_zoommultiplier="0.8"` |
| `deep_vhs_d3_baka` / `deep_LYXN` / `deep_g36c_roger` | `deep_zoommultiplier="0.3"` |
| `deep_sa58_sheep` | `deep_zoommaxmultiplier="0.3"` |

DDA 主包与 Supporter-Pack 中重复的 `deep_saintpredator` 均已同步更新；旧 `zoom2x` / `zoom1-8x` 等标签已从对应物品的 `tags` 中删除（全仓无其他引用）。

### 26.4 示例

固定 3 倍（等同旧 `zoom3x`：offset 900、multiplier 0.3）：

```xml
<Item identifier="example_scope_3x" ... deep_zoommultiplier="0.3">
```

可变 1–8 倍（等同旧 `zoom1-8x`：范围 0..0.8、步长 0.07）：

```xml
<Item identifier="example_scope_1_8x" ... deep_zoommaxmultiplier="0.8">
```

自定义偏移与步长：

```xml
<Item identifier="example_scope_custom" ... deep_zoomoffset="1200" deep_zoomminmultiplier="0.05" deep_zoommaxmultiplier="0.5" deep_zoomstep="0.05">
```

### 26.5 行为与验收

- 钩子：`Character.ControlLocalPlayer(float, Camera, bool)` 后置补丁（仅客户端程序集存在该方法）；直接使用传入的 `cam`，与原 Lua 的 `Screen.Selected.Cam` 等价。
- 行为对齐旧 Lua：固定倍率每帧向 `deep_zoomoffset` 插值；可变倍率滚轮上减 `deep_zoomstep`、滚轮下加 `deep_zoomstep` 并夹在 `[deep_zoomminmultiplier, deep_zoommaxmultiplier]`；手持枪械内安装的可变瞄具优先于枪身固定倍率；`WHEEL_COOLDOWN = 0` 无节流的原行为保持一致（`PlayerInput.ScrollWheelSpeed` 为每帧增量，不会连发）。
- 编译验收（2026-12-15）：`WindowsSolution.slnf` / `LinuxSolution.slnf` / `OSXSolution.slnf` Release 三端构建均 0 error，`SightZoom` 两个文件无任何 warning；6 个部署产物已刷新（Client DLL 含 `SightZoom` 类型，Server DLL 不编译该客户端模块），Windows 两个 DLL 的 MD5 与 `Data/approvedassemblies.xml` 一致。
- **验收边界**：镜头 `OffsetAmount` 缩放与鼠标滚轮属于客户端实时输入/渲染表现，无头专服无法构造；客户端内验收需人工开镜观察（或连接带 MCP 的客户端检查 `list_harmony_patches` 命中 `Character.ControlLocalPlayer` owner = `Deep-Diving-ArmoryClient`）。规则解析与车载瞄具/可变瞄具的物品属性已按上述表格全量核对。
- 无头专服验收（2026-12-15，Dugong 沙盒，MCP `target: server`）：进程 PID 30920 冷启动到大厅，DDA 插件加载且 0 warning、0 error（仅有既有第三方 `clientpermissions.xml`/`health.lua` 噪音）；回合启动后 `[ResistanceLimit]` / `[DamageFallOff]` / `[AdjustEquipmentStat]` / `[DeepArmor]` 等汇总行正常。`spawn_item` 逐一生成当前生效的迁移物品全部成功且无日志报错：`2x_sight`、`2.5x_sight`、`3x_sight`、`8x_sight`、`1_3x_sight`、`thermalgoggles_sight_6x`、`deep_8x_telescope`、`deep_saintpredator`、`deep_sa58_sheep`、`deep_izanagi_paidaxing`、`deep_Gauss_Benzoyl_Peroxide`、`deep_vhs_d3_baka`、`deep_LYXN`、`deep_g36c_roger`。`deep_xm25` / `deep_fgm172a` / `deep_fgm172b` 在 `weapon/explosive/launchers.xml` 与 `weapon/grenadelauncher/gl_tun/xm25.xml` 中已同步属性，但这两个文件未被 `filelist.xml` 引用，属历史未加载内容，因此 `spawn_item` 返回 Unknown item prefab。Server DLL 不编译 `SightZoom`、专服无 `Character.ControlLocalPlayer`，`list_harmony_patches` 在专服无对应条目属预期。

## 27. 榴弹发射器真实装填状态机：`<DeepGrenadeReload>`

实现模块：`SharedProject/SharedSource/GrenadeReload/`（`GrenadeReloadRules.cs` 解析与缓存、`GrenadeReload.cs` 原生 `ItemComponent` 状态机、`GrenadeReloadPatch.cs` 零反射钩子）。已完全替代并停用 `Lua/Scripts/BenzeneTechnology/ReloadGrenadeLauncher/M32.lua`，并统一接管 `deep_m32`、`deep_m79`、`deep_gl40` 的装填流程（彻底移除 `Condition=0` 锁枪 Hack 与大量延迟 `StatusEffect`）。

### 27.1 属性（`<DeepGrenadeReload ... />` 单个自闭合 `<Item>` 子元素，无子标签）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_style` | `revolver` \| `breakaction`（别名 `break_action` / `single`） | `revolver` | 程序化平滑姿态预设：`revolver` 对应转轮逐发装填（如 M32）；`breakaction` 对应折管单发装填（如 M79 / GL40） |
| `deep_ammo` | 逗号分隔物品 identifier 或 tag | 缺省=主容器任意物品 | 仅匹配的弹药插入主 `<ItemContainer>` 槽位（`slot < MainContainerCapacity`）时触发装填；子容器槽位永不触发 |
| `deep_opentime` | 非负有限浮点（秒） | `revolver: 1.15` / `breakaction: 0.45` | 开仓动作持续时长 |
| `deep_inserttime` | 非负有限浮点（秒） | `revolver: 0.78` / `breakaction: 0.65` | 单发塞弹持续时长；批次内多发连塞按此步进逐发推进 |
| `deep_closetime` | 非负有限浮点（秒） | `revolver: 0.38` / `breakaction: 0.65` | 关仓归位持续时长 |
| `deep_interruptible` | `true` \| `false` | `revolver: true` / `breakaction: false` | 装填塞弹阶段按左键开火时，若弹仓内已有弹则立即清空剩余队列并转入 `Closing`，合仓完毕马上可反击 |
| `deep_opensourcerect` | `x,y,w,h`（`w,h > 0`） | 缺省不换图 | 开仓期间武器 `activeSprite` 裁切区域（按 Prefab 缓存独立开仓 `Sprite` 并重算 `size`/`RelativeOrigin`，合仓自动调用 `SetActiveSprite()` 还原） |
| `deep_opensound` / `deep_insertsound` / `deep_closesound` / `deep_ejectsound` | 音效路径（支持 `%ModDir%` 与相对路径） | 缺省无音效 | 客户端全局按规范路径去重预加载并在对应阶段播放；`deep_ejectsound` 仅在有实射空壳退壳时播放 |
| `deep_ejectdelay` | 非负有限浮点（秒） | `0.35` | 进入开仓阶段后触发真实退壳粒子/硝烟/音效的延迟 |
| `deep_ejectparticle` | 粒子名（如 `deep_casingfirearm_40mm`） | 缺省无 | 开仓时按本次实射空壳数（`_spentShells`）抛出的弹壳粒子 |
| `deep_ejectsmoke` | `true` \| `false` | `false` | 开仓退壳时伴随少量 `fleshsmoke` 硝烟 |
| `deep_volume` / `deep_range` / `deep_frequencymultiplier` | `>=0` / `>=0` / `>0` | `1.0` / `500` / `1.0` | 装填音效音量、传播范围与播放速率 |

### 27.2 行为与性能优化

- **零分配确定性状态机（`Idle -> Opening -> Inserting -> Closing -> Idle`）**：
  - 闲置时 `IsActive = false`（零每帧开销）；装填期间由原版 `ItemComponent.Update(deltaTime)` 驱动，零协程、零闭包分配、游戏暂停自动冻结、`UpdateWhenBroken = true` 防止受损卡态。
  - 双端均经 `ItemContainer.OnItemContained` 同步进入状态机，按相同时间常量推进，**零额外网络同步包**。
- **彻底废弃 `Condition=0` 锁枪 Hack**：
  - `GrenadeReloadPatch` 在 `RangedWeapon.Use` / `SwitchableRangedWeapon.Use` 前置拦截装填期开火（先按 `GrenadeReloadRules.HasRule(prefab.UintIdentifier)` O(1) 短路，非榴弹枪开销 ~2ns），不污染 `Item.Condition`、不误触 `OnBroken`、不致读档坏枪。
  - 后置补丁在击发成功（`__result == true`）时累加 `_spentShells`，下次开仓仅按真实已打空壳数抛壳与播壳落音（未开火的新枪不会凭空掉空壳）。
- **自动基线快照、独立开仓贴图与高爆发程序化动画（客户端）**：
  - `OnItemLoaded()` 自动快照 `<Holdable>` 初始姿态（正确处理 `item.FlippedX` 翻转符号），合仓结束 100% 精准归位；
  - 开仓贴图按 `ItemPrefab.UintIdentifier` 缓存一份独立只读 `Sprite`（按新 `SourceRect` 重算 `size` 与 `RelativeOrigin`），直接驱动 `item.activeSprite` 并通过 `Item.SetActiveSprite` 末优先级 Postfix 防中途覆盖，不污染同 Prefab 其他实例，合仓时调用 `item.SetActiveSprite()` 无缝还原；
  - 动作采用 `EaseOutQuart` / `EaseOutBack` 爆发曲线与 `ImpactPulse` 机械顿挫脉冲（开仓甩动、退壳抖腕、探包抓弹、推弹入膛撞击、拍合闭锁过冲），消除慢速平移漂浮感；
  - 音频与开仓贴图在 `DisposeGraphics()` 中统一释放（含 `Sprite.Remove()` 归还纹理引用计数），防 ALC 卸载泄漏。
- **失败策略**：`<DeepGrenadeReload>` 内任一属性非法 → 忽略该物品规则并按签名去重 `DebugConsole.ThrowError`，不影响其他物品。
- 日志：安装 `[GrenadeReload] native state-machine reload active (N weapon Use hook(s), driven by <DeepGrenadeReload>).`；有规则 `[GrenadeReload] N item prefab(s) declare <DeepGrenadeReload>: <明细列表>`；无规则 `[GrenadeReload] no item defines <DeepGrenadeReload>; grenade reload is inactive.`

### 27.3 示例

`deep_m32`（`weapon/grenadelauncher/gl_phy/m32.xml`）：

```xml
<DeepGrenadeReload deep_style="revolver"
               deep_opentime="1.15" deep_inserttime="0.78" deep_closetime="0.38"
               deep_opensourcerect="10,132,299,98"
               deep_opensound="%ModDir%/Sound/Weapons/M32/gunOther/OpenChamber.ogg"
               deep_insertsound="%ModDir%/Sound/Weapons/M32/gunOther/Insert.ogg"
               deep_closesound="%ModDir%/Sound/Weapons/M32/gunOther/CloseChamber.ogg"
               deep_ejectsound="%ModDir%/Sound/Weapons/M32/gunOther/grenadeShell.ogg"
               deep_ejectdelay="0.38"
               deep_ejectparticle="deep_casingfirearm_40mm"
               deep_ejectsmoke="true"
               deep_volume="1.5" />
```

`deep_m79`（`weapon/grenadelauncher/gl_steel/m79.xml`）：

```xml
<DeepGrenadeReload deep_style="breakaction"
               deep_opentime="0.45" deep_inserttime="0.65" deep_closetime="0.65"
               deep_opensourcerect="8,132,352,117"
               deep_opensound="%ModDir%/weapon/ammo/40mm_re.ogg"
               deep_ejectdelay="0.08"
               deep_ejectparticle="deep_casingfirearm_40mm"
               deep_ejectsmoke="true" />
```

## 28. 霰弹枪真实装填与射后循环：`<DeepShotgunReload>`

实现模块：`SharedProject/SharedSource/ShotgunReload/`（`ShotgunReloadRules.cs` 解析与缓存、`ShotgunReload.cs` 原生 `ItemComponent` 状态机、`ShotgunReloadPatch.cs` 零反射钩子）。已全量替代并停用 `Lua/Scripts/BenzeneTechnology/ReloadShotGun/` 下全部 6 个脚本（`M4_super90.lua`、`M590.lua`、`M870.lua`、`M1887.lua`、`supernova.lua`、`ServerSync.lua`），并接管 `deep_m4_super90`、`deep_m870`、`deep_1887`、`deep_m590`、`deep_supernova` 的装填、空仓挂机上膛、弹药带快装与射后抽拉/拨杆/枪机循环（彻底移除 `Condition=0` 锁枪 Hack、服务端耐久同步事件以及所有 `*PumbInSprite/*PumbOutSprite` LuaHook）。

### 28.1 属性（`<DeepShotgunReload ... />` 单个自闭合 `<Item>` 子元素，无子标签）

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_style` | `pump` \| `semiauto` \| `lever`（兼容 `pumpaction`/`semi`/`leveraction`） | `pump` | 装填与射后循环风格：`pump`（泵动，M870/M590/Supernova）、`semiauto`（半自动，M4 Super 90）、`lever`（杠杆顶装，M1887） |
| `deep_ammo` | 逗号分隔物品 identifier 或 tag | 缺省=主容器任意物品 | 仅匹配的弹药插入主 `<ItemContainer>` 槽位（`slot < MainContainerCapacity`）时触发装填；手电/瞄具/弹药带/芯片子容器永不触发 |
| `deep_hangtime` | 非负有限浮点（秒） | `1.25` | 空仓挂机上膛时长（空仓塞入首发时开膛直入药室并拍合枪机；`0` 表示跳过空挂直接走塞弹） |
| `deep_inserttime` | 非负有限浮点（秒） | `0.45` | 单次推弹入仓时长 |
| `deep_closetime` | 非负有限浮点（秒） | `0.20` | 装填结束或战术打断后高速回正到持枪位的时长 |
| `deep_cycledelay` | 非负有限浮点（秒） | `pump/lever: 0.14` / `semiauto: 0.02` | 开火成功后开始射后抽拉/拨杆/枪机复进动作的延迟 |
| `deep_cycletime` | 非负有限浮点（秒） | `pump/lever: 0.48` / `semiauto: 0.22` | 射后循环动作与开膛贴图切换时长（`0` 表示禁用射后循环；此阶段**不阻塞**开火） |
| `deep_interruptible` | `true` \| `false` | `true` | 塞弹期（`Inserting`）按左键开火时，若弹仓内已有弹则立即清空剩余塞弹队列并进入 `Closing`，归位完毕马上可开火反击 |
| `deep_fastreloadtag` | 配件 identifier 或 tag（空串表示禁用） | `shotgun_ammo_bag` | 枪内任意槽位装有匹配配件（如侧面弹药带）时，单次塞弹推进 `deep_fastreloadbatch` 发 |
| `deep_fastreloadbatch` | `>= 1` 整数 | `2` | 触发 `deep_fastreloadtag` 时每次 `deep_inserttime` 推进的弹药发数 |
| `deep_opensourcerect` | `x,y,w,h`（`w,h > 0`） | 缺省不换图 | 空仓挂机与射后抽拉/开膛期间武器 `activeSprite` 裁切区域（按 Prefab 缓存独立开膛 `Sprite` 并重算 `size`/`RelativeOrigin`，闭锁时自动调用 `SetActiveSprite()` 还原） |
| `deep_hangsound` / `deep_insertsound` | 音效路径（支持 `%ModDir%` 与相对路径） | 缺省无音效 | 客户端按规范路径全局去重预加载并在空仓挂机 / 每次塞弹时播放 |
| `deep_volume` / `deep_range` / `deep_frequencymultiplier` | `>=0` / `>=0` / `>0` | `1.5` / `500` / `1.0` | 装填音效音量、传播范围与播放速率 |

### 28.2 行为与性能优化

- **零分配确定性状态机（`Idle / Cycling / Hanging / Inserting / Closing`）**：
  - 闲置时 `IsActive = false`（零每帧开销）；装填与循环均由原版 `ItemComponent.Update(deltaTime)` 驱动，零协程、零反射、零额外网络同步包；
  - 槽位余弹统计与 `deep_fastreloadtag` 检测直接遍历 publicized `ItemInventory.slots`，热路径零装箱/零枚举器分配；
  - `RangedWeapon.Use` / `SwitchableRangedWeapon.Use` 前置补丁仅在 `Hanging` / `Inserting` / `Closing` 期间拦截开火（`Cycling` 期间永不阻塞开火），后置补丁在击发成功后启动 `Cycling` 并自动被装填打断，杜绝旧 XML 延迟 `StatusEffect` 与装填抢姿态的竞态问题；
  - 音频与开膛贴图在 `DisposeGraphics()` 中统一释放（含 `Sprite.Remove()` 归还纹理引用计数），防 ALC 卸载泄漏。
- **失败策略**：`<DeepShotgunReload>` 内任一属性非法 → 忽略该物品规则并按签名去重 `DebugConsole.ThrowError`，不影响其他物品。
- 日志：安装 `[ShotgunReload] native state-machine reload active (N weapon Use hook(s), driven by <DeepShotgunReload>).`；有规则 `[ShotgunReload] N item prefab(s) declare <DeepShotgunReload>: <明细列表>`；无规则 `[ShotgunReload] no item defines <DeepShotgunReload>; shotgun reload is inactive.`

### 28.3 示例

`deep_m870`（`weapon/shotgun/shotgun_phy/m870.xml`）：

```xml
<DeepShotgunReload deep_style="pump"
               deep_opensourcerect="11,172,489,156"
               deep_hangsound="%ModDir%/weapon/ammo/m870Hang.ogg"
               deep_insertsound="%ModDir%/weapon/ammo/m870Insert.ogg" />
```

`deep_m4_super90`（`weapon/shotgun/shotgun_phy/m4_super90.xml`）：

```xml
<DeepShotgunReload deep_style="semiauto"
               deep_opensourcerect="15,788,532,113"
               deep_hangsound="%ModDir%/weapon/ammo/m870Hang.ogg"
               deep_insertsound="%ModDir%/weapon/ammo/m870Insert.ogg" />
```

`deep_1887`（`weapon/shotgun/shotgun_steel/m1887.xml`）：

```xml
<DeepShotgunReload deep_style="lever"
               deep_opensourcerect="26,391,572,111"
               deep_hangsound="%ModDir%/weapon/ammo/m870Hang.ogg"
               deep_insertsound="%ModDir%/weapon/ammo/m870Insert.ogg" />
```

## 29. 2026-12-16 改名后验收

> 本次验收只针对「Deep 前缀统一改名」：构建、XML 解析、单元测试、无头专服启动/回合日志与组件名。客户端实时渲染/输入、战役端到端（`deep_cleanwreck` / `deep_fixroundspawn` 等）**未**在本次改名验收中重测；各章节 2026-12-12 ～ 2026-12-15 的历史验收记录不作为改名后的重测结果。

- **构建**：Windows / Linux / Mac × Client / Server 六端 Release 构建 0 error（本次改名后重新部署六产物）。
- **XML**：388/388 个 XML 解析通过（ElementTree / lxml / .NET `XmlReader` 交叉核对）；旧自定义属性/元素残留 0；BOM 与换行保持写前状态（DDA 与 Supporter-Pack 均校验；用户未提交的 alice→mile 改动保留）。
- **单元测试**：`EntitySpawnerBudget` 9/9；`UnstableCompatibility` Client 2/2、Server 2/2；`DeepAmmoLoaderRegression` 3849 checks。
- **无头专服**（Dugong 沙盒，MCP `target: server`，PID 17252；加载改名后重建的 DLL）：
  - 启动与回合日志无 DDA error / warning。
  - 回合日志（逐字）：`[NoCollisionHoldable] 5 item(s) with deep_nocollisionholdable: ...`、`[ResistanceLimit] 137 NPC(s) with resistance limits: gunshotwound <= 0.8`、`[DamageFallOff] 179 ammo item(s) declare damage falloff.`、`[AdjustEquipmentStat] 276 item prefab(s) declare 419 equip effect(s) (115 legacy affliction(s)).`、`[DeepArmor] loaded 88 <DeepArmor> prefab(s) (carriers=21, plates=54, helmets/suits=13).`。
  - `spawn_item` 实测组件名（均无组件缺失报错）：`deep_hs3000` → `DeepSpinningBarrels`；`deep_m32` / `deep_m79` → `DeepGrenadeReload`；`deep_m870` → `DeepShotgunReload`；`deep_mac10` → `DeepLimbDamageMultiplier`；`deep_plate_metal_3` → `DeepArmor`；`deep_556x45_virtual_30_stanag` → `DeepManualMagazineLoading`；`deep_new_ammoloader` → `DeepAmmoLoader`；`deep_AK47` → `DeepEquipEffects`；`deep_plate_repair_tool_ceramic` → `DeepConditionTransfer`。
  - `spawnnpc deep_ghost deep_ghost_sniper` 成功，且无 `SpawnBlindBox` 报错。
- **未在本次改名验收中重测**：客户端实时渲染/输入；战役端到端（`deep_cleanwreck` / `deep_fixroundspawn` 等）；`spawn_item` 只验证组件挂载与无缺失报错，不等于逐项功能回归。

### 29.1 启动状态汇总（`ModuleMonitor`，2026-12-16 追加，非 XML 属性变更）

自 2026-12-16 起，C# 功能模块不再逐条打印启动状态；`SharedProject/SharedSource/ModuleMonitor/ModuleMonitor.cs` 在启动时只输出一行：

```
[Deep-Diving-Armory] 34 module(s) enabled.       # 客户端（31 个共享 + HeadsetFootstepAmplifier、SightZoom、SpinningBarrels）
[Deep-Diving-Armory] 31 module(s) enabled.       # 专服（仅 31 个共享模块）
```

- 被汇总的模块 = `Plugin.Init` 中经 `ModuleMonitor.Install` 包装（或 `ModuleMonitor.Track` 注册）、原本会输出 `[模块名] ...` 启动状态的 34/31 个模块；`SpinningBarrels` 没有独立 `Install`，其 `Warm()` 在 `OnContentLoaded` 与 `RoundStarted` 都会调用；Supporter-Pack 的 prefab 到回合开始才可见，所以 `[SpinningBarrels]` 明细通常首个回合才出现；用 `Track` 注册后由两个时机的日志作用域捕获。不输出启动状态的内部补丁与基础设施（`ProjectilePatches`、`NoProjectileConsume`、`DeepAmmoLoader`、`RecyclerMerchant`、`EntitySpawnerBudget` 等）不参与计数，其错误仍照常显示；`MoreInformationDisplay` 的独立模组兼容提示仅在装了独立版时出现，`DeepAmmoLoader`/`ThermalVisablePatch` 的异常回退信息仅在触发时出现，这些都不参与计数、仍按原样输出。
- **错误/警告不会拦截**：`ThrowError` 走 `DebugConsole` 私有 `NewMessage(string, Color, bool, bool)` 重载；`AddWarning` 走 public 重载但消息以 `WARNING: ` 开头，不以模块前缀开头，因此错误和警告仍立刻打印。被 `DebugConsole.MessageHandler` 捕获到错误的模块记为 failed，汇总变为 `M/N module(s) enabled; failed: A, B.`（内容加载后且已注册模块数 > 0 时首次打印；若首个回合 `RoundStarted` 才出现新错误，会再打印更新行）。
- 模块状态与启动明细（含 `[DeepSlotExpanded]` 的中文扫描行、`[SpinningBarrels]` 的摘要（内容加载或回合开始时捕获）、各模块的 `N item(s) ...` 摘要）可在控制台执行 `deepmods`（别名 `deepmodules`）查看；`deepmods` 输出 `[OK]`/`[FAIL]` 与每模块明细。
- 因此，§2–§28 历史验收记录中的逐条 `[模块名]` 启动日志，现应到 `deepmods` 中查看；这些历史记录本身保留不改。此次未新增/修改任何 XML 属性或元素，§10 属性登记表不变。
- **2026-12-16 实测**：专服（PID 7492 / 27780 / 29524）启动仅见 `[Deep-Diving-Armory] 31 module(s) enabled.`，`deepmods` 列出 31 个 `[OK]`；客户端（PID 12040）启动仅见 `[Deep-Diving-Armory] 34 module(s) enabled.`，`deepmods` 列出 34 个 `[OK]`（含 `HeadsetFootstepAmplifier`/`SightZoom`/`SpinningBarrels`）；客户端首个回合 `RoundStarted` 后 34 个仍全 `[OK]`，且 `deepmods` 捕获到 `[SpinningBarrels] 1 item prefab(s) declare <DeepSpinningBarrels>: deep_hs3000`（控制台不再单独输出）；本次客户端启动日志 25 条、无 DDA 模块明细（改前同一客户端冷启动约 63 条）。负例：临时把 Supporter-Pack `Pigcat2.xml` 的首个 `deep_limitmax="0.8"` 改为 `"abc"`，专服启动回合先输出 `[Deep-Diving-Armory-Supporter-Pack] [ResistanceLimit] npc "deep_pigcat_team2_qaz_75": <DeepTargetAffliction deep_target="gunshotwound"> has an invalid deep_limitmax="abc" (expected a number).`，随后汇总更新为 `[Deep-Diving-Armory] 30/31 module(s) enabled; failed: ResistanceLimit.` 且 `deepmods` 显示 `[FAIL] ResistanceLimit`；测完还原并核对 SHA-256 一致。
- **未决项**：MCP `plugin_unload Deep-Diving-Armory`（客户端与专服）后 `deepmods` 命令已移除、`DebugConsole.NewMessage` 的 Harmony prefix 已撤销，但 ALC 仍未回收（`contextCollected=false`，`diagnose_unload` findings 为空）；同环境卸载 `Home & Harbor Expansion` 也返回相同结果，是否与本次 `ModuleMonitor` 有关尚未做基线对照，未计入本功能验收结论。

## 30. 爆炸布娃娃与屏幕闪光：`deep_ragdollseconds` / `deep_ragdollseconds_ragdolled` / `deep_flashseconds` / `deep_blockbyragdoll`

- **作用元素**：物品定义里 `<StatusEffect>` 内的 `<Explosion>` 子元素（当前 `weapon/explosive/explosive.xml` 的 `deep_stun_grenade` 与 `deep_stun_grenade_ammo` 标注：`deep_ragdollseconds="5" deep_ragdollseconds_ragdolled="2" deep_flashseconds="5" deep_blockbyragdoll="true"`）。
- **取值**：三个时长均为非负有限浮点秒，各自独立可选，但都 ≤0 或都未写 = 该爆炸不受影响；`deep_blockbyragdoll` 为可选 `true` / `false`，不写 = `false`（不跳过任何目标）。
- **语义**：爆炸物品（按 `damageSource` 反查 `ItemPrefab.UintIdentifier`，同一物品首个带属性的 `<Explosion>` 生效）在爆炸时，对攻击范围内（`Attack.Range`，含品质/技能加成）**所有存活生物**：
  - `deep_ragdollseconds` > 0：权威端对未处于布娃娃态的目标执行 `SetStun(seconds, allowStunDecrease: true, isNetworkMessage: true)`。`Stun > 0` → `AllowInput=false` → `CanMove=false` → 动画控制器走 `UpdateRagdollControlsMovement`，角色塌倒为布娃娃态，持续配置秒数后自行恢复。
  - `deep_ragdollseconds_ragdolled` > 0：权威端对已经处于布娃娃态的目标（`Character.IsRagdolled == true`）执行 `SetStun(seconds, allowStunDecrease: false, isNetworkMessage: true)`，覆盖 `deep_blockbyragdoll` 对眩晕的屏蔽（主动卧倒或短眩晕目标被强制眩晕至该秒数；已有更长眩晕不会被缩短），但不影响 `deep_blockbyragdoll` 对闪光的屏蔽。
  - `deep_flashseconds` > 0：**纯客户端屏幕贴图**，不走 affliction——本地受控角色在范围内时 `Screen.ColorFade(白, 透明, 秒数)` 全屏白屏渐隐（与原版 `screenColor` 属性同一机制 `GUI.ScreenOverlayColor`）。不受任何抗性、`MaxVitality` 缩放与 `blind_hard` 的 10 强度上限影响，配几秒亮几秒；仅影响本地玩家视角，不含任何游戏状态。
  - `deep_blockbyragdoll="true"`：爆炸发生时已经处于布娃娃状态的生物（`Character.IsRagdolled == true`）跳过本地闪光；未配置 `deep_ragdollseconds_ragdolled`（或 ≤0）时同样跳过强制眩晕；原版爆炸自身的 `stun`/`screenColor` 不受本模块影响。
- **实现**：`SharedProject/SharedSource/StunGrenadeRagdoll/`（`StunGrenadeRagdollRules` 按 `UintIdentifier` 建表，`Warm()` 挂 `OnContentLoaded` + `RoundStarted`；`StunGrenadeRagdollPatch` postfix 挂 `Explosion.Explode(Vector2, Entity, Character)`，`#if SERVER || !GameMain.IsMultiplayer` 权威端门控，客户端经原版 health 同步拿结果）。
- **失败策略**：非法值（非数字 / 负数 / 非有限 / 非法布尔值）→ `DebugConsole.ThrowError` 并按 0 或 `false` 处理（该维度不生效，不影响爆炸本体）；规则缓存缺失 = 原版爆炸行为。
- **有意保留**：判定用角色 `WorldPosition` 圆形范围（不做原版的逐肢体距离/掩体衰减）；布娃娃与原版 `<Affliction stun>` 叠加（取更大值，不互相覆盖）；未标属性的爆炸完全不受影响。
- **验收记录（2026-12-17）**：六端 Release 0 error；专服启动 `[Deep-Diving-Armory] 34 module(s) enabled.`（原 33 + `StunGrenadeRagdoll`），`list_harmony_patches`（target=server）见 `Explosion.Explode` 上 DDA postfix；`deepmods` 捕获 `[StunGrenadeRagdoll] 1 explosion(s) marked for ragdoll + flash: deep_stun_grenade`。游戏内爆炸实测（布娃娃倒地、闪光遮罩消退）由用户在图形客户端完成（MCP 回合内写工具失效，无法自动化端到端）。

## 31. TalentsTeam1：卧倒抗性与最终防线死亡触发（C# 直算，无新增 XML 属性）

- **模块**：`SharedProject/SharedSource/TalentsTeam1/TalentsTeam1Patch.cs`，`Plugin.cs` 以 `ModuleMonitor.Install("TalentsTeam1", ...)` 注册；本模块不依赖 `CharacterTalent`，不需要 XML 属性或规则缓存。
- **卧倒**：`CharacterHealth.GetResistance(AfflictionPrefab, LimbType)` postfix。Team1 存活、未移除且 `IsRagdolled` 的角色对 `Shrapnel_residue` 与 `explosiondamage` 直接获得 0.9 抗性（原结果不足 0.9 时抬高，不低于已有值）；原 `deep_lie_down_stun` 的眩晕抗性按设计未移植。
- **最终防线（2026-12-21 直连合约状态 + 10s 提示重开）**：`Quests/contracts.xml` 中 `no_dealth` 已移除 `event` 属性；`Missions/deep_contract_event.xml` 的 `deep_contract_no_dealth` 2s 轮询事件、`Afflictions/afflictions.xml` 的 `deep_contract_no_dealth_detect` 空状态与 `Talents/talents_all.xml` 遗留注释块已停用/清理。`Character.Kill` prefix + finalizer（仅权威端：服务端/单人）直接检查 `ContractRuntime.IsContractActive("no_dealth")`、非 `Disconnected`、本回合未触发（`lastStandTriggered`）且死者为 `Team1` 非宠物且 `Info != null` 的友军船员（宠物与 `FriendlyNPC` 不算）。触发时不再杀死队友，而是调用共享方法 `ContractRuntime.BroadcastRoundAlert` 向全体玩家广播阵亡队友姓名与 10 秒倒计时提示（多人服务端发送 `ChatMessageType.ServerMessageBoxInGame` 与 `ChatMessageType.Server`；单人客户端显示 `GUI.AddMessage` 红色横幅并写入聊天记录），并在 `TalentsTeam1Patch.Update` 倒计时 10 秒结束后调用共享方法 `ContractRuntime.RestartCurrentRound()` 直接重开巡回（单人战役 `LoadPreviousSave()`；多人战役 `EndGame(wasSaved: false)` → `MultiPlayerCampaign.LoadCampaign(dataPath, null)` → `LoadInitialLevel()`）。
- **闪电战（2026-12-21 直连合约状态 + 时钟 HUD + 10s 加时）**：`Quests/contracts.xml` 中 `blitzkrieg` 已移除 `event` 属性；`Missions/deep_contract_event.xml` 的 `deep_contract_blitzkrieg` 2s 轮询事件、`Afflictions/afflictions.xml` 的 `deep_contract_blitzkrieg_detect` 与 `Talents/talents_all.xml` 遗留注释块已停用/清理。锁定合约时权威端在 `ContractState.BlitzkriegDeadline`（快照属性 `bt`）写入 `GameSession.RoundDuration + 720f`；利用原版已同步的 `GameSession.RoundDuration` 驱动，中途加入客户端零额外网络包即可显示准确剩余时间。客户端 `BlitzkriegClockHud` 贴在原版 `TopLeftButtonGroup` 最右侧按钮（「信息标签 Tab」）右侧绘制矢量时钟与 `MM:SS` 倒计时，颜色按剩余比例从绿 → 黄 → 橙 → 红过渡；归零后进入 10 秒加时阶段（写入聊天栏提示并显示屏幕上方脉冲红 `dda.contract.blitzkrieg.ot_banner` 横幅，不弹红色滚动 `GUI.AddMessage` / `ServerMessageBoxInGame`），10 秒到期且未处于 `RoundEnding` / `LevelTransition` 时权威端调用 `ContractRuntime.RestartCurrentRound()` 重开当前巡回。
- **严正以待 / 不痛不痒（2026-12-21 `ContractCrewEffects` C# 直算）**：新增 `SharedProject/SharedSource/QuestSystem/ContractCrewEffects.cs`（`Plugin.cs` 以 `ModuleMonitor.Install("ContractCrewEffects", ...)` 注册），`Quests/contracts.xml` 中 `ready_or_not` 与 `neither_painful_nor_itching` 已移除 `event` 属性；对应 2s `ScriptedEvent` 轮询事件、占位 `Affliction` 与 `Talents/talents_all.xml` 遗留注释块已停用/清理。模块在 `ContractRuntime` 的 `StartRound` / `ClearRound` / `Handle(Confirm)` / `Receive` 刷新布尔缓存，热路径直接挂原版 `CharacterHealth.GetStatValue`、`CharacterHealth.HasFlag`、`CharacterHealth.GetResistance`（`Priority.High`，确保 `ResistanceLimit` 上限穿透仍生效），跳过非 `Team1`、宠物、`Info == null` 与携带 `deep_contract_resistance_reinforce` 的角色：`ready_or_not` 施加 `MaximumHealthMultiplier +0.2`、`MovementSpeed +0.3`、`AbilityFlags.MustWalk`；`neither_painful_nor_itching` 施加 `MaximumHealthMultiplier +0.2`、`MedicalItemApplyingMultiplier -0.9`、`bleeding`（identifier/type）抗性抬至 `1.0`。双端共享 `ContractState`，零额外网络包、零轮询、零状态泄漏。
- **身强体壮及全部 12 条猎潮行动敌人合约（2026-12-21 `ContractEnemyEffects` C# 直算）**：新增 `SharedProject/SharedSource/QuestSystem/ContractEnemyEffects.cs`（`Plugin.cs` 以 `ModuleMonitor.Install("ContractEnemyEffects", ...)` 注册并挂 `Update`/`Dispose`），`Quests/contracts.xml` 中全部 12 条敌人合约（`never_ending_battle`、`deep_diving_marksman`、`narrow_escape`、`surrender_without_fight`、`the_bravest`、`demolition_expert`、`strongbody`、`raid_command`、`precision_shooting`、`exquisite_armor`、`weapon_modification`、`harsh_training`）已移除 `event` 属性；对应 2s `ScriptedEvent` 轮询事件（含死事件 `deep_contract_ghosts_of_war`）、全部 `deep_contract_*_detect` / `deep_contract_narrow_escape_effect` / `deep_contract_the_bravest_detect_*` / `deep_contract_surrender_without_fight_*` 占位状态，以及 `Talents/talent_common_enemy.xml`、`Talents/talent_elite_enemy.xml` 中的对应轮询与倒地 8 倍伤害块已全部停用/清理。目标统一按 `Character.JobIdentifier` 匹配 `deep_securityofficer_enemy` / `deep_medicaldoctor_enemy`：
  - `CharacterHealth.GetStatValue`：`strongbody`（`MaximumHealthMultiplier +0.6`）、`raid_command`（`MovementSpeed +0.3`）、`precision_shooting`（`RangedSpreadReduction +0.4`）、`weapon_modification`（`RangedAttackMultiplier +0.2`、`RangedAttackSpeed +0.2`）、`demolition_expert`（`ExplosionDamageMultiplier +0.5`、`ExplosionRadiusMultiplier +0.2`）、`the_bravest`（`Vitality > MaxVitality * 0.5f` 时 `AttackMultiplier +0.3`）。
  - `CharacterHealth.HasFlag`：`never_ending_battle` 授予 `AbilityFlags.AlwaysStayConscious`；`Character.GetAbilityResistance`：未开启 `never_ending_battle` 时深潜敌人 `Vitality <= 0f` 对 `damage`/`Shrapnel_residue` 易伤 `*8`（无轮询）。
  - `CharacterHealth.GetResistance`（`Priority.High`，按 `delta * character.GetAbilityResistance(...)` 与原版抗性公式精确等价）：`never_ending_battle`（`bleeding +2.0`）、`the_bravest`（`Vitality <= MaxVitality * 0.5f` 时 `damage`/`deep_gunwound +0.3`）、`exquisite_armor`（`deep_bullet_injury` / `deep_bullet_injury_arm` / `deep_bullet_injury_groin +0.5`）、`narrow_escape` 触发后 1s 骨折免疫（`fractures +10.0`）。
  - `CharacterHealth.ApplyDamage` prefix（只读 `affliction.Source`，不消费窗口令牌）：`deep_diving_marksman` 对 `gunshotwound` `*0.7`、对 `deep_headshot_deadly` / `deep_headshot_deadly_irresistible` `*6.0`（等价原 XML `addedmultiplier="-0.3"` 与 `"5"`）。
  - `Throwable.Update` prefix + finalizer：`demolition_expert` 期间临时将深潜敌人投掷物的 `ThrowForce` `*1.5` 并于 `finalizer` 恢复。
  - `CharacterHealth.RecalculateVitality` postfix + 事件驱动池化 `Update`（按 `Character` 实例跟踪，不存可复用实体 ID）：`narrow_escape` 触发后 8s 且存活、`Vitality < 50f` 时直接调用 7 次 `ReduceAfflictionOnAllLimbs` 并授予 1s 骨折免疫。
  - `surrender_without_fight`（`TalentsTeam1Patch`）与 `harsh_training`（`NoInjuryShakingPatch`）直接读取 `ContractEnemyEffects` 缓存开关与 `IsDeepEnemy`。

## 32. `<DeepContractTerminal>`（深潜合约终端宿主组件）

- **作用元素**：`<Item>` 子元素（统一用于 `electricity/balance_relaycomponent.xml` 中的 `deep_contract_terminal_contract`）。
- **宿主类**：`DeepDivingArmory.Quests.DeepContractTerminal : ItemComponent`（于 `Plugin.Init()` 注册）。
- **属性**：沿用原版 `ItemComponent` 属性 `selectkey`（默认 `Use`，即 `E` 键）、`pickkey`（默认 `Use` 且 `canbepicked="false"`）、`canbeselected`（默认 `true`）与 `msg`（默认 `itemmsginteractcontract`），无额外自定义属性。
- **语义**：取代旧版 30 格 `<ItemContainer>` 终端；客户端玩家按 `E` 交互时调用 `ContractRuntime.OpenForTerminal(item)` 打开深潜合约弹窗（统一终端 `terminal` 属性绑定于 `<Contracts>` 根节点时默认打开「全部」页签；若 `<Group>` 单独指定 `terminal` 则优先定位对应分组），返回 `false` 避免进入原版选中物品状态。
- **规则文件**：`Quests/contracts.xml`（`<Contracts>` / `<Groups>` / `<Tiers>` / `<Contract>` / `<Variant>`）。

## 33. 合约装备禁用分类：`deep_contracttags` 与 `<Contract banTags/exemptTags/containerScope>`

- **实现模块**：`SharedProject/SharedSource/QuestSystem/ContractRestrictions.cs`（`Plugin.Init` 经 `ModuleMonitor.Install("ContractRestrictions", ...)` 注册；`OnContentLoaded` 与 `RoundStarted` 双时机 `Warm()`；`ClearRound` / `Dispose` 清理状态与缓存）。
- **物品属性**：`<Item ... deep_contracttags="tag1,tag2" />`（大小写不敏感，逗号分隔；取代旧版 10 条禁用/限用类合约的 `<ScriptedEvent>` 轮询、10 个占位 `Affliction` 与物品 XML 中 251 段 `<StatusEffect><dropitem /></StatusEffect>`）。
- **当前分类标签**（2026-12-20，本体 133 + 支持者包 24 个 XML 文件）：
  - `sniper`（21+5）、`shotgun`（10+1，含下挂霰弹）、`machinegun`（7+4）、`gl`（7+1，含下挂榴弹）、`explosive`（22）、`launcher`（3+1）、`rifle`（44+11）、`smg`（12）、`pistol`（15）、`wwt_allow`（16：13 把钢制狙击枪 + 3 把钢制手枪）、`wwt_ban`（0+1：支持者包 `deep_wuchuan`）、`sight_mid`（3：1.3x/2x/2.5x）、`sight_high`（3：3x/8x/热成像 6x）、`travel_light_ban`（18：全部躯干金属板 3–10 级与全部 >8 级插板，补齐旧版漏标的 4 块 >8 级板）。
- **`Quests/contracts.xml` 的 `<Contract>` 属性**：
  - `event`：现为可选；纯禁用类合约省略 `event` 不再触发 `ScriptedEvent`。
  - `banTags`：逗号分隔，物品命中任意标签即被禁。
  - `exemptTags`：逗号分隔，物品命中任意标签时豁免该条禁用（如 `wwt` 豁免 `wwt_allow`）。
  - `containerScope`：`none`（默认，仅禁装备到非 `Any` 槽位）/ `weapon`（额外禁装入带 `RangedWeapon`、`SwitchableRangedWeapon` 等 `*RangedWeapon` 组件的枪械容器）/ `armor`（额外禁装入带 `deep_rig` 标签、`subcategory="deep_armor"` 或 `<Containable tags="...deep_plate...">` 的护甲/胸挂/插板服装容器，兼容支持者包 `deep_heyuanmu_suit`）。
- **行为与性能**：
  - 允许玩家拾取违禁物品并存放在 `InvSlotType.Any` 物品栏及普通背包中；仅拦截玩家队伍（`IsOnPlayerTeam`）将违禁物品装备到手槽/穿戴槽（`CharacterInventory.CanBePutInSlot` Prefix），以及往**已处于装备槽且本身未被禁用**的武器/护甲容器内手动装入违禁配件/插板（`ItemContainer.CanBeContained` Prefix），方便回收敌人带配件的满配装备而不额外占背包格子。客户端 1.25s 节流提示 `dda.contract.ui.blocked_equip` 仅在玩家真实尝试放置/装备时触发（经 `#if CLIENT` 作用域追踪 `CharacterInventory.TryPutItem` 与 `Inventory.TryPutItem` 的 `user == Character.Controlled` 调用，以及装备时自动卸下违禁配件的 `StripBannedAttachments`），鼠标拖拽/悬停预览不提示。
  - 当玩家尝试装备本身未被禁用、但内部带有违禁配件/插板的武器或深潜防弹衣时（`CharacterInventory.PutItem` Postfix，仅权威端执行并同步网络事件），会在装备瞬间自动将内部受影响的配件/插板优先退回 `Any` 槽位（背包满则掉落脚下）；锁定合约瞬间（权威端 `EnforceOnPlayerTeam`）同理只检查已处于非 `Any` 装备槽位的物品——被禁用的宿主保留内部配件不拆卸，未禁用的已装备宿主才卸下违禁配件，物品栏/背包/储物柜/地上/敌人身上的装备完全不动。
  - 热路径用 `uint -> ulong` 位掩码表预解析（零 `Item.Tags` 分配、无激活禁用合约时一次整数判零短路）；支持最多 64 个 distinct tag。
  - `no_high_penetration` 继续由既有 `ContractNoHighPenetration` 插件阻止 ≥0.9 穿伤害（仅将其激活检测源从 `deep_contract_no_high_penetration_detect` 切换为 `ContractRuntime.IsContractActive("no_high_penetration") && attacker.IsOnPlayerTeam`，未改动伤害计算/穿透拦截逻辑）。

## 34. 敌人四职业分级（普通 / 精英）、`<Job>` XML 档案与 `<DeepConditional deep_enemytier>`

- **背景（2026-12-21）**：`Talents/talents_all.xml`（`deep_talent_all`）、`Talents/talent_common_enemy.xml`（`deep_talent_common_enemy`）、`Talents/talent_elite_enemy.xml`（`deep_talent_elite_enemy`）已彻底删除；随后将 `EnemyTalentsPatch` 中硬编码的职业列表、属性数值、免疫、四肢枪伤倍率、倒地与动态抗性曲线全部迁入 `NPC/deep_jobs.xml`，实现免重编 DLL 调参。
- **四职业划分（`NPC/deep_jobs.xml`，单源真相，无需在 `<npc>` 上重复标属性）**：
  - 普通敌人：`deep_securityofficer_enemy`、`deep_medicaldoctor_enemy`（`deep_enemytier="common"`）
  - 精英敌人：`deep_securityofficer_enemy_elite`、`deep_medicaldoctor_enemy_elite`（`deep_enemytier="elite"`）
- **实现**：`SharedProject/SharedSource/TalentsEnemy/EnemyJobProfileRules.cs` 在 `OnContentLoaded()` 与 `RoundStarted()` 扫描 `JobPrefab.Prefabs`，预解析并按 `JobPrefab.UintIdentifier` 提供 O(1) 查表；`EnemyTalentsPatch.cs` 统一提供 `IsCommon` / `IsElite` / `IsAnyDeepEnemy` / `IgnoreNoFriendlyFire`，供 `ContractEnemyEffects`、`AdjustEquipmentStat`、`LimbDamageMultiplier`、`NoFriendlyDamageRules`、`MissionEnemyRadar`、`RecyclerServer` 复用（不再各自硬编码职业名单）。原版 `JobPrefab` 静默忽略未知 `<Deep*>` 子元素，无需注册宿主组件。
- **`<Job>` 属性**：

| 属性名 | 取值 | 缺省 | 语义 |
|---|---|---|---|
| `deep_enemytier` | `common` / `elite` / `none` | `none` | 声明深潜敌人分级；非 `none` 自动纳入雷达追踪、回收站识别、合约目标与 `<DeepConditional deep_enemytier>` |
| `deep_monsterattackbonus` | 有限浮点 | `0` | 攻击同阵营非人类非宠物怪物时叠加至 `StatTypes.TeamAttackMultiplier`（当前四职业均 `1`） |
| `deep_upperlimb_gunshot_mult` | 正有限浮点 | `1` | 命中上肢（双臂/前臂/手）时的 `gunshotwound` 倍率（当前四职业均 `0.5`） |
| `deep_lowerlimb_gunshot_mult` | 正有限浮点 | `1` | 命中下肢（腰/大腿/小腿/脚）时的 `gunshotwound` 倍率（当前四职业均 `0.3`） |
| `deep_suppressstun` | `true` / `false` | `false` | `true` 时对非友军目标清除 `stun` / `incrementalstun` / `progressivestun`（当前四职业均 `true`） |
| `deep_ignorenofriendlyfire` | `true` / `false` | `false` | `true` 时忽略武器内 `deep_friendlydamagemultiplier` 友伤芯片（当前四职业均 `true`） |

- **`<Job>` 子元素**：
  - `<DeepAbilityModify>`（仿原版 Talent 语法，免编译自由扩展任意属性与抗性）：
    - `<DeepCharacterAbilityModifyStat stattype="RangedSpreadReduction" value="10" />`：解析任意原版 `StatTypes` 枚举（大小写不敏感），加算至 `CharacterHealth.GetStatValue`（以活跃枚举布尔掩码快速短路）。
    - `<DeepCharacterAbilityModifyResistance resistanceid="alieninfection" multiplier="0" />`：与原版 `Character.GetAbilityResistance` 一致，对匹配 `Identifier` 或 `AfflictionType` 的伤病乘算 `multiplier`（`0` 即完全免疫；`0.5` 减半；`1.5` 易伤）。
  - `<DeepDownedResistance afflictions="damage,Shrapnel_residue" delta="-1.0" />`：角色 `Vitality <= 0` 时对列出的伤病（匹配 `Identifier` 或 `AfflictionType`）叠加抗性偏移（可出现多条；当前四职业均已配置）。
  - `<DeepNearbyResistance range="2000" cacheinterval="0.9">`：内含 `<DeepAffliction id="damage" matchtype="true" tiers="2:0.2, 3:0.4, 4:0.6, 5:0.7" />`（每条伤病一行，`tiers` 为逗号分隔的 `人数:抗性增量`）；仅在对应伤病触发 `GetResistance` 查询时懒计算同潜艇存活非友军数（达最高人数提前终止扫图），按 `cacheinterval` 秒缓存于 `ConditionalWeakTable`（`ClearRound`/`Dispose` 清空）。`matchtype` 缺省 `false`（仅匹配 `Identifier`），`true` 时同时匹配 `AfflictionType`。
- **`<DeepConditional enemytier="common|elite" />`**：`AdjustEquipmentStat` 支持 `EffectConditionKind.DeepEnemyTier`（复用 `EnemyTalentsPatch.IsCommon/IsElite`），取代 `SupporterPack/Weapon/melee/wuchuan.xml` 的 `hastalent="deep_talent_elite_enemy"`。

## 35. NPC 专属能力档案：`<DeepNpcAbility>` 与 `NPC/deep_npc_abilities.xml`（全派系 + 支持者包）

实现模块：`SharedProject/SharedSource/TalentsEnemy/`（`EnemyNpcAbilityRules.cs`、`EnemyNpcAbilityPatch.cs`），注册名 `EnemyNpcAbilities`。按内容包目录自动读取 `NPC/deep_npc_abilities.xml`（无需在 `filelist.xml` 注册）。

- **预设与内联写法（所有块内属性均无 `deep_` 前缀）**：
  - `NPC/deep_npc_abilities.xml` 根元素 `<DeepNpcAbilityPresets>` 下声明 `<Preset name="..." extends="parent1,parent2">`（支持多父模板继承与环检测）。
  - `<npc>` 下写 `<DeepNpcAbility preset="coalition_soldier" />`（支持逗号分隔多 preset，亦可在元素内直接内联子元素追加/覆盖）。
- **支持的子元素**：
  - `<Stat type="StatTypes" value="float" />`：加算至 `CharacterHealth.GetStatValue`（以活跃枚举布尔掩码快速短路）。
  - `<Flag name="AbilityFlags" />`：`CharacterHealth.HasFlag` 直接置 `true`。
  - `<Resistance id="identifier" multiplier="float" />`：`Character.GetAbilityResistance` 乘算（匹配 `Identifier` 或 `AfflictionType`，`0` 立即置零短路）。
  - `<NearbyEnemy distance="800" count="1" cacheinterval="0.9">`：仅在内部属性/抗性被查询时懒计算同潜艇存活非友军数，按 `(Character, distanceSq)` 缓存于 `ConditionalWeakTable`（最多 4 槽位，`ClearRound`/`Dispose` 清空）；内可放 `<Stat>` / `<Flag>` / `<Resistance>`。
  - `<AttackBonus addeddamagemultiplier="0.2" weapontype="handheldranged" excludeturret="false" targetfullhealth="false" distance="1000" count="1" cacheinterval="0.9" />`：在 `Character.ApplyAttack` Prefix 缩放 `Attack.DamageMultiplier` 并在 `finalizer` 精确还原原值与 `initialDamageMultiplier`。
  - `<SpawnAffliction id="deep_pigca_team_equipment_invisible" strength="3.2" />`：在 `HumanPrefab.GiveItems` Postfix 仅出生施加一次（零轮询）。
  - `<AllyAura id="deep_talent_grizzlies_political_commissar_alive" amount="10" interval="1.0" allowself="true" />`：仅追踪存活持有者小集合，空集合时 `Update` 零开销。
  - `<OnDeathAllyAffliction id="deep_revengesquad_grizzlies_nightmare" amount="180" />`：挂 `Character.Kill` `Prefix + Finalizer` 存活→死亡跃迁，严格触发一次给同阵营存活队友施加 buff。
  - `<HideWornItems alpha="0" keepinner="true">`：在双端（含联机客户端）的 `HumanPrefab.GiveItems`、`OnRoundStarted`、`CharacterInventory.PutItem` 时将非 `Any`/手部/`Card`/`HealthInterface` 的已穿戴物品 `Item.SpriteColor.A` 设为 `alpha`（`keepinner="true"` 默认跳过 `InnerClothes`）；子元素 `<Keep id="..." />` 强制保持可见（如双槽连体服 `deep_heyuanmu_suit`），`<Override id="..." alpha="50" />` 覆盖指定物品透明度（优先于 `keepinner`，如 `deep_koishi_suit`）；物品移至非穿戴槽或经 `RemoveItem` 离开背包时自动还原原始 `Alpha`（防玩家拾取隐身战利品）。
- **迁移状态（2026-12-21）**：已完成主包全部 6 派系（联盟 / 幽灵 / 灰熊 / 猪猫 / 海盗 / 分离主义，含 `missionnpc.xml` 中 `deep_pigcat_easy`/`deep_pigcat_medium`）及支持者包 `SupporterPack/NPC/Pigcat/{Pigcat1,Pigcat2}.xml`（65 个 NPC）全量迁移，共计 **65 个 Preset**。已删除 `Talents/{Coalition,Ghost,Grizzlies,PigCat,Pirate,Separatists}Talent/` 全部 18 份 XML 及 `filelist.xml` 注册（保留 `Talents/talents.xml`、`Talents/talent_item.xml`、`Talents/DeepTalenttrees.xml` 供先辈/合约房 NPC 使用）。

## 36. 交战区剩余敌人雷达：`deep_enable_enemyRadar` / `deep_exclude_enemyRadar`

实现模块：`ClientProject/ClientSource/MissionEnemyRadar/MissionEnemyRadar.cs`（纯客户端，单机与多人通用，零网络消息）。

| 属性名 | 作用元素 | 取值 | 缺省 | 失败策略 | 语义 |
|---|---|---|---|---|---|
| `deep_enable_enemyRadar` | 任意任务定义元素（如 `<OutpostDestroyMission>`） | `true` / `false` | `false` | 非法值报错并忽略 | `true` = 本回合检测到该任务即常驻启用剩余敌人雷达（直至回合结束或切换 `GameSession`）；存活的非排除深潜敌人数在 `1..2` 时在屏幕中心绘制方位箭头与距离 |
| `deep_exclude_enemyRadar` | `<npc>` 定义元素 | `true` / `false` | `false` | 非法值报错并忽略 | `true` = 该 NPC 不计入雷达剩余敌人数且不被箭头标出（用于永恒追猎追猎者等额外增援） |

- **当前配置（2026-12-21）**：
  - 任务（9 个）：主包 `Missions/Missions.xml` 中 8 个 `OutpostDestroyMission` + `SupporterPack/Missions/mission_pigcat_nightmare.xml` 中 `deep_destory_pigcatteam_nightmare_first`。
  - NPC（11 个）：主包 `deep_co_hunter_elite`、`deep_ghost_hunter_elite`、`deep_grizzlies_hunter_elite`、`deep_pirate_hunter_elite`、`deep_separatist_hunter_elite` + `SupporterPack` `deep_pigcat_team_{douzi,fl,baidi,paidaxing,renhan,thesun}_hunter`。
- **热路径与卸载安全**：`OnContentLoaded()` 与 `RoundStarted()` 预热 `HashSet<uint>`（任务 `UintIdentifier`）与 `HashSet<Identifier>`（排除 NPC identifier），不持有任何 `MissionPrefab` / `HumanPrefab` 实例；`Dispose()` 调用 `ClearRules()` 清空缓存。属性名读取大小写不敏感。
- **联机客户端说明**：客户端通过 `Character.HumanPrefab.Identifier`（为空时回退 `Character.Info.HumanPrefabIds.NpcIdentifier`，原版随 `CharacterInfo` 同步）匹配排除名单，单机与多人行为一致。

