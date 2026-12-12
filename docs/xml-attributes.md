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

## 3. 属性登记表

以后新增属性先在下面登记一行，再补一节详细说明。

| 属性 | 作用元素 | 取值 | 语义 | 实现模块 |
|---|---|---|---|---|
| `onlyaffectcharacter` | affliction 定义元素 | species 逗号列表 / `*` / `any` / `all` | 限制 affliction 能作用于哪些 species | `AfflictionRestriction` |
| `onlyaffectlimbs` | affliction 定义元素 | `LimbType` 逗号列表 / `*` / `any` / `all` | 限制 affliction 能作用于哪些肢体；`None` = 允许全身 | `AfflictionRestriction` |
