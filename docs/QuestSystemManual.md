# 深潜武装（DDA）NPC 任务系统编写说明书

本文面向任务策划与内容编排人员，说明如何在不改一行代码的前提下，快速新增、编排、本地化并验证 NPC 委托与任务链。

---

## 1. 目录结构与文件分工

所有任务配置与文本位于以下位置（均相对模组根目录）：

| 路径 | 作用 | 说明 |
| --- | --- | --- |
| `Quests/npcs.xml` | 发布者定义 | 必填；定义全部可接发任务的 NPC 及其立绘、颜色、默认阵营 |
| `Quests/quests.xml` / `Quests/quests_*.xml` | 任务定义 | 自动扫描加载；可按阵营、章节或 NPC 拆成多个 `quests_*.xml` |
| `text/ChineseQuests.xml` | 简体中文文本 | 存放发布者信息、任务标题、正文、引用、目标文案 |
| `text/EnglishQuests.xml` | 英文文本 | 与中文文件保持完全一致的 Key 集合 |
| `Quests/quest-tab.png` | TAB 侧栏按钮图标 | 固定 `65×65`，无需每加任务修改 |

### 多文件加载规则
- 插件启动时会自动加载 `Quests/` 目录下所有命名为 `quests.xml` 或 `quests_*.xml` 的文件（不区分大小写，按文件名排序）。
- 其他文件名（例如 `questsOther.xml`、`backup.xml`）会被自动忽略。
- **支持跨文件互相引用**：在 `quests_a.xml` 中可以 `RequireQuest` 或 `unlock` 位于 `quests_b.xml` 中的任务。
- **全局 `Quest id` 必须唯一**：不同文件间出现同名任务 ID 会直接报错并阻止加载。

---

## 2. 快速上手：5 分钟新增一个任务

### 第一步：在 `Quests/quests_*.xml` 中写入任务节点
```xml
<Quest id="demo_supply_run" npc="peachhat" category="main" repeatable="false" allowRemoteTurnIn="true">
  <Prerequisites>
    <RequireQuest id="typhoon_dock_run" />
    <RequireTrust npc="peachhat" count="3" />
  </Prerequisites>
  <Objectives>
    <Objective id="steel" type="DeliverItem" target="steel" count="4" />
    <Objective id="pirates" type="KillTag" target="dda_pirate" count="3" />
  </Objectives>
  <Rewards marks="1200" trust="4" unlock="demo_next_step">
    <Reputation faction="coalition" amount="3" />
    <Reputation faction="separatists" amount="-2" />
    <Item id="deep_gold_bar" count="1" />
  </Rewards>
</Quest>
```

### 第二步：在 `text/ChineseQuests.xml` 与 `text/EnglishQuests.xml` 中补齐文本
```xml
<!-- ChineseQuests.xml -->
<dda.quest.demo_supply_run.title>紧急补给线</dda.quest.demo_supply_run.title>
<dda.quest.demo_supply_run.desc>帮我运四根钢材回来，顺便清理航道上的三个海盗。</dda.quest.demo_supply_run.desc>
<dda.quest.demo_supply_run.quote>“货到付款，绝不拖欠。”</dda.quest.demo_supply_run.quote>
<dda.quest.demo_supply_run.obj.steel>交付精炼钢材</dda.quest.demo_supply_run.obj.steel>
<dda.quest.demo_supply_run.obj.pirates>击溃航道海盗</dda.quest.demo_supply_run.obj.pirates>
```
> `EnglishQuests.xml` 中补齐对应的同名标签即可。

### 第三步：游戏内快速验收
进入单人战役存档，按 `F3` 打开控制台执行：
```text
dda_quest_debug on
```
按 `TAB` 切到左侧第 6 个任务图标（或按快捷键 `J`），即可直接查看文案、奖励并一键测试提交与任务链解锁。

---

## 3. 发布者配置（`Quests/npcs.xml`）

根节点为 `<Npcs>`，每个发布者对应一个 `<Npc />`：

```xml
<Npcs>
  <Npc id="sterling"
       npcIdentifier="outpostmanagercoalition"
       tags=""
       texture="%ModDir%/Missions/icon/destory.png"
       sourcerect="275,244,264,235"
       color="#79B6AA"
       faction="coalition" />
</Npcs>
```

### 字段说明

