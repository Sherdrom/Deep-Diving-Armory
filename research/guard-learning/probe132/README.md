# 132-E 引用诊断离线试验 · STOP

**一轮主核已用完，修正版还没有编译或运行。** 没有启动游戏，也没有查到真实的持有根。上一轮 131-E 仍为 STOP。这里的 9 件交付源码和说明不含调度器、许可或旧数据副本。

## 原判与唯一复核入口

解包后在 evidence 根执行。需要原 131-E STOP ZIP，无需外置审批、安装目录、游戏程序集或 .NET。按原封印复现负收据，命令成功表示拒收结果一致。

```sh
set -eo pipefail
sh verify-stop.sh "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe131-stop-20261215-5sfTKl9N.zip" | cmp - receipt.json
```

- freeze.json 和 source/ 记录主核前封存版本，started.json、timing.json、cases.jsonl、first.json 为原始证据。first.json 在首个差异处停下。source/ 中的启动、准备和正向复核脚本仅供追溯，不能重放。根目录 rejection.py 执行原验收谓词，要求同一首错和同一证据摘要。fields.jsonl 的 196 行只读台账在失败后单独导出，不参与改判。
- 纯库分两轮编译。第二轮加逐根计时、元数据值类型和依赖句柄、数组反例。旧 FIFO 每隔 256 个数组元素检查额度。为让旧版也恰好止于 150000 节点，封前在**本轮自编、尚未运行的测试程序集副本**中把唯一扇出常量从 150001 收紧至 149998，另有两个静态根。仅一个字节变化，两份摘要分别在 freeze.builds[1].output 和 freeze.policy.fixture 中，后者与 images 实载一致。两侧使用同一对象图。没有改旧件、游戏 PE 或两套遍历逻辑。单个 .NET 11 BCL 测试进程输出 28 条记录，原始输出完整，主核不通过。没有追加运行。
- cases.jsonl 第 3 行是旧 FIFO，队列达到 150000，游标只到 1。第 4 行是轮转版，大分支 149997 个节点仍待处理，小分支在一次轮转中处理完 3 个节点。小分支候选后两跳为 Node132.value 和数组下标 0。原封印 Fair.cs 第 138 行为根传了 null，导致第 92 行把它写成数组边。旧 Replay 要求静态首边的声明类型和字段匹配，因此报 unsafe-root。首差为 sliced unexpected match（预期 Small，实际无确认），全流共 9 条候选，0 条确认。断开后目标已释放，但替换边、跨实例命中和断开反例的逐跳复验均受到同一缺陷影响。后续原始行仅作观察，不能算整套测试通过。
- uncompiled/ 只保留与冻结版不同的交付文件。修正版 Fair.cs 的根入队传入实际 FieldInfo，保留所有复验条件。Cases.cs 将 149998 直接写回合成夹具。compile.py 仅作干净的纯库编译，audit.py 保留原路径验收谓词供后续新流检查。没有对修正签收。合并时以当前目录为准，或用 uncompiled/ 覆盖 source/ 的对应文件后只按 workspace.json 取件。不得拿修正版改判原证据。

## 原字段与下一次见证

按事件 11058 和 11064 以及同摘要 PE 元数据对齐原始目录。fields.jsonl 的 line 为原 NativeCatalog.cs 行号，groupIndex 从零开始，identity 为实际实例、加载上下文、MVID 和映像摘要。

| 131 记录 | 数目 | 可证范围 |
|---|---:|---|
| 未绑定 | 20 | 3 个程序集没有可用同实例锚 |
| 绑定已读 | 103 | 取值成功，未必非空或指向目标 |
| 未读且声明类不在 active | 62 | 原准入的充分阻断条件，无法还原首个内部分支 |
| 未读且有确切类型过滤 | 4 | Color 值类型、Thread、Version、XmlWriter |
| 未读但精确拒因不足 | 7 | 5 个 DDA 声明缺同映像元数据，另 2 个自定义值类型的底层种类未确认 |

62 项中有 11 项在 DropScratch 已实际读取，均记 Count=0，包括 buffers 的 5 项。131 原 buffers 接受数仍为 0/12。另有 Character.CharacterList 的现存计数点。派生类 AICharacter 的活跃标记不授予基类权限。新方案只在原读取成功后记本局、实例、模块、字段令牌、声明类和位置。没有主动补读或初始化休眠类。保留原 no-cctor 元数据检查。observed 类别必须有该字段自身的有效见证。同名、兄弟字段、其他局均不能代替。

**覆盖代价**。34 项有候选读取位置，实际仍要等新流确认。旧 103 个接受项中有 64 项没有当前精确见证位置，尤其是 PluginData、CrossThread 和 DebugConsole 的其他字段。不能用未覆盖排除持有。逐根队列、按引用去重和 32 步切片在组内共用 150000 节点、1000000 读、深度 56、3 秒。pending 包括未完成的队首，next 是其下一个字段或数组下标。workTicks 除以 limits.frequency 得分根工作秒数。replayBudget 预扣路径重读上界。未完成、错误或深度截断的根丢弃候选。任何活目标仍阻止复用。未改原 Cycle 和外部放行条件。

## 后续接入边界

先独立授权重新编译、复验修正版，包括地址无关的逐跳同对象确认、同映像不同上下文、替换边拒绝和断链释放。不得直接进原生。下面仅投影到库外未存在的源码目录，不构建或启动。

```sh
python3 -I -B project.py "$ZIP131" "$NEW_SOURCE_DIR"
```

将输出的 Entry、Cleanup、Resident、Cycle、Identity、NativeCatalog、Paths、Reads、ReadCharacter、Fair 与经独立审核的下一版其余源码组装。生产端不带 Cases、Metadata、Previous* 或测试入口。复核需核每根身份、读账、剩余队列和每跳回执。尚未验证游戏入口编译、实际字段覆盖、强根、清场或复用。没有训练、更新或许可变更。
