# G2 可卸载专项执行层

本批结论为 **PASS_BCL_ONLY**。G1 和 G2 读出、绑定、原有排序与职责、任务接续和回执流程均在纯库夹具中运行。完整 DDA 仅隔离编译及静态读取 PE 元数据。未启动游戏或 Probe，未签发、训练、部署、写回模型或抽号。不能由这些样例判断原生攀爬、跑速、长期回收或胜率。

## 固定版本

| 来源 | SHA-256 |
|---|---|
| G1 推理文件 | `2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688` |
| G2 DESIGN.md | `6a2d13467155b6c83a9b5dd1184be30f3948f9f9593853f55a86e02d7b4b960d` |
| G2 architecture.json | `a62dcff71153137bd5cc5a0899725c39f3bd8daafd2a08f2cedff368e581e07e` |
| G2 推理文件 | `4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd` |

G2 契约采用换父后的最终版。四个头的输入只含同一决策的 fused64、所选舱 G32 和八个局部量。G1 前向只执行一次。新排名在原 Evaluate 返回且执行号已建后才能选点。Keep 仅刷新向量、沿用 G1 的有效时限、原点和交互去重记录。专项状态只留数值、字符串与编号，任务结束时清理。G1 原有点租约仍用弱引用。

## 宿主接入

1. 在独立进程用 `runpy.run_path` 读本目录的 `project.py`。沿用 G1 同名的 `project(original)`、`project_duty(text)`、`project_resident(text)`。后两项原样指向 G1。唯一应答链是 G1 投影内的 GraphBinding，不注册其他回答器。原有 resume、point 和 graph 槽及各自独立旁表照旧，G1 必须 active，开启或旁观空间时原 point 必须 active。只读的 `model_bytes()` 返回 G2 权重，内部核父版和两份设计文件。
2. 在每局 Start 前，宿主按外部冻结配置设置一次下列槽。全关时不注册。四项顺序严格为 space、cooperation、state、interaction，逐项只允许 off、shadow、active。注册时复制模式和模型，打开后不得重绑。它只是进程内接口，权限、运行签发和原生清理检查仍由外层控制。
3. `Action<string>` 每次收到一行独立 JSON，不得重新喂入 Evaluate。保留 G1 和 G2 两条原始流，最好同步镜像有序合流。所有旁表必须保持可写，越过原 IntentGame 返回，等到 stage actionend、Stop 和 Resident.Detach 都结束才关闭。检查槽已取空、任务闭合和实际配置，零请求时须依靠宿主注册及清场证据，不捏造活动行。回到 G1 时可完全移除 G2 投影，或保留同一构建、全关不注册。

```cs
AppDomain.CurrentDomain.SetData("dda.patrol.intent_modules/1",
    Tuple.Create(bytes, sha, new[]{"active","active","active","active"}, (Action<string>)sink));
```

## 事件与核对

`intent-modules/1` 每行固定有 game、seat、actor、frame、event、ordinal、graphEvent、module、mode、kind、taskId、seq、proposal、data。event 在本人跨头递增，ordinal 在一局双席跨头递增，均从 1 起。graphEvent 是本行之前最近的本人 G1 事件号，proposal 是决定所依赖的本人 G1 提案号。无对应值为 null。多个同帧回调按实际顺序核对。

- 四头的 commit、keep、end 分别指向 G1 的同名事件。commit 和 keep 带 goal、point、binding、deadline。end 带 reason 和未及观察的请求号。清场不会代造后继。
- **space** 在 point 行中用 proposal 和 data.rankSeq、goal、binding 对应新 rank_bind。此时 taskId、seq 为空，不能借用尚未终止的旧任务。旧 point_end 和旧任务 end 可以介于绑定、选点及新提交之间。按新票据关联 commit。ids、rows、scores、choice、legacy、applied、index、point 区分建议、旧下标和实用点。原 point.choice 仍记录原头分数和原头所选；当被替换时其 applied 为假，以 G2 point、G1 commit、point.sent 和后续位置核实真实落点。原有向图、可达性、几何、顺序与精确同分首项不变。单点沿用原点头，空集及超过 64 点回落经核验的原代表点。已执行后失效由 G1 point_end 终止，进舱后不会退到旧点。半径 70、末段 120 帧的约束不变。
- **cooperation** 只包裹 HunterPatrol.Broadcast 原有时机，不改限频。request 给出原 goal、建议 include、实际 outgoing。同步调用 GuardSystem.ReportPatrol，接收席在自身映射和 PatrolRoute.Receive 实际写入后才有 receive，含 sender、senderTask、senderProposal。sent 记录原方法返回的 accepted，三者用同一 message 关联。原方法的计数可能含其他接收者，不能在原生中据此推算旁表收件数。仅报所在舱不清除既有预留。
- **state** 经 GuardSystem.PatrolGait 对 AIObjectiveIdle 的原查询进入 RunInTransit。query 记录 status 原始三值、local、score、requested、legacy、added、returned。仅对在途、已发、未失效且本人状态可证的任务加请求。原生已有快行不会被负分取消。successor 通过 trigger、sourceProposal、at 关联后续本人相对艇位置。同帧重复查询共用首次观测锚，位移不归因为快行。
- **interaction** 只在原跨舱 Seek 已返回、当前任务已发、G1 延续且上次已知路径有效时检查。路径终舱须匹配，当前和下个节点直接连接且同梯、同艇，非门隙、非潜水、无占用或失能，水平距梯至多 50，段高至少 50，距当前高度至多 100，两节点横差至多 20。还须满足原生 CanClimb、IsInteractable、CanInteractWith 等。只读 Harmony 前缀记下当拍互动及当任务已尝试的物件号，原生失败也不补发。查不到前缀时 skip。ladder 记录路径、局部量和 apply。正分且 active 才调用与原 IndoorsSteeringManager 相同的 Item.TryInteract 选择键接口，不绕物品要求、不写选中对象、不调用 StartClimbing。result 是接口返回，后帧 successor 中的 climbing 与 selected 另核。路径已被原生处理时可能全局无新增机会。