| 属性 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 发布者唯一 ID，供 `<Quest npc="..." />` 和文本键引用 |
| `npcIdentifier` | 二选一 | 对应游戏中 NPC 的 `HumanPrefab.Identifier`（精准匹配） |
| `tags` | 二选一 | 逗号分隔的 NPC 标签，匹配 `HumanPrefab.Tags`；`npcIdentifier` 与 `tags` 至少填一个 |
| `texture` | 否 | 头像贴图路径（支持 `%ModDir%/...`），留空则仅显示空头像框 |
| `sourcerect` | 否 | 裁剪区域 `x,y,width,height`；留空则使用整张贴图 |
| `color` | 否 | 主题强调色（支持 `#RRGGBB` 或 `R,G,B,A`），用于头像角标与区块高亮；留空默认青绿色 |
| `faction` | 是 | 默认阵营 ID（如 `coalition`、`separatists`、`location`），用于声望兜底与阵营标签 |

> **游戏内交互匹配机制**：当玩家与**存活、非玩家队伍**且距离 ≤ 200 的 NPC 对话或打开商店/战役界面时，系统按 `npcIdentifier` 或 `tags` 匹配发布者并自动挂载委托入口按钮。

### 当前已配置的 6 位核心发布者

| `id` | 名称 | 匹配方式 (`npcIdentifier`) | 默认阵营 (`faction`) |
| --- | --- | --- | --- |
| `peachhat` | “台风大百货” 桃帽 | `deep_mobile_city_typhoon_shop` | `location` |
| `benzene` | “枪匠” 氧化苯 | `merchantarmory` | `location` |
| `sterling` | 艾琳·斯特林上校 | `outpostmanagercoalition` | `coalition` |
| `natalia` | 政委 娜塔莉亚 | `outpostmanagerseparatists` | `separatists` |
| `harland` | 马库斯·哈兰德博士 | `merchantresearch` | `coalition` |
| `liaison` | D.D.A. 轮值对接员 | `deep_pigcat_easy` | `location` |

---

## 4. 任务配置详解（`Quests/quests_*.xml`）

根节点为 `<Quests>`，包含若干 `<Quest>`。

### 4.1 `<Quest>` 属性

| 属性 | 必填 | 可选值 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | 是 | 全局唯一字符串 | 任务 ID，不能跨文件重复 |
| `npc` | 是 | `npcs.xml` 中存在的 `id` | 任务归属发布者；**接取任务始终需要找该发布者当面办理** |
| `category` | 是 | `main` / `chain` / `repeat` / `bounty` | 仅决定 UI 分类徽章显示（主线 / 任务链 / 重复 / 悬赏），不改变逻辑行为 |
| `repeatable` | 否 | `true` / `false`（默认 `false`） | 设为 `true` 时，提交完成后不会进入“已完成”锁定态，可再次接取 |
| `allowRemoteTurnIn` | 否 | `true` / `false`（默认 `false`） | `true` 时，**材料上交**与**任务提交**可直接在 TAB 委托面板远程完成，无需回到发布者身边；`false` 时必须找发布者当面交付 |

> **注意**：`repeatable="true"` 不会自动把 `category` 变成 `repeat`，两者相互独立；例如可重复的悬赏可写 `category="bounty" repeatable="true"`。

---

### 4.2 `<Prerequisites>` 前置条件与 `unlock` 解锁机制

`<Prerequisites>` 为选填节点，包含两类条件（**全部满足**才会变为“可接”）：

```xml
<Prerequisites>
  <RequireQuest id="sp_cut_blockade" />
  <RequireQuest id="sp_frozen_staging" />
  <RequireTrust npc="natalia" count="18" />
</Prerequisites>
```

| 子节点 | 属性 | 说明 |
| --- | --- | --- |
| `<RequireQuest />` | `id`（必填） | 要求指定任务已完成至少一次；可写多个实现多线汇合 |
| `<RequireTrust />` | `npc`（选填，默认当前任务发布者）、`count`（必填，≥ 1） | 要求对应发布者的信任度 ≥ `count`；支持跨发布者信任门槛（如找 A 接任务需要 B 的信任度） |

