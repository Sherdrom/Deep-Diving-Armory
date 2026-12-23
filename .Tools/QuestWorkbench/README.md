# DDA 剧情工作台

双击 **DDA剧情工作台.html** 即可离线写稿。把这一个文件发给文案，就能一起带上当前版本的任务、发布者配置、双语原稿以及物品/航道任务/生物/地点/NPC 缩略图目录。

- **添加 / 编辑 NPC（发布者）**　在左侧任务发布者下方点「＋ 添加 NPC」或「编辑发布者」。可设置发布者 ID、游戏内匹配方式（`npcIdentifier` / `tags`，附目录查找）、默认阵营、主题强调色、头像贴图与 `sourcerect` 裁剪（支持实时预览与本地图片离线预览），以及中英文名称、头衔、所属组织和默认地点。
  - 若要绑定游戏已有 NPC（如原版商人或前哨主管），直接填写其 `npcIdentifier` 或 `tags` 即可，只更新 `Quests/npcs.xml` 和双语文案。
  - 若要在前哨站刷出全新的专属 NPC（按 E 直开委托面板、带绿色追踪图标），可勾选「在前哨站自动刷出该独立 NPC」，设置职业、性别、生命倍率、穿戴装备、站点类型和模块标签，导出或保存时会自动写入 `NPC/QuestNpcs.xml`、`Missions/quest_npcs_event.xml` 以及 `charactername.<npcIdentifier>`。
  - 尚未挂接委托的新建草稿 NPC 可随时在编辑页删除。
- **写稿**　在左侧选择发布者和委托。稿纸支持标题、正文、引语、地点和每个目标的说明。切换语言即可编辑英文，底部可展开另一种语言对照。发布者暂无委托时会显示引导页，可直接新建第一份委托。
- **查找标识**　点任务目标、接取道具、物品奖励、阵营、NPC 标识/标签或站点类型旁的「查找」，在稿纸内按中文名、标识或分类搜索。目录已收录物品、生物/击杀标签、地点、**航道任务（CompleteMission）**、阵营、NPC 标识与标签。已有委托用过的标识优先显示，自定义标识也可直接填写。按 Esc 收起表格。
- **新建委托**　先选发布者，再点「＋ 新建委托」。可选择写入现有 `Quests/quests_*.xml` 或新建 `Quests/quests_<发布者ID>.xml`（游戏启动时会自动扫描 `Quests/quests_*.xml`，无需修改 `filelist.xml`）。保存后仍可在稿纸上修改目标 ID，工作台会同步迁移该目标的中英文文案。
- **编辑任务规则**
  - **任务前置**：支持前置委托（`RequireQuest`）、NPC 信任门槛（`RequireTrust`）、**最低海域区域（`RequireZone`）** 与 **最低地图难度（`RequireDifficulty`）**。
  - **任务属性**：支持委托 ID、分类（主线 / 任务链 / **支线** / 重复委托 / 悬赏）、所属规则文件（新委托）、可重复接取与允许远程交付。
  - **任务目标**：支持 **0 个目标**（接取后可直接交付），以及交付物品（`DeliverItem`）、击败（`KillTag`）、抵达（`ReachLocation`）、**航道任务（`CompleteMission`，含接取自动派发开关 `dispatch`）** 与自定义事件（`Custom`）。
  - **接取发放道具（`OnAccept`）**：可配置接取委托时一次性发放的道具，支持数量、耐久（`condition`）、送至货舱（`toship`）、装入回收箱（`incrate`）与按玩家人数发放（`perplayer`）。
  - **委托奖励**：支持马克、发布者信任度、物品（支持 `condition` / `toship` / `incrate` / `perplayer`）、阵营声望（支持 **对立阵营声望 `amountforopposingfaction`**）与解锁后续委托。
- **试走**　进入「玩家预览」，用「模拟完成」模拟一次结算。支持设定 NPC 信任度（上限 100，自动显示信任度马克加成）、当前海域区域与地图难度，校验任务链和区域/难度门槛。
- **导入 XML 继续编辑**　文案只拿到单个 HTML 文件、之后想接着上次导出的成果继续写稿（或换电脑 / 换新版工作台）时，点顶部「导入 XML」，可**一次多选**之前导出的 `npcs.xml`、`quests_*.xml`、`ChineseQuests.xml`、`EnglishQuests.xml`、`QuestNpcs.xml`、`quest_npcs_event.xml`。工作台会自动识别文件类型与依赖顺序（兼容浏览器重复下载生成的 `(1)` 后缀），把差异合并回当前草稿，导入完成后即可直接继续编辑、预览或再次导出。
- **保存到模组 / 交稿**　用桌面 Chrome 或 Edge 打开工作台，点「保存 XML」可直接写回模组根目录下的 `Quests/npcs.xml`、`Quests/quests_*.xml`（支持创建新文件）、`text/ChineseQuests.xml`、`text/EnglishQuests.xml`，以及勾选刷出配置时的 `NPC/QuestNpcs.xml` 和 `Missions/quest_npcs_event.xml`。不方便直写时，点「导出 XML」按清单下载并合入对应目录即可。导出自动保证中英文 Key 对称，新 NPC 与新委托未翻译的英文必填项会暂用中文并在清单中标明。

重新生成工作台时，使用装有 Pillow 的 Python 3，在仓库根目录运行：

```bash
python .Tools/QuestWorkbench/build.py
```

生成器读取 DDA 和原版资源清单中的简体中文翻译、分类和贴图。可用环境变量 `BAROTRAUMA_DIR` 指定含 `Content/ContentPackages/Vanilla.xml` 的游戏目录。回归检查可运行 `node .Tools/QuestWorkbench/check.cjs`（使用本机 Edge 或 Chrome 无头运行，无需额外 npm 依赖）。