## 复测

沿用 G1 的本机离线 .NET 工具、引用包与封存来源。无需安装、启动或加载游戏程序集。从仓库根运行以下命令。

```sh
d=research/guard-learning/intent_modules
w=$(mktemp -d /private/tmp/dda-g2-bcl.XXXXXXXX)
python3 -I -B -S "$d/check.py" "$w"
b=$(mktemp -d /private/tmp/dda-g2-build.XXXXXXXX)
python3 -I -B -S "$d/build.py" "$b"
cmp "$b/first-image/module.dll" "$b/live-image/module.dll"
cmp "$b/first-image/image.json" "$b/live-image/image.json"
```

独立禁启动复核只需同版工作区与外部给定的 ZIP 摘要。使用 ZIP 只读视图复算，不执行包内文件，不启动 C#。复测重新压包可能因文件时间不同得到另一 ZIP 摘要。

```sh
python3 -I -B -S research/guard-learning/intent_modules/verify.py \
  /private/tmp/dda-g2-bcl.LPcphBAL/g2-bcl.zip \
  05b89d884e41bb497e8ffb2ab6f91ff0817d9f482383392576d5b9a65034c968
```

## 证据层级

1. **数学和票据。** 独立 Python 双精度按原图重算 G1 和选中 g，重建候选有向路网并复算四头，核对源流和 joint 的回调顺序。全开 236 条读出、277 个标量，最大绝对误差 2.00e-15。九项坏注册或清场重绑拒绝，另有十项双流同步变异拒绝。测试包 report.json 和 samples.jsonl 中的模式与样本只代表 BCL。
2. **BCL 工程链。** 40 组手写场景各跑 G1 基准、G2 全关、全旁观、逐一单开和全开。全关和旁观的原有流与 G1 逐字节一致。全开 102 次调用、48 次绑定、47 个任务全部结束、146 次导航回调、4 次非空个人回执，原父策略抽号为零。运行原职责、排名、GraphBinding、空间租约、执行器、ReportPatrol 及 PatrolGait 方法体。角色、手写路径、无线电资格、Harmony 安装与 Item.TryInteract 由 BCL 桩提供。多例同进程切局，复用角色号和房号，不复用个人事件或任务。
3. **完整 DDA。** 隔离双编字节一致，62 源文件、183 引用、3 资源。modules.json 含静态 PE 读取的 19 条关键调用边。仅 Inspect 辅助程序执行，读取目标模块不加载它。
4. **未证实。** 宿主实装、Harmony 真挂接、游戏动态优先级、实际无线电或视线、路径寻路、快行速度、真实交互机会与后续攀爬、真实首终点、弱引用回收均待评审独立窗口。该包不能作训练、晋级或实服结论。

## 可定位的样例

下列行号取自本包 `evidence/active/<场景>/modules.jsonl`，ordinal 与物理行号相同。

- geometry 第 1 行同舱目标 20，旧下标 1 改为 0，100 号点，导航桩横坐标由 1790 变成 1250。inside_invalid 第 19 行进舱后已失效，未再向原点发移动。
- radio 第 6–8 行发送、本人收件、发送返回。h1 首次观察才看到预留，mute 对照无收件。room_only 第 16–18 行只报所在舱，先前预留在下一次观察仍有 0.35 秒年龄。
- fit 第 9–10 行查询与次帧位置；手写移动 60 后，帧 21 的 G1 scene.progress 为 0.16。该例只证实反馈接入。
- ladder_idle、ladder_climbed、ladder_failed 第 18–19 和 22 行分别覆盖接口成功而未爬、成功后手写后继爬梯、失败后未爬。ladder_native 第 18 行原生尝试已发生，拒绝追加。
- stall_clue 第 108–114 行旧点结束、新排名选点、旧任务终止、新任务提交。新点提案 89 绑定新票，未借用旧任务号。

开发时曾修正嵌套清场方法可见性、测试桩的 Check 导入及复核器对旧点结束与新提交紧邻的错误假设。源码与自测都在本目录，未改 G1、模型、训练代码或设计契约。