#### 重点：`unlock` 与 `RequireQuest` 的关系
- 如果**没有任何任务**的 `Rewards/@unlock` 提到任务 B，则任务 B 只检查自己的 `<Prerequisites>`。
- 如果**有任意一个任务**的 `Rewards/@unlock` 提到了任务 B，则系统会自动将 B 视为“受锁定的后续任务”——**必须至少有一个指向 B 的前置任务完成结算后**，B 才会被加入已解锁集合，再结合 B 自己的 `<Prerequisites>` 决定是否可接。
- **推荐最佳实践**：
  - 线性任务链（A → B）：在 A 的 `<Rewards unlock="B" />` 中解锁 B，同时在 B 中写 `<RequireQuest id="A" />`（这样 UI 会明确展示“前置委托 · A”标签与“解锁后续委托 · B”卡片）。
  - 分支任务（A → B、C）：在 A 中写 `unlock="B,C"`。
  - 汇合任务（B + C → D）：在 B 和 C 中均写 `unlock="D"`，并在 D 中同时写 `<RequireQuest id="B" />` 和 `<RequireQuest id="C" />`（只有 B、C 全部完成后 D 才会变为可接）。

---

### 4.3 `<Objectives>` 任务目标

每个任务**至少需要 1 个目标**，同一任务内目标的 `id` 必须唯一。

支持两种等价写法（推荐第一种）：
```xml
<!-- 标准写法 -->
<Objective id="steel" type="DeliverItem" target="steel" count="4" />

<!-- 简写标签（标签名直接作为 type） -->
<DeliverItem id="steel" target="steel" count="4" />
```

通用属性：
- `id`（必填）：目标在当前任务内的唯一标识，用于绑定本地化文案 `dda.quest.<questId>.obj.<objId>`。
- `type`（必填）：`DeliverItem` / `KillTag` / `ReachLocation` / `Custom`（不区分大小写）。
- `target`（必填）：目标匹配值，含义取决于 `type`。
- `count`（选填，默认 `1`，范围 `1 ~ 65535`）：达成所需次数/数量。

#### 四类目标的触发与判定规则

1. **`DeliverItem`（交付物品）**
   - `target`：物品的 `ItemPrefab.Identifier`（如 `engineeringplastic`、`deep_tungsten_phy`）。
   - **库存识别范围**：每 1 秒自动统计一次，统计范围包括**主潜艇内**及**存活玩家队友身上**的匹配物品。
   - **可上交过滤条件**：物品必须**未损坏（`Condition > 0`）**且**内部容器为空**（例如装了弹药/物品的容器不会误扣）。
   - **上交方式**：任务进行中时，点击对应材料行的「上交」按钮即可扣除物品并永久计入任务进度，**支持分批上交**（扣除顺序优先当前操作角色背包，再扣主潜艇）。
   - **同物品多行**：即使同一任务中有两条 `DeliverItem` 指向相同 `target`，点击哪一行就只扣并只计入该行进度。
   - **界面显示**：面板自动读取物品图标、名称与描述（正文自动过滤括号内的游玩数值说明，保留富文本颜色；鼠标悬停在图标上可查看完整原始描述）。

2. **`KillTag`（击杀目标）**
   - `target`：匹配以下任意一项即计 +1（不区分大小写）：
     - 生物种名或种群名（`SpeciesName` / `SpeciesGroup`，如 `crawler`、`mudraptor`）；
     - 角色参数标签（`Character.Params.Tags`）；
     - 人类预设标签（`HumanPrefab.Tags`，如 `dda_pirate`、`dda_coalition`、`dda_ghost`）。
   - **触发条件**：必须由玩家阵营成员（含 AI 船员）击杀非玩家阵营目标，记录在击杀瞬间自动推进**所有处于进行中的匹配任务**。

3. **`ReachLocation`（抵达站点）**
   - `target`：匹配以下任意一项即计 +1：
     - `*`：抵达任意前哨/站点；
     - `LocationType.Identifier`：站点类型（如 `city`、`mine`、`research`、`military`、`outpost`、`deep_outpost_fight`、`deep_mobile_city_typhoon`）；
     - `Location.NameIdentifier`：特定站点名称 ID。
   - **防刷机制**：每次进入新站点仅计 1 次；只有再次出航进入航道（`LocationConnection`）后才会重置站点记录，防止在同一个前哨反复读档或进出刷进度。

4. **`Custom`（自定义事件）**
   - `target`：自定义事件标识字符串。
   - 由模组其他 C# 逻辑在权威端（单人客户端 / 多人服务端）调用 `QuestRuntime.ReportCustom(target, amount)` 时推进进度。纯 XML 编排一般不使用此类型。

---

### 4.4 `<Rewards>` 任务奖励

`<Rewards>` 为选填节点，若全无奖励可省略或写 `<Rewards />`。

