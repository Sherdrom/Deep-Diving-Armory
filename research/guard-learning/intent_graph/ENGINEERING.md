# G1 工程接线与复核

本目录的 G1 工程只做 BCL 测试和隔离编译。没有原生启动、签发、训练或部署入口。架构以同目录 `architecture.json` 和 `DESIGN.md` 为准，正式候选为第二份 `patrol-graph/2`，长 1,293,781 字节，SHA-256 为 `2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688`。G1 的 ABI 文件 SHA 为 `1b2919e0150b420b500c4faf80de7e8e47be9b3fd46d97f9e3e56d027302cccd`。G2 的架构文件另行管理。

## 复测

在仓库根使用本机原离线 Roslyn 和 .NET 8 引用集。旧版来源包括 `intent_port` 的八份 N8、已核的第 348 批发布件和本机 ResearchArchives 的 `patrol-spatial-20261215-70de7da2d539.zip`。只取旧策略与程序，不回放旧局。所有运行样本均是新手写 BCL 输入，旧包与正式游标只读。

```sh
d=research/guard-learning/intent_graph
w=$(mktemp -d /private/tmp/dda-g1-bcl.XXXXXXXX)
python3 -I -B -S "$d/check_graph.py" "$w"
b=$(mktemp -d /private/tmp/dda-graph-g1.XXXXXXXX)
python3 -I -B -S "$d/build.py" "$b"
cmp "$b/first-image/module.dll" "$b/live-image/module.dll"
cmp "$b/first-image/image.json" "$b/live-image/image.json"
```

`check_graph.py` 输出 `evidence/report.json`、`samples.jsonl`、四组逐例原流和 `g1-bcl.zip`。每条样本的 input 含 x、links、scene、extra、before，output 含 scores、hidden、value、fused、g。legal 为节点下标，proposal.legal 为原房号，mask 按原序。actor 和编号仅用于对账。reference 是独立 Python 标准库公式。报告中的投影依赖摘要按实际文件计，ZIP 自带文件时间，不能要求另次压缩的 ZIP 摘要相同。

## 唯一响应链

1. DDA 侧用 `project.project(original())`，再对 staging 后的 `GuardDutyController.cs` 调 `project.project_duty(text)`。原八份、旧 Intent、旧恢复、独立空间头和职责模板均经原投影或摘要校验。G1 在源码中另钉图模型 SHA。完整库复用既有隔离配方，双编不加载，构建产物没有实局资格。
2. 宿主在任何自定义替换之前对已封 spatial 的 `Resident.cs` 调 `project.project_resident(text)`。父源码 SHA 为 `3d970984d99ac7bb6a990309a38d0e96eb762a96a617502a215309b3e2153e9b`，输出 `07fdbe27a86b8dabe63a0f692eb34c5d77f06fcda8251c4ddaea035e2b73e659`，已内嵌 GraphBinding.cs。只装这条链。不可再装第二个应答器，也不要单独将 GraphBinding.cs 加入编译列表。
3. 每臂 Trust 预封 `Role="L"` 及 `GraphMode="off"/"shadow"/"active"`。每局在原 `new Resident` 后、`PatrolBridge.Start` 前注册一次。原 resume、point 两槽按原样配置，对照时空间头使用相同模式。关闭不注册图槽。以下为宿主示意，roster 必须是本局 Stage 独立确认的 h0、h1、入场者顺序，读取延迟至首行和 Detach。

```cs
if (Trust.GraphMode != "off")
{
    Action<string> take = port.BindGraph(
        () => roster.Select(c => (int)c.ID).ToArray(), Trust.GraphMode, trace.WriteLine);
    AppDomain.CurrentDomain.SetData("dda.patrol.intent_graph/1",
        Tuple.Create(bytes, pinnedSha, Trust.GraphMode, take));
}
```

图日志必须覆盖原 `IntentGame` 返回之后的 `stage actionend`，因为 `CloseGraph` 在此结清仍活跃的任务。不要将图流放在旧的 IntentGame 内提前关闭。宿主应在 Stop、Detach 后持久封存并核摘要，异常路径清空本局槽及句柄，保留首错并拒收。原每局独立身份、监护、强制回收、首终局、PE 静态字段与实装摘要仍须由授权宿主重新核定。只编译了 DDA 和带原 Resident 的 BCL 夹具，未构建或签发完整原生宿主。

## 因果与证据

每局每席的 `event` 从 1 独立递增。同帧看文件顺序。enter 的 call、预期 rankCall 和 rankSeq 分别是本人 Choose 号、下次真实排名号和下次新执行号。observation 取本人实际访问、收到的消息、当拍自身测量、有效任务和图。时间分支只取旧记忆与编码，节点输出不串入 GRU。proposal 的 keep 在先，原合法序在后，相等取前者，同目标有效时屏蔽重发。价值只读。

图主动排名依次发生 proposal、原 before 回执、rank_bind、原 Resident.Evaluate 核域与原 wire SHA、同步消费唯一返回值、DDA 再核、原执行器、原 return 后提交。图流的反馈事件是 feedback，只有其中的 previous 能证明原 before 已收到回执。observation.available 只是当时可见的号，delivered 为前次实际送达号。原 deadline 当拍可能在 proposal 后才闭合，不得倒填。active 的 proposal.sample=null、choice.source=graph，Count 计真实排名，round_end.cursor=0，无第 219 步抽数。off/shadow 走原父版。图 return 之后才能使用新隐状态。

跨舱任务分 requested、transit、final。issuedAt 是任务下达时钟，首次真实发送以原 actions.issued 和回调为准。originalDeadline 与当前原生 deadline 分列。短 Listen 只允许已发、同票同舱、活跃且期限有效的任务延续，不改排名和落点。资格检查使用只读 PeekPoint。目标失效、接管或让权后不得用旧缓存恢复主动执行。进舱后原跨舱票可先闭合，点租约继续到 70 范围、失效、离舱或 120 帧截止。有效末段优先于 Survey。原点失效不会驱动角色退回默认点。影子保留旧版无排名恢复，另记 legacy_cache/unbound_seek。任务编号与执行编号分开。

## 已测和未测

20 组场景覆盖旧版、off、shadow、active。off/shadow 与旧版剔除新增图旁表后逐字节一致。主动 73 次调用、29 次真实绑定、28 次任务、78 次 BCL 导航回调、6 次非空回执，父版抽数 0。146 份前向样本的独立最大误差为 2.89e-15，置零临时价值读出后其他输出一致。17 个负例涵盖版本、身份、错序、错票、域、错误 SHA、缺失、重复和错误答复。测试开发时发现旧点桩缺 Describe、合成价值置零用错列数，均已修正。

- `active/listen/graph.jsonl` 第 6、9–12 行保留同票、100 号点与原期限。手写移动船体后连续回调，未新增排名。
- `active/expire/graph.jsonl` 第 10–13 行出现同帧到期后真实送达。第 381 帧的新观察才记录已收 1 号回执。
- `active/entry/graph.jsonl` 第 9、16、19 行为进舱、末段延续、到点。另测 Survey、点失效、失能、确证死亡、紧急让权、多席与零请求。
- `active/stall_clue/graph.jsonl` 第 93–94 行在第 280 帧已确认替代线索后结清 20 舱、转查 50 舱。单独受阻的 stall 保持原任务。不能据此推断网络会因停滞自动改派或能提升原生胜率。

手写环境真实调用原排序、职责、执行器和选择器投影，位置输入、时钟、路径状态及终止来自手写脚本。原生物理、真实听声时长、动态通路、端到端监督、首终局、跨局弱引用回收及实局效率仍未实测。G2 专项不在本批内。