```xml
<Rewards marks="2800" trust="5" unlock="sp_ghost_traces">
  <Reputation faction="separatists" amount="7" />
  <Reputation faction="coalition" amount="-5" />
  <Item id="deep_medical_kit_grizzly" count="1" />
</Rewards>
```

| 配置项 | 必填 | 范围 / 格式 | 说明 |
| --- | --- | --- | --- |
| `marks` | 否 | 整数 ≥ 0 | 战役银行马克酬金 |
| `trust` | 否 | 整数 ≥ 0 | 增加**本任务发布者**的个人信任度 |
| `unlock` | 否 | 逗号分隔的任务 ID | 提交完成后解锁后续任务，支持填多个（如 `q_a,q_b`） |
| `<Reputation faction="..." amount="..." />` | 否 | `amount` 为 `-100 ~ 100` 且非 `0` | 增减指定阵营声望；可配置多条实现正负阵营声望并存。`faction` 省略时默认取发布者阵营；同阵营多条会自动求和，净值为 `0` 自动丢弃 |
| `reputation`（旧写法） | 否 | 任意整数 | 快捷写法，等同于给发布者默认阵营加减声望；新任务建议统一用 `<Reputation />` 子节点 |
| `<Item id="..." count="..." />` | 否 | `count` 为 `1 ~ 255` | 发放实体物品到提交任务角色的背包；可配置多条 |

> **常用阵营 ID**：`coalition`（木卫二联盟）、`separatists`（木星分离派）、`location`（当前站点当地声望）。
>
> **全成全败（原子结算）保障**：提交任务时，系统会先校验所有 `<Reputation>` 阵营是否存在、所有 `<Item>` 的 `id` 是否对应合法 `ItemPrefab`。只要任意一项无效，本次提交会被整体拒绝，既不会发一半奖励，也不会吞掉已完成进度。

---

## 5. 本地化文本规范（`text/ChineseQuests.xml` & `text/EnglishQuests.xml`）

### 5.1 键名规范速查

| 用途 | Key 格式 | 是否必填 | 缺失时的行为 |
| --- | --- | --- | --- |
| 发布者名称 | `dda.quest.npc.<npcId>.name` | 必填 | 回退为 `<npcId>` |
| 发布者头衔 | `dda.quest.npc.<npcId>.role` | 必填 | 留空（但测试要求非空） |
| 发布者所属组织 | `dda.quest.npc.<npcId>.faction` | 推荐 | 留空 |
| 发布者默认地点 | `dda.quest.npc.<npcId>.location` | 推荐 | 留空 |
| 阵营显示名称 | `dda.quest.faction.<factionId>` | 选填 | 优先读此处，否则读原版 `FactionPrefab.Name` / `faction.<id>` |
| 任务标题 | `dda.quest.<questId>.title` | 必填 | 回退为 `<questId>` |
| 任务描述正文 | `dda.quest.<questId>.desc` | 必填 | 留空（但测试要求非空） |
| 任务引语/备注 | `dda.quest.<questId>.quote` | 选填 | 留空时自动隐藏左侧竖条引语框 |
| 任务专属地点标签 | `dda.quest.<questId>.location` | 选填 | 留空时自动沿用发布者的 `location` |
| 单条目标文案 | `dda.quest.<questId>.obj.<objId>` | 选填 | 留空时自动按类型生成（如 `交付[物品名]`、`击败 [target]`、`抵达 [target]`） |

### 5.2 文本编写注意事项
- **中英文 Key 必须严格对称**：自动化测试会校验 `ChineseQuests.xml` 与 `EnglishQuests.xml` 的全部标签名完全一致，且每条任务的 `title`、`desc` 与发布者的 `role` 均不可缺失。
- **富文本颜色标签**：支持原版潜渊症格式 `‖color:gui.blue‖文本‖end‖`（或 `gui.red` / `gui.yellow` / `gui.green` / `gui.orange` / `#RRGGBB`），系统会自动正确着色并按可见字数排版截断。
- **物品描述自动清洗**：任务面板中的材料行与奖励卡正文会自动隐藏物品原描述中的中英文括号说明（如 `（-20%移速）`、`（矿石精炼机中精炼）`），避免刷屏干扰阅读；玩家将鼠标悬停在物品图标或奖励卡上时，悬浮提示仍会完整展示未清洗的原始富文本描述。
- **XML 转义**：文案中若出现 `&`、`<`、`>` 请按 XML 规范转义为 `&amp;`、`&lt;`、`&gt;`。

---

## 6. 常用编排模板

### 模板 A：可重复远程悬赏（带正负阵营声望）
```xml
<Quest id="co_pirate_bounty" npc="sterling" category="bounty" repeatable="true" allowRemoteTurnIn="true">
  <Objectives>
    <Objective id="pirates" type="KillTag" target="dda_pirate" count="6" />
  </Objectives>
  <Rewards marks="950" trust="2">
    <Reputation faction="coalition" amount="3" />
    <Reputation faction="separatists" amount="-1" />
  </Rewards>
</Quest>
```

### 模板 B：多前置汇合 + 信任门槛 + 物品奖励 + 后续解锁
```xml
<Quest id="sp_ghost_traces" npc="natalia" category="chain" repeatable="false" allowRemoteTurnIn="true">
  <Prerequisites>
    <RequireQuest id="sp_cut_blockade" />
    <RequireQuest id="sp_frozen_staging" />
    <RequireTrust npc="natalia" count="18" />
  </Prerequisites>
  <Objectives>
    <Objective id="zone" type="ReachLocation" target="deep_outpost_fight" count="1" />
    <Objective id="ghosts" type="KillTag" target="dda_ghost" count="3" />
  </Objectives>
  <Rewards marks="3900" trust="6" unlock="sp_ghost_hunt">
    <Reputation faction="separatists" amount="8" />
    <Reputation faction="coalition" amount="-8" />
    <Item id="deep_plate_ceramic_7" count="1" />
  </Rewards>
</Quest>
```

---

## 7. 游戏内调试命令与验收清单

### 7.1 快捷键与控制台命令

| 入口 / 命令 | 适用范围 | 作用 |
| --- | --- | --- |
| 快捷键 `J`（可在模组设置修改） | 客户端 | 直接打开/关闭全局任务面板 |
| `dda_quest_ui` | 客户端 | 打开全局任务面板 |
| `dda_quest_npc <npcId>` | 客户端 | 预览指定发布者的当面委托界面（如 `dda_quest_npc peachhat`） |
| `dda_quest_debug on` | 单人战役 | 开启调试：全发布者信任度补至 30，所有当前可接任务直接就绪，TAB 面板可直接提交并自动就绪下一环 |
| `dda_quest_debug strict` | 单人战役 | 保留当前真实信任度，仅将满足门槛的任务设为可提交（适合验证信任度曲线） |
| `dda_quest_debug all` | 单人战役 | 强制解锁全部任务并全部设为可提交（适合快速巡检全部文案与奖励） |
| `dda_quest_debug trust <数值>` | 单人战役 | 将全部发布者信任度设为指定值（默认 30） |
| `dda_quest_debug reset` | 单人战役 | 清空当前存档的全部任务进度与信任度并关闭调试模式 |
| `dda_quest_debug off` | 单人战役 | 关闭调试模式，恢复正常当面交付与进度限制 |
| `dda_quest_complete_all` | 单人战役 / 多人服务端与有权限客户端 | 立即完成所有已接取的任务并发放奖励（解锁后续任务与 NPC）；无可用存活玩家或结算失败时退化为拉满目标设为可提交 |

### 7.2 上架前自查清单
1. **XML 合法性与跨文件引用**：确认没有拼错 `npc`、`RequireQuest`、`unlock` 或重复的 `Quest id`（否则启动时控制台会输出 `[DDA] Quest rules: ...`）。
2. **中英文文本对齐**：确认 `ChineseQuests.xml` 与 `EnglishQuests.xml` 键名数量与拼写完全一致。
3. **物品与阵营 ID 有效**：确认所有 `DeliverItem/@target`、`Rewards/Item/@id` 都能在游戏内刷出，所有 `Reputation/@faction` 都是有效阵营且 `amount` 在 `-100 ~ 100` 且不为 `0`。
4. **可达性检查**：检查是否存在死锁（例如 A 需要完成 B，同时 B 的 `unlock` 又挂在 A 下；或某个信任门槛高于前置任务累计能提供的总信任度且没有可重复任务补信任度）。
5. **运行自动化检查**（可选，需已安装 .NET 8）：
   ```bash
   dotnet run --project .UnitTests/CSharp/QuestSystemUI/QuestSystemUI.csproj -c Release
   ```
   > 注意：若新增了任务数量，如遇到旧单元测试对总任务数或单 NPC 任务数的固定断言，同步更新 `.UnitTests/CSharp/QuestSystemUI/` 中的预期数量即可。

---

## 8. 常见问题排查

| 现象 | 常见原因 | 解决方法 |
| --- | --- | --- |
| 进游戏后任务列表为空，控制台报 `[DDA] Quest rules: ...` | XML 语法错误、引用了不存在的任务/NPC ID、重复任务 ID、声望为 `0` 或越界 | 按控制台报错提示的文件名与任务 ID 修正对应 XML |
| 满足了 `<RequireQuest>` 但任务仍显示「未解锁」 | 另有某个任务的 `unlock` 指向了它，但那个任务尚未提交；或 `<RequireTrust>` 未达标 | 检查谁的 `unlock` 指向了该任务，以及对应发布者的信任度 |
| 材料在潜艇里却提示「暂无可上交材料」 | 物品耐久为 `0`、物品内部装了其他东西（如弹匣/药剂），或物品掉落在站内而非主潜艇/玩家队友身上 | 拿回主潜艇或玩家背包并清空物品内部容器 |
| 点「提交」提示操作未完成 | 奖励中存在无效的物品 `id` 或未知阵营 `faction`，或者 `allowRemoteTurnIn="false"` 但人不在发布者身旁 | 核对物品/阵营 ID，或前往发布者面前提交 |
| 面板上直接显示 `dda.quest.xxx.title` | 文本文件中缺少该 Key，或 `filelist.xml` 未注册文本文件 | 在 `ChineseQuests.xml` 和 `EnglishQuests.xml` 中补齐该 Key |

---

## 9. 附录：模组常用 ID 与现行编排速查表

> 以下所有 ID 均直接核对自本模组 XML 资源与现有任务配置，可直接复制使用。

### 9.1 现有任务文件分卷与命名约定

当前已拆分为 5 个任务文件（共 48 个任务），新增任务建议沿用对应文件与 ID 前缀，避免命名冲突：

| 文件 | 归属发布者 (`npc`) | 建议任务 ID 前缀 | 当前规模 |
| --- | --- | --- | --- |
| `Quests/quests_typhoon.xml` | `peachhat`（桃帽）、`benzene`（氧化苯） | `typhoon_*` / `gunsmith_*` | 17 |
| `Quests/quests_coalition.xml` | `sterling`（斯特林上校） | `co_*` | 9 |
| `Quests/quests_separatists.xml` | `natalia`（政委娜塔莉亚） | `sp_*` | 8 |
| `Quests/quests_research.xml` | `harland`（哈兰德博士） | `res_*` | 7 |
| `Quests/quests_dda.xml` | `liaison`（D.D.A. 对接员） | `dda_*` | 7 |

---

### 9.2 `KillTag` 常用目标速查表

#### A. 本模组敌对人类阵营标签（推荐精准清剿）

| `target` | 覆盖范围 | 备注 |
| --- | --- | --- |
| `dda_pirate` | 海盗武装人员（新兵 / 士兵 / 侦察 / 重装 / 精英 / 首领，共 13 种） | 常规海盗清剿 |
| `dda_coalition` | 木卫二联盟敌对作战单位（共 15 种） | 适合分离派任务线 |
| `dda_separatist` | 木星分离派敌对作战单位（共 22 种） | 适合联盟任务线 |
| `dda_ghost` | 联盟 GHOST 特勤队（先锋 / 狙击 / 特战，共 9 种） | 高难后期任务 |
| `dda_grizzlies` | 灰熊重装小队（重甲 / 政委 / 机枪堡垒，共 13 种） | 高难后期任务 |
| `HideInThermalGoggles` | 带热成像隐匿特性的高阶精锐单位（共 64 种，跨阵营） | 适合反隐匿/情报任务 |
| `bandit` | 几乎全部敌对武装人类（142 种，同时涵盖原版与模组海盗/敌对派系） | 泛用型击杀悬赏 |
| `huskcultist` | 画皮教徒（教徒 / 狂热分子 / 教徒首领） | 教派清剿 |

#### B. 原版常用怪物种名 / 种群（`SpeciesName` / `SpeciesGroup`）

| `target` | 对应目标 | 备注 |
| --- | --- | --- |
| `crawler` | 爬行者（含变种族群） | 前期海域常见 |
| `mudraptor` | 泥偶迅猛龙 | 浅层至中层常见 |
| `spineling` | 棘刺怪 | 远程生物 |
| `thresher` / `tigerthresher` / `bonethresher` | 虎尾鲨 / 骨尾鲨 | 中后期常见 |
| `hammerhead` | 锤头鲨 | 中型深海生物 |
| `moloch` | 摩洛克 | 大型装甲生物 |
| `husk` | 画皮感染体 | 含原版画皮目标 |
| `endworm` / `charybdis` / `latcher` | 深渊巨兽（终末蠕虫 / 卡律布狄斯 / 钩爪兽） | 终局深渊悬赏 |

---

### 9.3 `ReachLocation` 常用站点类型速查表

| `target` | 对应站点 | 来源 |
| --- | --- | --- |
| `*` | 任意前哨 / 站点 | 通配符 |
| `deep_mobile_city_typhoon` | 台风级移动城市 | 本模组 (`map/LocationTypes.xml`) |
| `deep_outpost_fight` | 交战区 / 冲突前哨 | 本模组 (`map/LocationTypes.xml`) |
| `outpost` | 普通前哨站 | 原版 |
| `city` | 殖民地 / 城市 | 原版 |
| `mine` | 采矿前哨 | 原版 |
| `research` | 研究前哨 | 原版 |
| `military` | 军事前哨 | 原版 |
| `abandoned` | 废弃前哨 | 原版 |

---

### 9.4 常用物品 ID 速查表（适用于 `DeliverItem` 与 `Rewards/Item`）

#### A. 矿物与基础工业材料
| 物品 `id` | 中文名 | 物品 `id` | 中文名 |
| --- | --- | --- | --- |
| `steel` | 钢锭（原版） | `engineeringplastic` | 工程塑料 |
| `saltpeter_mineral` | 硝石 | `deep_refine_saltpeter` | 精炼硝石 |
| `sulfur_mineral` | 硫磺 | `deep_refine_sulfur` | 精炼硫磺 |
| `saltpeter_powder` | 硝石粉 | `sulfur_powder` | 硫磺粉 |
| `gun_powder` | 火药 | `gun_powder_fulgurium` | 雷能火药 |
| `deep_tungsten_ore` | 钨矿 | `deep_tungsten` | 钨 |
| `deep_tungsten_phy` | 钨刚 | `deep_gold_bar` | 金条 |
| `KEVLAR` | 凯夫拉纤维 | `deep_carbon_fiber` | 碳纤维 |
| `deep_high_hardness_ceramics` | 高硬度陶瓷 | `deep_dyneema` | 迪尼玛纤维 |

#### B. 枪械零件、枪管与设计图
| 物品 `id` | 中文名 | 物品 `id` | 中文名 |
| --- | --- | --- | --- |
| `titaniumaluminiumalloy_part` | 钛制枪械零件 | `titaniumaluminiumalloy_barrel` | 钛制枪管 |
| `physicorium_part` | 刚素枪械零件 | `physicorium_barrel` | 刚素枪管 |
| `tungsten_phy_part` | 钨刚枪械零件 | `tungsten_phy_barrel` | 钨刚枪管 |
| `mk17_peach_design` | MK17设计图 | | |

#### C. 复装弹药箱与战术投掷/电子装备
| 物品 `id` | 中文名 | 物品 `id` | 中文名 |
| --- | --- | --- | --- |
| `deep_ammobox_lead` | 铅制复装弹药箱 | `deep_ammobox_copper` | 铜制复装弹药箱 |
| `deep_ammobox_titanium` | 钛制复装弹药箱 | `deep_ammobox_depleted_uranium` | 贫铀复装弹药箱 |
| `deep_ammobox_physicorium` | 刚素制复装弹药箱 | `deep_ammobox_fulgurium_physicorium` | 雷刚复装弹药箱 |
| `deep_ammobox_tungsten_physicorium` | 钨刚复装弹药箱 | `deep_thermal_interference` | 热成像干扰器 |
| `deep_RGO` | RGO碰炸式手雷 | `deep_m18` | M18烟雾手雷 |

#### D. 医疗与战术急救用品
| 物品 `id` | 中文名 | 物品 `id` | 中文名 |
| --- | --- | --- | --- |
| `deep_medical_kit_small` | 小急救包 | `deep_medical_kit_wound` | 创伤急救包 |
| `deep_medical_kit` | IFAK单兵急救包 | `deep_medical_kit_grizzly` | '灰熊'战术急救背包 |
| `deep_medical_tourniquet` | CAT止血带 | `deep_medical_Hemostatic_agent` | DOC止血剂 |
| `deep_medical_surgical_box` | 紧急手术工具箱 | `deep_medical_ai2` | AI2急救盒 |

#### E. 护甲、防弹插板、盾牌加固板与神经芯片
| 物品 `id` | 中文名 | 物品 `id` | 中文名 |
| --- | --- | --- | --- |
| `deep_plate_carrier` | 插板载体 | `deep_tactec` | Tactec插板胸挂 |
| `deep_plate_metal_4` | 4级金属插板（铁板） | `deep_plate_metal_5` | 5级金属插板（轻质钢） |
| `deep_plate_metal_6` | 6级金属插板（45号钢） | `deep_plate_metal_7` | 7级金属插板（复合钢） |
| `deep_plate_metal_8` | 8级金属插板（刚素板） | `deep_plate_metal_10` | 10级金属插板（复合钨刚） |
| `deep_plate_ceramic_5` | 5级陶瓷插板（高纯度氧化铝） | `deep_plate_ceramic_6` | 6级陶瓷插板（碳化硅） |
| `deep_plate_ceramic_7` | 7级陶瓷插板（二硼化钛） | `deep_plate_ceramic_8` | 8级陶瓷插板（碳化硼） |
| `deep_plate_ceramic_10` | 10级陶瓷插板（刚化钨） | | |
| `deep_mobile_shield_fix_plate_steel` | 钢筋加固板 | `deep_mobile_shield_fix_plate_tit` | 钛铝合金加固板 |
| `deep_mobile_shield_fix_plate_phy` | 刚素加固板 | `deep_mobile_shield_fix_plate_tun` | 钨刚加固板 |
| `chip_friendly_fire` | "友谊护盾"基础升级 | `chip_gun_in_water` | "水中阻力优化"基础升级 |
| `chip_locate` | "定位器"基础升级 | `chip_cqb` | "CQB训练"神经调整 |
| `chip_marksman` | "神射手"神经调整 | | |

---

### 9.5 扩展新发布者时的常用 NPC 匹配参考

若后续要在 `Quests/npcs.xml` 新增发布者，可优先按下列现成 `npcIdentifier` 或 `tags` 绑定（避免与已有 6 位核心发布者重叠）：

| 类型 | 可用 `npcIdentifier` / `tags` 示例 | 说明 |
| --- | --- | --- |
| 站点主管 | `outpostmanager`（或 `tags="outpostmanager"`） | 中立前哨主管（联盟/分离主管已被 `sterling`/`natalia` 使用） |
| 商店与服务 | `merchantoutpost`、`merchantcity`、`merchantmedical`、`merchantnightclub` | 各类前哨商人与夜店吧台 |
| 特殊阵营商人 | `merchantclown`、`merchanthusk` | 小丑商人 / 画皮教派商人 |
| 船坞与工程 | `subupgradenpc`、`subsalesnpc`、`hrmanager` | 潜艇升级师 / 售船员 / 船员招募官 |
| 科研与安保 | `tags="researchernpc"`、`tags="securitynpc"` | 普通研究员 / 哨站安保 |

---

## 10. 深潜合约系统（Contracts）

深潜合约已接入 `DeepDivingArmory.Quests`，配置位于 `Quests/contracts.xml`：

- **交互入口**：在突击行动合约室靠近 `<DeepContractTerminal>` 终端按 `E` 直接打开合约弹窗并定位到对应分组（`#00 旧约` / `#01 猎潮行动`）；也可在 `TAB` / `J` 委托面板顶部切换「NPC 委托 | 深潜合约」只读预览。
- **可命名预设**：客户端本地保存于用户数据目录 `ModConfigs/DeepDivingArmory/contract_presets.xml`（上限 20 套，名称 1–24 字），支持新建、应用、覆盖、重命名、删除。
- **权限开关**：`Config/PluginSettings.xml` 的 `ContractHostAdminOnly`（默认 `true`）控制多人模式下是否仅房主与管理员可选择并锁定合约；**交付 `deep_white_keycard` 领取奖励始终向所有玩家开放**。
- **奖励结算**：锁定合约后本回合不可撤销；玩家持 1 张可用白色加密卡在终端按 `E` 点击「交付白卡领奖」，权威端原子扣除 1 张白卡并汇总发放全部已确认合约对应的补给箱与保底基础奖励（`<Contracts baseRewardItem="deep_ssd" baseRewardCount="1">`，即便未选择任何合约也可领取 1 个 `deep_ssd`；优先交付者背包，满包掉落脚下）。
- **调试预览命令**：`dda_contract_ui [groupId]`（客户端打开合约预览界面）。

